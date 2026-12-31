"""WSL 本地服务。网页仅通过 JSON 接口读写，登录角色由服务端确定。"""
from hashlib import sha256
from time import monotonic
from collections import deque
import argparse
import os
import secrets
import re
from decimal import Decimal, InvalidOperation

from flask import Flask, g, request, jsonify, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException
from psycopg import connect, sql, OperationalError
from psycopg.errors import QueryCanceled
from psycopg.rows import dict_row

import candidates
from query_rules import check_args,integer,measurement
import local_db
from build_db import migrate, sample

app = Flask(__name__,static_folder='frontend/dist',static_url_path='/web')
app.config.update(MAX_CONTENT_LENGTH=32768, TRUSTED_HOSTS=['localhost','127.0.0.1','[::1]'])
attempts = deque(maxlen=12)
cookie = 'dtr_local'
runtime = local_db.STATE/'web-role'
accounts = local_db.STATE/'web-accounts.txt'
dummy_hash = generate_password_hash(secrets.token_hex(24))


def private_file(path, data):
    fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd,'w') as f:
        f.write(data)


def setup():
    local_db.check_data_location()
    local_db.start()
    if not runtime.exists():
        private_file(runtime,secrets.token_urlsafe(32))
    with connect(**local_db.connection_options()) as c:
        migrate(c)
        if not c.execute("SELECT 1 FROM import_batch LIMIT 1").fetchone():
            sample(c)
        if not accounts.exists():
            private_file(accounts, ''.join(f'{name} {secrets.token_urlsafe(16)}\n' for name in ('admin','reader')))
        for line in accounts.read_text().splitlines():
            name,pw=line.split()
            role={'admin':'curator','reader':'reader'}[name]
            c.execute("INSERT INTO app_user VALUES (%s,%s) ON CONFLICT DO NOTHING",(name,role))
            if not c.execute("SELECT 1 FROM credential WHERE username=%s",(name,)).fetchone():
                c.execute("INSERT INTO credential VALUES (%s,%s)",(name,generate_password_hash(pw)))
        # Web 进程不以建库账户连接。
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname='dtr_web'").fetchone():
            c.execute(sql.SQL("CREATE ROLE dtr_web LOGIN PASSWORD {}").format(sql.Literal(runtime.read_text())))
        grant_web(c)
    print("本地登录信息", accounts)


def grant_web(c):
    c.execute("""GRANT USAGE ON SCHEMA drugtarget TO dtr_web;
    REVOKE SELECT ON ALL TABLES IN SCHEMA drugtarget FROM dtr_web;
    GRANT SELECT ON translation,v_annotation,v_checked_mapping,v_rna_comparison TO dtr_web;
    GRANT SELECT ON v_tss_experiment,v_tss_track,v_molecule_feature,aa_sequence,component_sequence,esm_model,esm_feature,tss_biosample,tss_experiment,tss_track,tss_peak,v_transcript_start,source_file,mv_mapping_counts,v_rejection_counts,isoform,protein_transcript_map,mechanism,protein_symbol,rna_xref,bulk_checkpoint,taxon_alias,dataset_snapshot,import_batch,v_target,target,component,target_component,
    compound,document,assay,activity,v_exact_eligible_activity,v_target_transcript_summary,
    v_target_evidence_summary,v_mapping,protein,gene,transcript,cdna,annotation,
    annotation_reference,go_term,app_user,credential,web_session,selection_rule,candidate_set,
    candidate_member,candidate_member_evidence,v_member_evidence,audit_log TO dtr_web;
    GRANT INSERT,DELETE ON web_session TO dtr_web;
    GRANT INSERT ON selection_rule,candidate_set,candidate_member,candidate_member_evidence,audit_log TO dtr_web;
    GRANT UPDATE(version,archived_at) ON candidate_set TO dtr_web;
    GRANT UPDATE(reason) ON candidate_member TO dtr_web;
    GRANT USAGE ON SEQUENCE audit_log_event_id_seq TO dtr_web""")
    # FOR SHARE needs UPDATE privileges. The trigger only takes locks as its owner.
    c.execute("ALTER FUNCTION validate_candidate() SECURITY DEFINER")


def options():
    return app.config.get("TEST_CONNECTION") or {
                  'host':local_db.HOST, 'port':local_db.PORT, 'dbname':local_db.DATABASE,
                  "user":"dtr_web","password":runtime.read_text()}


