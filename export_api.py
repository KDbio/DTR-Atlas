"""One-object exports: one GO assertion per row, one transcript/peak overlap per row."""
import csv,io,re
from query_rules import stable_id,integer
from flask import request,jsonify,Response,abort
LIMIT=20000
ASPECTS={'biological_process','molecular_function','cellular_component'}
# Materialize the small scope first. Do not multiply annotation counts by isoforms.
TARGET="""SELECT DISTINCT tc.snapshot_id,c.accession FROM target_component tc
 JOIN component c USING(snapshot_id,chembl_component_id)
 WHERE tc.snapshot_id=%(s)s AND tc.chembl_id=%(id)s AND c.component_type='PROTEIN'
 AND c.accession IS NOT NULL"""
GENE="""SELECT DISTINCT t.snapshot_id,i.accession FROM transcript t
 JOIN protein_transcript_map m USING(snapshot_id,transcript_id)
 JOIN isoform i USING(snapshot_id,isoform_id)
 WHERE t.snapshot_id=%(s)s AND t.gene_id=%(id)s AND m.ref_gene_id=t.gene_id"""
PROTEIN="""SELECT snapshot_id,accession FROM protein WHERE snapshot_id=%(s)s AND accession=%(id)s"""
OBJECTS={
 'gene':("SELECT gene_id AS id,symbol AS name,species AS context FROM gene WHERE snapshot_id=%(s)s AND gene_id=%(id)s",GENE),
 'target':("SELECT chembl_id AS id,name,organism AS context FROM v_target WHERE snapshot_id=%(s)s AND chembl_id=%(id)s",TARGET),
 'protein':("""SELECT coalesce(p.accession,c.accession) AS id,coalesce(p.name,c.name) AS name,p.taxon_id::text AS context
            FROM (SELECT accession,name,taxon_id FROM protein WHERE snapshot_id=%(s)s AND accession=%(id)s) p
            FULL JOIN (SELECT accession,min(description) AS name FROM component
              WHERE snapshot_id=%(s)s AND accession=%(id)s AND component_type='PROTEIN' GROUP BY accession) c USING(accession)""",PROTEIN)
}
GO="""SELECT a.snapshot_id,%(kind)s::text AS scope,%(id)s::text AS scope_id,
 a.accession,p.symbol AS protein_symbol,pr.taxon_id,a.annotation_id,a.go_id,g.name AS term,g.aspect,
 a.gene_product_id,a.evidence_source,a.source_line,a.with_from,a.extension,
 a.qualifier,a.evidence,a.eco,a.assigned_by,a.annotated_on::text AS annotated_on,
 (SELECT string_agg(reference_id,'|' ORDER BY reference_id) FROM annotation_reference r
  WHERE (r.snapshot_id,r.annotation_id)=(a.snapshot_id,a.annotation_id)) AS refs,
 a.file_label AS source_file,f.url AS source_url,f.sha256 AS source_sha256
 FROM proteins u JOIN v_annotation a USING(snapshot_id,accession)
 JOIN protein pr USING(snapshot_id,accession)
 LEFT JOIN protein_symbol p USING(snapshot_id,accession)
 JOIN go_term g USING(snapshot_id,go_id)
 JOIN source_file f ON (f.snapshot_id,f.file_label)=(a.snapshot_id,a.file_label)
 WHERE (%(aspect)s='' OR g.aspect=%(aspect)s)
 ORDER BY a.accession,g.aspect,a.go_id,a.annotation_id"""
TSS="""SELECT t.snapshot_id,%(kind)s::text AS scope,%(id)s::text AS scope_id,t.gene_id,t.symbol,t.species,
 t.assembly,t.region,t.strand,t.transcript_id,t.version,t.is_canonical,t.biotype,t.tss1 AS annotated_tss_1based,
 t.file_label AS transcript_source,hit.file_label AS encode_file,hit.line_no AS bed_line,
 hit.chrom,hit.start0 AS bed_start0,hit.end0 AS bed_end0,hit.bed_score,
 hit.experiment,hit.term_id,hit.term_name AS biosample,hit.genome_annotation,hit.assay,
 hit.url AS source_url,hit.sha256 AS source_sha256
 FROM selected t LEFT JOIN LATERAL (
 SELECT p.*,e.experiment,e.assay,e.term_id,b.term_name,a.genome_annotation,f.url,f.sha256
 FROM tss_peak p JOIN v_tss_track a USING(snapshot_id,file_label)
 JOIN v_tss_experiment e USING(experiment) JOIN tss_biosample b USING(term_id)
 JOIN source_file f USING(snapshot_id,file_label)
 WHERE p.snapshot_id=t.snapshot_id AND t.species='homo_sapiens' AND t.assembly=a.assembly
 AND p.chrom='chr'||CASE WHEN t.region='MT' THEN 'M' ELSE t.region END AND p.strand=t.strand
 AND int4range(p.start0,p.end0,'[)') @> (t.tss1-1)::int
 OFFSET 0) hit ON true
 WHERE NOT %(hits)s OR hit.file_label IS NOT NULL
 ORDER BY t.is_canonical DESC,t.transcript_id,hit.term_name,hit.file_label,hit.line_no"""

