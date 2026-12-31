"""Resource-specific search. Never send the full activity corpus to the browser."""
import re
from query_rules import integer,measurement,parse_ensembl,stable_id,protein_ids
from decimal import Decimal, InvalidOperation
from flask import request,abort,jsonify

def summary_for_catalog(sid,rows,single):
    from flask import current_app
    return current_app.view_functions['resources'](sid)

EVIDENCE = """SELECT a.activity_id,a.compound_id,a.assay_id,a.standard_type,a.standard_relation,
        a.standard_value,a.standard_units,a.potential_duplicate,a.data_validity_comment,
        s.target_id,s.confidence_score,s.description,s.relationship_type,s.variant_description,
        d.pubmed_id,d.doi,d.title,d.document_id,d.pub_year,d.journal,
        v.value_nm,a.published_type,a.published_value,a.published_units,a.published_relation,c.name
        FROM activity a JOIN assay s USING(snapshot_id,assay_id) JOIN compound c USING(snapshot_id,compound_id)
        LEFT JOIN document d ON (a.snapshot_id,coalesce(a.document_id,s.document_id))=(d.snapshot_id,d.document_id)
        LEFT JOIN v_exact_eligible_activity v ON (v.snapshot_id,v.activity_id)=(a.snapshot_id,a.activity_id)
        WHERE a.snapshot_id=%(s)s AND """

def activity_page(rows,params,limit=101):
    """Seek by assay first so a common target does not force a global activity sort."""
    params['lim']=limit
    params['measure']=measurement(request.args.get('measure','').strip()) if limit==101 else ''
    condition=' AND b.standard_type=%(measure)s' if params['measure'] else ''
    params['units']=request.args.get('units','').strip() if limit==101 else ''
    params['cid']=request.args.get('cid','').strip().upper() if limit==101 else ''
    if params['cid'] and not re.fullmatch('CHEMBL[0-9]+',params['cid']):abort(400)
    if params['units']:
        condition+=' AND b.standard_units=%(units)s'
    if params['cid']:
        condition+=' AND b.compound_id=%(cid)s'
    bound=request.args.get('max_nm','').strip() if limit==101 else ''
    if bound:
        try:
            cap=Decimal(bound)
            if not params['measure'] or not cap.is_finite() or not Decimal('1e-12')<=cap<=Decimal('1e15'):
                abort(400)
        except InvalidOperation:
            abort(400)
        params['cap']=cap
        condition+=' AND to_nm(b.standard_value,b.standard_units)<=%(cap)s'
    if limit==101 and (bound or request.args.get('exact')=='1'):
        condition+=""" AND b.standard_relation='=' AND b.potential_duplicate IS FALSE
            AND b.data_validity_comment IS NULL AND to_nm(b.standard_value,b.standard_units)>0
            AND b.standard_value<'Infinity'::numeric"""
    if params['cid']:
        ids=rows("""SELECT b.activity_id FROM activity b JOIN assay y USING(snapshot_id,assay_id)
          WHERE b.snapshot_id=%(s)s AND y.target_id=%(raw)s""" + condition +
          " ORDER BY y.assay_id,b.activity_id LIMIT %(lim)s OFFSET %(off)s",params)
    else:
        ids=rows("""SELECT x.activity_id FROM assay y CROSS JOIN LATERAL (
          SELECT b.activity_id FROM activity b WHERE b.snapshot_id=%(s)s AND b.assay_id=y.assay_id"""
          +condition+""" ORDER BY b.activity_id LIMIT (%(off)s::bigint+%(lim)s)) x
          WHERE y.snapshot_id=%(s)s AND y.target_id=%(raw)s
          ORDER BY y.assay_id,x.activity_id LIMIT %(lim)s OFFSET %(off)s""",params)
    records=[]
    if ids:
        params['ids']=[x['activity_id'] for x in ids]
        if limit==101:
            query=EVIDENCE+'a.activity_id=ANY(%(ids)s)'
        else:
            query="""SELECT a.activity_id,a.compound_id,a.assay_id,s.target_id,a.standard_type,
                a.standard_value,a.standard_units,a.standard_relation,coalesce(a.document_id,s.document_id) document_id
                FROM activity a JOIN assay s USING(snapshot_id,assay_id)
                WHERE a.snapshot_id=%(s)s AND a.activity_id=ANY(%(ids)s)"""
        records=rows(query+' ORDER BY a.assay_id,a.activity_id',params)
    if limit==21:return jsonify(items=records[:20],more=len(records)>20)
    return records