def rows(query, params=()):
    with g.db.cursor(row_factory=dict_row) as cur:
        return cur.execute(query,params).fetchall()


def single(query,params=()):
    result=rows(query,params)
    return result[0] if result else None


def token_hash(value):
    return sha256(value.encode()).hexdigest()


@app.before_request
def before():
    if not request.path.startswith('/api/'):
        return
    if request.method not in ('GET','HEAD'):
        if request.headers.get('X-DTR')!='1' or not request.is_json:
            abort(403)
        if request.headers.get('Origin',request.host_url.rstrip('/')) != request.host_url.rstrip('/'):
            abort(403)
        if not isinstance(request.get_json(),dict):
            abort(400)
    if request.endpoint:check_args()
    g.db=connect(**{**options(),'connect_timeout':4})
    if request.method in ('GET','HEAD') or request.endpoint=='batch':
        g.db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    g.db.execute("SET LOCAL search_path=drugtarget,pg_catalog")
    g.db.execute("SET LOCAL statement_timeout='8s'")
    g.token=token_hash(request.cookies.get(cookie,''))
    g.user=single("""SELECT username,role_name FROM web_session JOIN app_user USING(username)
                 WHERE token_hash=%s AND expires_at>now()""",(g.token,))
    if request.path.startswith('/api/admin/') and (not g.user or g.user['role_name']!='curator'):
        abort(403)
    sid=(request.view_args or {}).get('sid')
    if sid is not None:
        if not 0<sid<2**63:abort(400)
        if not g.db.execute('SELECT 1 FROM dataset_snapshot WHERE snapshot_id=%s',(sid,)).fetchone():
            abort(404)


@app.after_request
def finish(resp):
    if 'db' in g:
        if resp.status_code<400:
            g.db.commit()
        else:
            g.db.rollback()
    resp.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'X-Frame-Options':'DENY','Referrer-Policy':'no-referrer',
        'Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"})
    return resp


@app.teardown_request
def close(_):
    if 'db' in g:
        g.db.close()


@app.errorhandler(OperationalError)
def database_failure(error):
    return jsonify(error='数据库暂时不可用，请检查项目数据卷和服务。'),503

@app.errorhandler(QueryCanceled)
def canceled_query(error):
    app.logger.warning("查询已中止 %s",request.path)
    return jsonify(error='查询超时或已取消，请重试或缩小检索范围。'),503


@app.errorhandler(HTTPException)
def http_error(e):
    if e.code==503 and request.endpoint=='batch':return jsonify(error=e.description),503
    if e.code==413 and request.path.endswith('/batch'):
        return jsonify(error='批量请求超限。请减少编号或数据类型，单批最多 50,000 行、64 MiB。单个对象可按份下载。'),413
    return jsonify(error={400:'输入有误，请检查字段',401:'用户名或密码错误',403:'需要管理员权限或请求来源不正确',
        404:'未找到记录',409:'数据已变更，请刷新后重试',429:'登录尝试过多，请稍后再试'}.get(e.code,'请求失败')),e.code


@app.get('/')
def home():
    return app.send_static_file('index.html')


@app.get('/api/session')
def session():
    return jsonify(g.user or dict(username=None,role_name='reader'))


@app.post('/api/login')
def login():
    now=monotonic()
    if len(attempts)==12 and now-attempts[0]<60:
        abort(429)
    attempts.append(now)
    name,pw=request.json.get('username'),request.json.get('password')
    if not isinstance(name,str) or not isinstance(pw,str) or len(pw)>256:
        abort(400)
    row=single("SELECT password_hash FROM credential WHERE username=%s",(name,))
    if not check_password_hash(row['password_hash'] if row else dummy_hash,pw) or not row:
        abort(401)
    token=secrets.token_urlsafe(32)
    g.db.execute("DELETE FROM web_session WHERE token_hash=%s OR expires_at<=now()",(g.token,))
    g.db.execute("INSERT INTO web_session VALUES (%s,%s,now()+interval '4 hours')",(token_hash(token),name))
    resp=jsonify(ok=True)
    resp.set_cookie(cookie,token,httponly=True,samesite='Strict',max_age=14400,secure=request.is_secure)
    return resp


