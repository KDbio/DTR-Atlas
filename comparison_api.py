"""Snapshot-scoped evidence comparisons. Count and page share one SQL statement."""
import csv
import io
import re
from decimal import Decimal, InvalidOperation
from flask import request, abort, jsonify, Response


def arg(key, default="", identifier=False):
    value = request.args.get(key, default).strip()
    if len(value) > 100 or "\0" in value:
        abort(400)
    if identifier and value:
        value = value.upper()
        if not re.fullmatch("CHEMBL[0-9]+", value):
            abort(400)
    return value


def bound(key):
    s = arg(key)
    if not s:
        return None
    try:
        val = Decimal(s)
        if val.is_finite() and Decimal("1e-12") <= val <= Decimal("1e15"):
            return val
    except InvalidOperation:
        pass
    abort(400)


def paging(sid):
    page, size = arg("page","1"), arg("size","20")
    if not page.isdecimal() or not size.isdecimal() or not (1 <= int(page) <= 1000000 and 1 <= int(size) <= 100):
        abort(400)
    return dict(sid=sid, page=int(page), size=int(size), offset=(int(page)-1)*int(size),
                measure=arg("measure"), cid=arg("cid",identifier=True))


def result(p, row):
    return jsonify(**row, page=p["page"], size=p["size"], more=row["total"] > p["offset"]+p["size"])


PAIR = """
WITH pair AS MATERIALIZED (
 SELECT compound_id,
 count(*) FILTER (WHERE target_id=%(a)s) a_n, min(activity_id) FILTER (WHERE target_id=%(a)s) a_id,
 count(*) FILTER (WHERE target_id=%(b)s) b_n, min(activity_id) FILTER (WHERE target_id=%(b)s) b_id
 FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s AND target_id IN (%(a)s,%(b)s)
 AND standard_type=%(measure)s AND (%(max)s::numeric IS NULL OR value_nm<=%(max)s)
 GROUP BY compound_id
), labeled AS MATERIALIZED (
 SELECT *, CASE WHEN a_n=0 THEN 'b' WHEN b_n=0 THEN 'a' ELSE 'both' END AS cohort FROM pair
), filtered AS (
 SELECT * FROM labeled WHERE %(group)s='all' OR cohort=%(group)s
)
SELECT count(*) FILTER(WHERE cohort='a') only_a, count(*) FILTER(WHERE cohort='b') only_b,
 count(*) FILTER(WHERE cohort='both') shared, coalesce(sum(a_n),0)::bigint rows_a,
 coalesce(sum(b_n),0)::bigint rows_b, (SELECT count(*) FROM filtered) total,
 coalesce((SELECT jsonb_agg(t ORDER BY compound_id) FROM (
 SELECT * FROM filtered ORDER BY compound_id LIMIT %(size)s OFFSET %(offset)s) t),'[]') items
FROM labeled
"""

DIST = """
WITH eligible AS MATERIALIZED (
 SELECT v.compound_id,v.activity_id,v.target_id,v.value_nm,a.standard_units,a.standard_value::text,
 width_bucket(v.value_nm,ARRAY[1,10,100,1000,10000]::numeric[]) bin
 FROM v_exact_eligible_activity v JOIN activity a USING(snapshot_id,activity_id)
 WHERE v.snapshot_id=%(sid)s AND v.assay_id=%(assay)s AND v.standard_type=%(measure)s
 AND (%(cid)s='' OR v.compound_id=%(cid)s) AND (%(units)s='' OR a.standard_units=%(units)s)
 AND (%(min)s::numeric IS NULL OR v.value_nm>=%(min)s)
 AND (%(max)s::numeric IS NULL OR v.value_nm<=%(max)s)
)
SELECT count(*) total,count(DISTINCT compound_id) compounds,
 min(value_nm)::text low, max(value_nm)::text high,
 (percentile_disc(0.5) WITHIN GROUP (ORDER BY value_nm))::text median,
 ARRAY(SELECT count(activity_id) FROM generate_series(0,5) g(i)
 LEFT JOIN eligible ON bin=i GROUP BY i ORDER BY i) bins,
 coalesce((SELECT jsonb_agg(t ORDER BY value_nm::numeric,activity_id) FROM (
 SELECT compound_id,activity_id,target_id,standard_value,standard_units,e.value_nm::text
 FROM eligible e ORDER BY e.value_nm,activity_id LIMIT %(size)s OFFSET %(offset)s) t),'[]') items
FROM eligible
"""