# For completed bulk imports use the same exact imported counts as /resources.
# Seek from the nearer end, page only primary keys, and hydrate at most 21 rows.
# Incomplete imports and pilot snapshots always use the forward index.
def catalog_slice(rows,single,kind,p):
    table,key,origin={
        'activity':('activity','activity_id','activities'),
        'rna':('transcript','transcript_id',None),
        'drugs':('compound','compound_id','molecule_dictionary')
    }[kind]
    limit,offset,direction=21,p['off'],'ASC'
    if offset>10000:
        if origin:
            size=single("""SELECT b.n-coalesce(r.rejected,0) AS n
               FROM bulk_checkpoint b LEFT JOIN v_rejection_counts r
               ON r.snapshot_id=b.snapshot_id AND r.origin=%s
               WHERE b.snapshot_id=%s AND b.job=%s AND b.complete""",(origin,p['s'],table))
        else:
            size=single("""SELECT sum(n)::bigint AS n FROM bulk_checkpoint
               WHERE snapshot_id=%s AND complete AND job LIKE '%%.gtf.gz' HAVING count(*)=3""",(p['s'],))
        if size and offset>size['n']//2:
            remaining=size['n']-offset
            if remaining<=0:return []
            direction,limit,offset='DESC',min(remaining,21),max(0,remaining-21)
    selected=rows(f"""SELECT {key} AS id FROM {table} WHERE snapshot_id=%s
        ORDER BY {key} {direction} LIMIT %s OFFSET %s""",(p['s'],limit,offset))
    return [r['id'] for r in selected]