@app.post('/api/logout')
def logout():
    g.db.execute("DELETE FROM web_session WHERE token_hash=%s",(g.token,))
    resp=jsonify(ok=True)
    resp.delete_cookie(cookie)
    return resp


@app.get('/api/snapshots')
def snapshots():
    return jsonify(rows("""SELECT snapshot_id,source_release,scope,EXISTS
      (SELECT FROM import_batch b WHERE b.snapshot_id=d.snapshot_id) AS enriched
      FROM dataset_snapshot d ORDER BY (scope='catalog') DESC,enriched DESC,snapshot_id DESC"""))


@app.get('/api/<int:sid>/overview')
def overview(sid):
    if single("SELECT 1 FROM bulk_checkpoint WHERE snapshot_id=%s AND job='directory'",(sid,)):
        from resource_api import summary_for_catalog
        return summary_for_catalog(sid,rows,single)
    stats=single("""SELECT count(*) AS targets,
        (SELECT count(*) FROM compound WHERE snapshot_id=%s) AS compounds,
        (SELECT count(*) FROM activity WHERE snapshot_id=%s) AS activities,
        (SELECT count(*) FROM transcript WHERE snapshot_id=%s) AS transcripts
        FROM target WHERE snapshot_id=%s""",(sid,)*4)
    types=rows("""SELECT target_type,count(*) AS n FROM target WHERE snapshot_id=%s
        GROUP BY target_type ORDER BY n DESC,target_type""",(sid,))
    targets=rows("""SELECT t.chembl_id,t.name,t.organism,t.target_type,t.taxon_id,
        coalesce(e.n,0) AS n,r.verified,r.mismatches,r.status,
        coalesce(c.accessions,'') AS accessions,c.symbol
        FROM v_target t LEFT JOIN (SELECT snapshot_id,chembl_id,sum(measurements)::int n
          FROM v_target_evidence_summary WHERE snapshot_id=%s GROUP BY 1,2) e USING(snapshot_id,chembl_id)
        JOIN v_target_transcript_summary r USING(snapshot_id,chembl_id)
        LEFT JOIN (SELECT tc.snapshot_id,tc.chembl_id,string_agg(DISTINCT c.accession,', ') accessions,
          string_agg(DISTINCT gn.symbol,', ') symbol FROM target_component tc
          JOIN component c USING(snapshot_id,chembl_component_id)
          LEFT JOIN v_mapping m ON c.component_type='PROTEIN' AND (c.snapshot_id,c.accession)=(m.snapshot_id,m.accession)
          LEFT JOIN gene gn ON (m.snapshot_id,m.gene_id)=(gn.snapshot_id,gn.gene_id)
          WHERE tc.snapshot_id=%s GROUP BY 1,2) c USING(snapshot_id,chembl_id)
        WHERE t.snapshot_id=%s ORDER BY n DESC,length(t.chembl_id),t.chembl_id""",(sid,sid,sid))
    distribution=rows("""SELECT standard_type,CASE WHEN value_nm<1 THEN 0 WHEN value_nm<10 THEN 1
        WHEN value_nm<100 THEN 2 WHEN value_nm<1000 THEN 3 WHEN value_nm<10000 THEN 4 ELSE 5 END AS bin,
        count(*) AS n FROM v_exact_eligible_activity WHERE snapshot_id=%s AND standard_type IS NOT NULL
        GROUP BY 1,2 ORDER BY 1,2""",(sid,))
    return jsonify(stats=stats,types=types,targets=targets,distribution=distribution)