def dataset(kind,mode):
    common="WITH proteins AS MATERIALIZED ("+OBJECTS[kind][1]+") "
    if mode=='go':return common+GO
    if kind=='gene':
        return """WITH selected AS MATERIALIZED (SELECT * FROM v_transcript_start
          WHERE snapshot_id=%(s)s AND gene_id=%(id)s) """+TSS
    return common+""", selected AS MATERIALIZED (SELECT t.* FROM v_transcript_start t
      JOIN (SELECT DISTINCT m.snapshot_id,m.transcript_id FROM proteins
       JOIN v_mapping m USING(snapshot_id,accession) WHERE m.ref_gene_id=m.gene_id)
       matched USING(snapshot_id,transcript_id)) """+TSS

def safe(v):
    if isinstance(v,str) and v not in ('=','+','-') and v.lstrip().startswith(('=','+','-','@')):return "'"+v
    return v

def register(app,rows,single):
    @app.get('/api/<int:sid>/export-objects')
    def export_objects(sid):
        q=request.args.get('q','').strip().upper()
        if not q or len(q)>90 or '\x00' in q:abort(400)
        params=dict(s=sid,id=stable_id(sid,'gene',q,single))
        if not params['id']:return jsonify(items=[],more=False)
        genes=rows(OBJECTS['gene'][0]+" OR (snapshot_id=%(s)s AND upper(symbol)=%(id)s) ORDER BY context,id LIMIT 51",params)
        results=[dict(r,kind='gene') for r in genes]
        for kind in ['target','protein']:
            r=single(OBJECTS[kind][0],params)
            if r:results.append(dict(r,kind=kind))
        return jsonify(items=results[:50],more=len(results)>50)

    @app.get('/api/<int:sid>/exports/<kind>/<oid>/<mode>')
    def export_data(sid,kind,oid,mode):
        if kind not in OBJECTS or mode not in ('go','tss'):abort(404)
        if not re.fullmatch('[A-Za-z0-9_.-]{1,90}',oid):abort(400)
        aspect=request.args.get('aspect','')
        hits=request.args.get('hits','0')
        fmt=request.args.get('format','json')
        if (fmt not in ('csv','json') or hits not in ('0','1') or (aspect and aspect not in ASPECTS)
            or (mode=='go' and hits!='0') or (mode=='tss' and aspect)):abort(400)
        oid=stable_id(sid,kind,oid,single)
        if not oid:abort(404)
        args=dict(s=sid,kind=kind,id=oid,aspect=aspect,hits=hits=='1',cap=LIMIT+1)
        page=integer('page',1,max(1,(LIMIT+19)//20))
        obj=single(OBJECTS[kind][0],args)
        if not obj:abort(404)
        query=dataset(kind,mode)
        # Bound both the preview and the download. No silent truncation.
        if fmt=='json':
            args['off']=(page-1)*20
            order="accession,aspect,go_id,annotation_id" if mode=='go' else "is_canonical DESC,transcript_id,biosample,encode_file,bed_line"
            # Count the bounded set independently of the page, including beyond its end.
            records=rows("WITH result AS MATERIALIZED ("+query+""" LIMIT %(cap)s)
                SELECT page.*,n.total AS _n FROM (SELECT count(*) AS total FROM result) n
                LEFT JOIN LATERAL (SELECT * FROM result ORDER BY """+order+"""
                  LIMIT 20 OFFSET %(off)s) page ON true ORDER BY """+order,args)
            total=records[0]['_n']
            if records[0]['snapshot_id'] is None:records=[]
            for row in records:row.pop('_n')
            return jsonify(object=obj,items=records,total=total,limit=LIMIT,overflow=total>LIMIT)
        records=rows(query+" LIMIT %(cap)s",args)
        if len(records)>LIMIT:return jsonify(error='超过 20,000 行，请缩小筛选范围。'),413
        if not records:return jsonify(error='未找到符合条件的记录'),404
        stream=io.StringIO(newline='')
        w=csv.writer(stream)
        w.writerow(records[0].keys())
        for r in records:w.writerow(safe(v) for v in r.values())
        return Response('\ufeff'+stream.getvalue(),content_type='text/csv; charset=utf-8',
           headers={'Content-Disposition':f'attachment; filename="DTR-{sid}-{kind}-{oid}-{mode}.csv"',
                    'X-Row-Count':str(len(records))})