MEMBERS = """
WITH members AS (
 SELECT s.snapshot_id,s.owner_name,s.request_key,s.name,s.version,r.target_id,r.standard_type,
 r.max_nm::text,m.compound_id,m.reason FROM candidate_set s
 JOIN selection_rule r USING(snapshot_id,owner_name,rule_name)
 JOIN candidate_member m USING(owner_name,request_key)
 WHERE s.snapshot_id=%(sid)s AND s.archived_at IS NULL
 AND (%(target)s='' OR r.target_id=%(target)s) AND (%(measure)s='' OR r.standard_type=%(measure)s)
 AND (%(cid)s='' OR m.compound_id=%(cid)s)
 AND (%(q)s='' OR strpos(lower(s.name),lower(%(q)s))>0 OR s.request_key=%(q)s)
)
"""
PAGE = MEMBERS + """
, slice AS (SELECT * FROM members ORDER BY name,compound_id,owner_name,request_key
 LIMIT %(size)s OFFSET %(offset)s)
SELECT count(*) total,coalesce((SELECT jsonb_agg(t ORDER BY name,compound_id,owner_name,request_key)
 FROM (SELECT m.*,ARRAY(SELECT e.activity_id FROM v_member_evidence e
 WHERE (e.snapshot_id,e.owner_name,e.request_key,e.compound_id)=
 (m.snapshot_id,m.owner_name,m.request_key,m.compound_id) ORDER BY activity_id) evidence FROM slice m) t),'[]') items
FROM members
"""
EXPORT = MEMBERS + """
SELECT m.*,e.activity_id,a.assay_id,a.document_id AS activity_document,s.document_id AS assay_document,
 a.published_type,a.published_relation,a.published_value,a.published_units,
 a.standard_relation,a.standard_value,a.standard_units,to_nm(a.standard_value,a.standard_units) AS value_nm
 FROM members m JOIN v_member_evidence e USING(snapshot_id,owner_name,request_key,compound_id)
 JOIN activity a ON (a.snapshot_id,a.activity_id)=(m.snapshot_id,e.activity_id)
 JOIN assay s ON (s.snapshot_id,s.assay_id)=(a.snapshot_id,a.assay_id)
 ORDER BY m.name,m.compound_id,m.owner_name,m.request_key,e.activity_id LIMIT 20001
"""


def register(app, rows, single):
    @app.get('/api/<int:sid>/compare')
    def compare(sid):
        p=paging(sid)
        p.update(a=arg("a",identifier=True),b=arg("b",identifier=True),max=bound("max_nm"),group=arg("group","all"))
        if not (p["measure"] and p["a"] and p["b"]) or p["a"]==p["b"] or p["group"] not in ("a","b","both","all"):
            abort(400)
        if single("SELECT count(*) n FROM target WHERE snapshot_id=%(sid)s AND chembl_id IN (%(a)s,%(b)s)",p)["n"]!=2:
            abort(404)
        return result(p,single(PAIR,p))

    @app.get('/api/<int:sid>/distribution')
    def distribution(sid):
        p=paging(sid)
        p.update(assay=arg("assay",identifier=True),min=bound("min_nm"),max=bound("max_nm"),units=arg("units"))
        if not p["assay"] or not p["measure"] or (p["min"] and p["max"] and p["min"]>p["max"]):
            abort(400)
        if not single("SELECT 1 FROM assay WHERE snapshot_id=%(sid)s AND assay_id=%(assay)s",p):
            abort(404)
        return result(p,single(DIST,p))

    @app.get('/api/<int:sid>/sets')
    def sets(sid):
        p=paging(sid)
        p.update(target=arg("target",identifier=True),q=arg("q"))
        fmt=arg("format","json")
        if fmt=="json":
            return result(p,single(PAGE,p))
        if fmt!="csv":
            abort(400)
        data=rows(EXPORT,p)
        if len(data)>20000:
            return jsonify(error="超过 20,000 条证据，请按集合键、靶点或分子缩小范围"),413
        if not data:
            return jsonify(error="没有匹配的候选证据"),404
        buf=io.StringIO(newline="")
        writer=csv.DictWriter(buf,fieldnames=data[0].keys())
        writer.writeheader()
        for record in data:
            for k in ("name","reason","owner_name","request_key","standard_type","published_type","published_units","standard_units"):
                if (record[k] or "").lstrip().startswith(("=","+","-","@")):
                    record[k]="'"+record[k]
            writer.writerow(record)
        return Response(buf.getvalue().encode("utf-8-sig"),content_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition":f"attachment; filename=DTR-candidates-{sid}.csv",
                                 "X-Row-Count":str(len(data))})