@app.get('/api/<int:sid>/targets/<tid>')
def detail(sid,tid):
    tid=tid.upper()
    if (request.args.get('only','activities')!='activities' or request.args.get('exact','0') not in ('0','1')
        or any(len(request.args.get(k,''))>50 for k in ('units','cid'))):abort(400)
    offset=integer('offset',0,100000000,0)
    params=(sid,tid)
    if not single("SELECT 1 FROM target WHERE snapshot_id=%s AND chembl_id=%s",params):
        abort(404)
    components=rows("""SELECT c.accession,c.description,c.component_type,p.function_text
        FROM target_component tc JOIN component c USING(snapshot_id,chembl_component_id)
        LEFT JOIN protein p ON c.component_type='PROTEIN' AND (p.snapshot_id,p.accession)=(c.snapshot_id,c.accession)
        WHERE tc.snapshot_id=%s AND tc.chembl_id=%s ORDER BY c.chembl_component_id""",params)
    acts=activity_page(rows,dict(s=sid,raw=tid,off=offset))
    if request.args.get('only')=='activities':
        return jsonify(activities=acts[:100],more=len(acts)>100)
    # 按靶点的实验编号查部分索引，避免合并扫描所有靶点的合格测定。
    eligible=rows("""SELECT DISTINCT x.standard_type FROM assay s CROSS JOIN LATERAL (
        SELECT b.standard_type FROM activity b WHERE b.snapshot_id=s.snapshot_id AND b.assay_id=s.assay_id
        AND b.standard_type IS NOT NULL AND b.standard_relation='=' AND b.potential_duplicate IS FALSE
        AND b.data_validity_comment IS NULL AND to_nm(b.standard_value,b.standard_units)>0
        AND b.standard_value<'Infinity'::numeric OFFSET 0) x
        WHERE s.snapshot_id=%s AND s.target_id=%s ORDER BY 1""",params)
    proteins="""WITH proteins AS (SELECT DISTINCT snapshot_id,accession FROM target_component
         JOIN component USING(snapshot_id,chembl_component_id) WHERE snapshot_id=%s AND chembl_id=%s
         AND component_type='PROTEIN') """
    maps=rows(proteins+"""SELECT m.*,length(d.sequence) AS bases FROM proteins JOIN v_checked_mapping m
        USING(snapshot_id,accession) LEFT JOIN cdna d USING(snapshot_id,transcript_id)
        WHERE m.ref_gene_id=m.gene_id ORDER BY m.accession,m.transcript_id,m.isoform_id""",params)
    go=rows(proteins+"""SELECT a.accession,a.go_id,g.name,a.qualifier,a.evidence,a.assigned_by,a.gene_product_id,
        a.eco,a.annotated_on::text AS annotated_on,a.evidence_source,
        (SELECT string_agg(reference_id,'|' ORDER BY reference_id) FROM annotation_reference r
         WHERE (r.snapshot_id,r.annotation_id)=(a.snapshot_id,a.annotation_id)) AS reference_id
        FROM proteins JOIN v_annotation a USING(snapshot_id,accession) JOIN go_term g USING(snapshot_id,go_id)
        ORDER BY a.accession,g.aspect,a.go_id,a.annotation_id""",params)
    related=rows(proteins+"""SELECT t.transcript_id,t.version,t.biotype,t.is_canonical,t.gene_id,t.translation_id
        FROM transcript t JOIN (SELECT DISTINCT snapshot_id,gene_id FROM proteins JOIN v_checked_mapping
          USING(snapshot_id,accession) WHERE mapping_status='verified' OR sequence_check IN ('identical','rna_changed_same_protein')) ids USING(snapshot_id,gene_id)
        ORDER BY t.is_canonical DESC,t.transcript_id""",params)
    mechanisms=rows("""SELECT m.compound_id,c.name,m.action_type,m.description,array_agg(m.mechanism_id ORDER BY m.mechanism_id) AS source_ids FROM mechanism m
        JOIN compound c USING(snapshot_id,compound_id) WHERE m.snapshot_id=%s AND m.target_id=%s GROUP BY m.compound_id,c.name,m.action_type,m.description ORDER BY min(m.mechanism_id)""",params)
    xrefs=rows(proteins+"""SELECT x.* FROM proteins JOIN rna_xref x USING(snapshot_id,accession)
        WHERE NOT EXISTS(SELECT FROM v_mapping m WHERE (m.snapshot_id,m.transcript_id,m.isoform_id)=
              (x.snapshot_id,x.transcript_id,x.isoform_label))""",params)
    return jsonify(components=components,activities=acts[:100],more=len(acts)>100,maps=maps,go=go,related=related,
                   mechanisms=mechanisms,xrefs=xrefs,eligible=[r["standard_type"] for r in eligible])


def field(key):
    val=request.json.get(key)
    if not isinstance(val,str) or not 1<=len(val.strip())<=200 or '\x00' in val:
        abort(400)
    return val.strip()