def register(app,rows,single):
    @app.get('/api/<int:sid>/resources')
    def resources(sid):
        params={'s':sid}
        jobs=rows('SELECT job,n,complete,updated_at FROM bulk_checkpoint WHERE snapshot_id=%(s)s ORDER BY job',params)
        done={x['job']:x['n'] for x in jobs if x['complete']}
        rejected={r['origin']:r['rejected'] for r in rows(
            'SELECT origin,rejected FROM v_rejection_counts WHERE snapshot_id=%(s)s',params)}
        result={'rejected':sum(rejected.values())}
        def total(table):
            return single('SELECT count(*) n FROM '+table+' WHERE snapshot_id=%(s)s',params)['n']
        for key,table in [('targets','target'),('genes','gene'),('go','v_annotation'),('mechanism','mechanism'),('protein','protein'),('terms','go_term')]:
            result[key]=total(table)
        for key,table,origin in [('drugs','compound','molecule_dictionary'),('activity','activity','activities'),
                                 ('assays','assay','assays'),('documents','document','docs')]:
            result[key]=done[table]-rejected.get(origin,0) if table in done else total(table)
        gtf=[n for label,n in done.items() if label.endswith('.gtf.gz')]
        result['rna']=sum(gtf) if len(gtf)==3 else total('transcript')
        result['protein_catalog']=single("""SELECT count(*) AS n FROM (SELECT accession FROM protein WHERE snapshot_id=%(s)s
           UNION SELECT accession FROM component WHERE snapshot_id=%(s)s AND component_type='PROTEIN' AND accession IS NOT NULL) x""",params)['n']
        result['mapping']={r['mapping_status']:r['n'] for r in rows(
            'SELECT mapping_status,n FROM mv_mapping_counts WHERE snapshot_id=%(s)s',params)}
        result['xref']=sum(result['mapping'].values())
        result['rna_checked']=done.get('rna_release_check',0)
        result['rna_same_protein']=single("SELECT count(*) n FROM v_rna_comparison WHERE snapshot_id=%s AND sequence_check='rna_changed_same_protein'",(sid,))['n'] if result['rna_checked'] else 0
        result['goa']=done.get('quickgo',0)
        return jsonify(stats=result,jobs=jobs,types=rows('SELECT target_type,count(*) n FROM target WHERE snapshot_id=%(s)s GROUP BY 1 ORDER BY 2 DESC',params))

    @app.get('/api/<int:sid>/find/<kind>')
    def find(sid,kind):
        q=request.args.get('q','').strip()
        page=integer('page',1,5000000)
        params=dict(s=sid,q='%'+q.replace('!','!!').replace('%','!%').replace('_','!_')+'%',raw=q.upper(),
                    off=(page-1)*20,typ=request.args.get('type','').strip())
        typ=params['typ']
        if typ and kind!='targets' and (kind,typ) not in {('drugs','phase'),('rna','linked')}:abort(400)
        if typ and kind=='targets':
            params['typ']=typ.upper()
            if not single("SELECT 1 FROM target WHERE snapshot_id=%s AND target_type=%s LIMIT 1",(sid,params['typ'])):abort(400)
        if request.args.get('match')=='text' and kind not in ('proteins','go','targets'):abort(400)
        raw=params['raw']
        exact=protein_ids(sid,raw,rows) if kind in ('targets','go','proteins') else None
        params['acc']=exact
        if kind in ('genes','rna'):
            _,entity,_=parse_ensembl(raw)
            domain={'G':'gene','T':'rna','P':'translation'}.get(entity)
            if domain:
                valid=stable_id(sid,domain,raw,single)
                if not valid:return jsonify(items=[],more=False)
                params['id']=valid
            else:params['id']=raw
        # Empty searches use key ordering. Nonempty searches allow names, identifiers and cross-links.
        where='';order=''
        if not q and not typ and kind in ('drugs','activity','rna'):
            params['page_ids']=catalog_slice(rows,single,kind,params)
            if not params['page_ids']:return jsonify(items=[],more=False)
            params['off']=0
        if kind=='targets':
            query="""SELECT t.*,x.symbol,x.accessions,
                (SELECT count(*) FROM mechanism m WHERE m.snapshot_id=t.snapshot_id AND m.target_id=t.chembl_id) AS mechanisms
                FROM v_target t LEFT JOIN LATERAL (
                   SELECT string_agg(DISTINCT c.accession,', ') accessions,string_agg(DISTINCT p.symbol,', ') symbol
                   FROM target_component tc JOIN component c USING(snapshot_id,chembl_component_id)
                   LEFT JOIN protein_symbol p USING(snapshot_id,accession)
                   WHERE tc.snapshot_id=t.snapshot_id AND tc.chembl_id=t.chembl_id) x ON true
                WHERE t.snapshot_id=%(s)s AND (%(typ)s='' OR t.target_type=%(typ)s)"""
            if q and params['raw'].startswith('CHEMBL') and params['raw'][6:].isdigit():
                where=' AND t.chembl_id=%(raw)s'
            elif exact:
                where=""" AND EXISTS (SELECT 1 FROM target_component tc JOIN component c USING(snapshot_id,chembl_component_id)
                WHERE (tc.snapshot_id,tc.chembl_id)=(t.snapshot_id,t.chembl_id)
                AND c.component_type='PROTEIN' AND c.accession=ANY(%(acc)s))"""
            elif q:where=""" AND (t.chembl_id=%(raw)s OR t.name ILIKE %(q)s ESCAPE '!' OR x.symbol ILIKE %(q)s ESCAPE '!'
                           OR x.accessions ILIKE %(q)s ESCAPE '!' OR t.organism ILIKE %(q)s ESCAPE '!')"""
            order="(upper(x.symbol)=%(raw)s) DESC NULLS LAST,mechanisms DESC,t.chembl_id"
        elif kind=='drugs':
            query="""SELECT c.compound_id,c.name,c.max_phase,
                (SELECT count(*) FROM mechanism m WHERE (m.snapshot_id,m.compound_id)=(c.snapshot_id,c.compound_id)) AS mechanisms
                FROM compound c WHERE c.snapshot_id=%(s)s"""
            if 'page_ids' in params:where=' AND c.compound_id=ANY(%(page_ids)s)'
            if typ=='phase':where+=' AND c.max_phase>=0.5'
            if q:where+= " AND c.compound_id=%(raw)s" if re.fullmatch(r'CHEMBL[0-9]+',raw) else " AND c.name IS NOT NULL AND c.name ILIKE %(q)s ESCAPE '!'"
            order='(upper(c.name)=%(raw)s) DESC NULLS LAST,c.compound_id' if q else 'length(c.compound_id),c.compound_id' if params['typ']=='phase' else 'c.compound_id'
        elif kind=='genes':
            query="""SELECT g.gene_id,g.symbol,g.species,g.version,g.assembly,g.region,
                (SELECT count(*) FROM transcript t WHERE t.snapshot_id=g.snapshot_id AND t.gene_id=g.gene_id) AS transcripts
                FROM gene g WHERE g.snapshot_id=%(s)s"""
            if q:
                where=" AND g.gene_id=%(id)s" if entity=='G' else " AND (g.gene_id=%(id)s OR upper(g.symbol)=%(raw)s)"
            order="g.gene_id"
        elif kind=='proteins':
            query="""WITH catalog AS (SELECT p.accession,coalesce(p.name,(SELECT min(c.description) FROM component c
                    WHERE c.snapshot_id=p.snapshot_id AND c.accession=p.accession AND c.component_type='PROTEIN')) AS name,
                    p.taxon_id,p.snapshot_id,TRUE AS annotated FROM protein p WHERE p.snapshot_id=%(s)s
                  UNION ALL SELECT c.accession,min(c.description),NULL::int,c.snapshot_id,FALSE FROM component c
                  WHERE c.snapshot_id=%(s)s AND c.component_type='PROTEIN' AND c.accession IS NOT NULL
                    AND NOT EXISTS(SELECT FROM protein p WHERE p.snapshot_id=c.snapshot_id AND p.accession=c.accession)
                  GROUP BY c.snapshot_id,c.accession)
                SELECT p.accession,s.symbol,p.name,p.taxon_id,p.annotated,
                EXISTS(SELECT 1 FROM component c JOIN component_sequence cs USING(snapshot_id,chembl_component_id)
                 WHERE c.snapshot_id=p.snapshot_id AND c.component_type='PROTEIN' AND c.accession=p.accession) AS has_sequence
                FROM catalog p LEFT JOIN protein_symbol s USING(snapshot_id,accession) WHERE p.snapshot_id=%(s)s"""
            if exact:where=" AND p.accession=ANY(%(acc)s)"
            elif q:where=" AND (p.accession=%(raw)s OR upper(s.symbol)=%(raw)s OR p.name ILIKE %(q)s ESCAPE '!')"
            order="(p.accession=%(raw)s) DESC,(upper(s.symbol)=%(raw)s) DESC NULLS LAST,p.accession"
        elif kind=='rna':
            query="""SELECT t.transcript_id,t.version,t.biotype,t.gene_id,g.symbol,g.species,t.translation_id,
               t.is_canonical,t.start_pos,t.end_pos,g.region,g.assembly,
               (SELECT string_agg(DISTINCT i.accession,', ') FROM protein_transcript_map m
                JOIN isoform i USING(snapshot_id,isoform_id)
                WHERE (m.snapshot_id,m.transcript_id)=(t.snapshot_id,t.transcript_id) AND m.ref_gene_id=t.gene_id) AS accessions
               FROM transcript t JOIN gene g USING(snapshot_id,gene_id) WHERE t.snapshot_id=%(s)s"""
            linked=params['typ']=='linked'
            if q or linked:
                ids="""SELECT transcript_id FROM transcript WHERE snapshot_id=%(s)s AND transcript_id=%(id)s
                  UNION SELECT transcript_id FROM transcript WHERE snapshot_id=%(s)s AND gene_id=%(id)s
                  UNION SELECT transcript_id FROM transcript WHERE snapshot_id=%(s)s AND translation_id=%(id)s
                  UNION SELECT transcript_id FROM gene JOIN transcript USING(snapshot_id,gene_id)
                         WHERE snapshot_id=%(s)s AND upper(symbol)=%(raw)s
                  UNION SELECT transcript_id FROM v_mapping WHERE snapshot_id=%(s)s
                         AND (accession=%(raw)s OR isoform_id=%(raw)s) AND ref_gene_id=gene_id"""
                mapped="SELECT transcript_id FROM v_mapping WHERE snapshot_id=%(s)s AND ref_gene_id=gene_id"
                if entity:
                    field={'G':'gene_id','T':'transcript_id','P':'translation_id'}[entity]
                    ids=f"SELECT transcript_id FROM transcript WHERE snapshot_id=%(s)s AND {field}=%(id)s"
                if not q:ids=mapped
                elif linked:ids="("+ids+") INTERSECT "+mapped
                page_ids=rows("SELECT DISTINCT transcript_id FROM ("+ids+") hits ORDER BY 1 LIMIT 21 OFFSET %(off)s",params)
                if not page_ids:return jsonify(items=[],more=False)
                params['off']=0
                params['ids']=[row['transcript_id'] for row in page_ids]
                where=" AND t.transcript_id=ANY(%(ids)s)"
            else:
                where=" AND t.transcript_id=ANY(%(page_ids)s)"
            order="t.transcript_id"
        elif kind=='go':
            query="""SELECT a.accession,p.symbol,a.go_id,g.name,g.aspect,a.evidence,a.assigned_by,a.qualifier,a.annotation_id,
                 a.gene_product_id,a.eco,a.annotated_on::text AS annotated_on,a.evidence_source,
                 (SELECT string_agg(reference_id,'|' ORDER BY reference_id) FROM annotation_reference ref
                   WHERE (ref.snapshot_id,ref.annotation_id)=(a.snapshot_id,a.annotation_id)) AS refs
                 FROM v_annotation a JOIN go_term g USING(snapshot_id,go_id)
                 LEFT JOIN protein_symbol p USING(snapshot_id,accession) WHERE a.snapshot_id=%(s)s"""
            if raw.startswith('GO:'):where=' AND a.go_id=%(raw)s'
            elif exact:where=" AND a.accession=ANY(%(acc)s)"
            elif re.fullmatch(r'[A-Z0-9]+-(?:PRO_)?[0-9]+',raw):where=" AND a.gene_product_id=%(raw)s"
            elif q:where=""" AND (a.accession=%(raw)s OR upper(p.symbol)=%(raw)s OR a.go_id=%(raw)s OR g.name ILIKE %(q)s ESCAPE '!')"""
            order='a.annotation_id'
        elif kind=='activity':
            # ChEMBL IDs identify the entity. Select a bounded page before fetching descriptions.
            if 'page_ids' in params:where=' AND a.activity_id=ANY(%(page_ids)s)'
            elif q and q.isascii() and q.isdigit():
                if int(q)>=2**63:abort(400)
                params['aid']=int(q)
                where=' AND a.activity_id=%(aid)s'
            elif q:
                if single('SELECT 1 FROM target WHERE snapshot_id=%(s)s AND chembl_id=%(raw)s',params):
                    return activity_page(rows,params,21)
                if single('SELECT 1 FROM assay WHERE snapshot_id=%(s)s AND assay_id=%(raw)s',params):
                    where=' AND a.assay_id=%(raw)s'
                else:
                    where=' AND a.compound_id=%(raw)s'
            query="""WITH selected AS MATERIALIZED (
                SELECT a.snapshot_id,a.activity_id FROM activity a WHERE a.snapshot_id=%(s)s""" + where + """
                ORDER BY a.activity_id LIMIT 21 OFFSET %(off)s)
                SELECT a.activity_id,a.compound_id,a.assay_id,s.target_id,a.standard_type,
                a.standard_value,a.standard_units,a.standard_relation,coalesce(a.document_id,s.document_id) document_id
                FROM selected JOIN activity a USING(snapshot_id,activity_id) JOIN assay s USING(snapshot_id,assay_id)
                ORDER BY a.activity_id"""
            records=rows(query,params)
            return jsonify(items=records[:20],more=len(records)>20)
        else:abort(404)
        records=rows(query+where+' ORDER BY '+order+' LIMIT 21 OFFSET %(off)s',params)
        return jsonify(items=records[:20],more=len(records)>20)

    @app.get('/api/<int:sid>/activities/<int:aid>')
    def evidence(sid,aid):
        if aid>=2**63:abort(400)
        record=single(EVIDENCE+'a.activity_id=%(aid)s',dict(s=sid,aid=aid))
        if not record:abort(404)
        if record['standard_type']:
            record['distribution']=single("""WITH cohort AS (
              SELECT CASE WHEN standard_relation='=' AND potential_duplicate IS FALSE
                AND data_validity_comment IS NULL AND standard_value<'Infinity'::numeric
                THEN to_nm(standard_value,standard_units) END nm
              FROM activity WHERE snapshot_id=%s AND assay_id=%s AND standard_type=%s)
              SELECT count(*) total, count(*) FILTER(WHERE nm>0) included,
                ARRAY[count(*) FILTER(WHERE nm>0 AND nm<1),count(*) FILTER(WHERE nm>=1 AND nm<10),
                      count(*) FILTER(WHERE nm>=10 AND nm<100),count(*) FILTER(WHERE nm>=100 AND nm<1000),
                      count(*) FILTER(WHERE nm>=1000 AND nm<10000),count(*) FILTER(WHERE nm>=10000)] bins
              FROM cohort""",(sid,record['assay_id'],record['standard_type']))
        return jsonify(record)

    @app.get('/api/<int:sid>/compound/<cid>')
    def compound(sid,cid):
        cid=cid.upper()
        rec=single("SELECT * FROM compound WHERE snapshot_id=%s AND compound_id=%s",(sid,cid))
        if not rec:abort(404)
        rec['links']=rows("""SELECT m.description,m.action_type,m.target_id,t.name,array_agg(m.mechanism_id ORDER BY m.mechanism_id) AS source_ids FROM mechanism m
              LEFT JOIN target t ON t.snapshot_id=m.snapshot_id AND t.chembl_id=m.target_id
              WHERE m.snapshot_id=%s AND m.compound_id=%s GROUP BY m.description,m.action_type,m.target_id,t.name ORDER BY min(m.mechanism_id)""",(sid,cid))
        return jsonify(rec)

    @app.get('/api/<int:sid>/protein/<accession>')
    def protein(sid,accession):
        accession=accession.upper()
        record=single('SELECT * FROM protein WHERE snapshot_id=%s AND accession=%s',(sid,accession))
        if not record:
            record=single("""SELECT snapshot_id,accession,description AS name,NULL::integer taxon_id,
                    NULL::text function_text,NULL::text file_label FROM component WHERE snapshot_id=%s
                    AND accession=%s AND component_type='PROTEIN' ORDER BY chembl_component_id LIMIT 1""",(sid,accession))
        if not record:abort(404)
        if not record['name']:
            record['name']=single("""SELECT min(description) AS name FROM component WHERE snapshot_id=%s
                  AND accession=%s AND component_type='PROTEIN'""",(sid,accession))['name']
        record['links']=rows("""SELECT DISTINCT t.chembl_id AS target_id,t.name FROM component c
         JOIN target_component tc USING(snapshot_id,chembl_component_id) JOIN target t USING(snapshot_id,chembl_id)
         WHERE c.snapshot_id=%s AND c.accession=%s AND c.component_type='PROTEIN' ORDER BY 1""",(sid,accession))
        return jsonify(record)