@app.post('/api/admin/<int:sid>/sets')
def create(sid):
    owner=g.user['username']
    key,name,reason,tid,kind=[field(k) for k in ('key','name','reason','target','kind')]
    if not re.fullmatch('[a-zA-Z0-9-]{8,64}',key):
        abort(400)
    try:
        cap=Decimal(str(request.json['cap']))
        if not cap.is_finite() or not Decimal('1e-12')<=cap<=Decimal('1e15'):
            abort(400)
    except (InvalidOperation,KeyError):
        abort(400)
    tid,kind=tid.upper(),measurement(kind)
    data=rows("""SELECT compound_id,array_agg(activity_id ORDER BY activity_id) AS ids
        FROM v_exact_eligible_activity WHERE snapshot_id=%s AND target_id=%s AND standard_type=%s
        AND value_nm<=%s GROUP BY compound_id ORDER BY compound_id""",(sid,tid,kind,cap))
    if not data:
        return jsonify(error='没有符合阈值的合格测定'),400
    rule='web-'+key
    g.db.execute("INSERT INTO selection_rule VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                 (sid,owner,rule,tid,kind,cap))
    if not single("""SELECT 1 FROM selection_rule WHERE snapshot_id=%s AND owner_name=%s AND rule_name=%s
        AND target_id=%s AND standard_type=%s AND max_nm=%s""",(sid,owner,rule,tid,kind,cap)):
        abort(409)
    try:
        version=candidates.save(g.db,sid,owner,key,name,rule,[(r['compound_id'],reason,r['ids']) for r in data])
    except ValueError:
        abort(409)
    return jsonify(version=version,count=len(data))


@app.patch('/api/admin/sets/<key>')
def edit_set(key):
    version=request.json.get('version')
    if type(version) is not int or version<1:
        abort(400)
    try:
        return jsonify(version=candidates.revise(g.db,g.user['username'],key,version,field('compound'),field('reason')))
    except ValueError:
        abort(409)


@app.get('/api/admin/log')
def audit():
    from comparison_api import arg, paging
    p=paging(0)
    p.update(actor=arg("actor"),action=arg("action"))
    if p["action"] not in ("","create","revise"):
        abort(400)
    return jsonify(rows("""SELECT actor,action,old_value,new_value,logged_at FROM audit_log
        WHERE (%(actor)s='' OR actor=%(actor)s)
        AND (%(action)s='' OR split_part(action,' ',1)=%(action)s)
        ORDER BY event_id DESC LIMIT %(size)s OFFSET %(offset)s""",p))


from resource_api import register,activity_page
register(app,rows,single)
import export_api
export_api.register(app,rows,single)
import sequence_api
sequence_api.register(app,rows,single)
import comparison_api
comparison_api.register(app,rows,single)
import go_context
go_context.register(app,rows,single)
import related_api
related_api.register(app,rows,single)

@app.get('/api/health')
def health():
    if not single("SELECT 1 AS ok FROM dataset_snapshot LIMIT 1"):return jsonify(error="尚未导入数据"),503
    return jsonify(status="ok",database="ready")

class VersionedAPI:
    """Map the published v1 prefix before Flask routing and all auth checks."""
    def __init__(self,inner):self.inner=inner
    def __call__(self,environ,start_response):
        path=environ.get('PATH_INFO','')
        if path.startswith('/api/v1/'):
            environ['PATH_INFO']='/api/'+path[len('/api/v1/'):]
        return self.inner(environ,start_response)

app.wsgi_app=VersionedAPI(app.wsgi_app)

def serve(port,minutes):
    from werkzeug.serving import make_server
    from threading import Timer
    with make_server('127.0.0.1',port,app,threaded=True) as http:
        print(f'http://127.0.0.1:{http.server_port}/ · {minutes} 分钟自动退出，Ctrl+C 提前关闭',flush=True)
        timer=Timer(60*minutes,http.shutdown)
        timer.daemon=True
        timer.start()
        try:http.serve_forever()
        finally:timer.cancel()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--init',action='store_true',help='只初始化')
    parser.add_argument('--port',type=int,default=0,help='默认由系统分配空闲端口')
    parser.add_argument('--minutes',type=int,default=30,choices=range(1,121),metavar='1-120')
    args=parser.parse_args()
    local_db.check_data_location()
    if args.init:setup()
    else:
        local_db.start()
        serve(args.port,args.minutes)
