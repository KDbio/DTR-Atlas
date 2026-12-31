"""Snapshot-local traversal shared by linked search and batch exports."""
import csv,io,json,re,struct,textwrap,zipfile
from flask import request,jsonify,abort,send_file,g
from query_rules import stable_id
from export_api import safe, TSS,GO,OBJECTS
from import_molecules import KEY as PCAMODEL
from import_sequence import KEY as ESM
from psycopg.rows import dict_row

KINDS=('compound','gene','rna','protein','target')
GROUPS=('genes','rna','proteins','targets','compounds','go','activity','tss','mechanisms','mappings')
FILES=GROUPS+('structures','fasta','esm')
SOURCES={
 'compound':'SELECT compound_id AS id,name FROM compound WHERE snapshot_id=%(s)s AND compound_id=%(id)s',
 'target':'SELECT chembl_id AS id,name FROM target WHERE snapshot_id=%(s)s AND chembl_id=%(id)s',
 'protein':"SELECT id,name FROM ("+OBJECTS['protein'][0]+") AS catalog",
 'gene':'SELECT gene_id AS id,symbol AS name FROM gene WHERE snapshot_id=%(s)s AND gene_id=%(id)s',
 'rna':'SELECT transcript_id AS id,biotype AS name FROM transcript WHERE snapshot_id=%(s)s AND transcript_id=%(id)s'
}
# Use only explicit transcript-to-isoform edges. Never infer an edge from a symbol.
def normalize(kind,oid):
    if kind not in KINDS or not isinstance(oid,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,80}',oid):
        abort(400)
    return oid.upper()

def scope(sid,kind,oid,rows,single,only=None):
    ident=stable_id(sid,kind,normalize(kind,oid),single)
    if not ident:return None
    p=dict(s=sid,id=ident,kind=kind,aspect='',hits=False,model=PCAMODEL.hex(),esm=ESM)
    root=single(SOURCES[kind],p)
    if not root:return None
    p['root']=root
    if (kind,only) in {('compound','structures'),('protein','esm'),('protein','fasta')}:
        p['proteins']=[ident] if kind=='protein' else []
        return p
    def ids(sql):return sorted({r['id'] for r in rows(sql,p) if r['id']})
    if kind in ('compound','target'):
        p['targets']=[ident] if kind=='target' else ids("""SELECT b.target_id AS id
            FROM activity a JOIN assay b USING(snapshot_id,assay_id)
            WHERE a.snapshot_id=%(s)s AND a.compound_id=%(id)s
            UNION SELECT target_id FROM mechanism WHERE snapshot_id=%(s)s AND compound_id=%(id)s""")
        p['proteins']=ids("""SELECT DISTINCT c.accession AS id FROM target_component t
            JOIN component c USING(snapshot_id,chembl_component_id)
            WHERE t.snapshot_id=%(s)s AND t.chembl_id=ANY(%(targets)s) AND c.component_type='PROTEIN'""")
    else:
        if kind=='gene':
            p['rna']=ids('SELECT transcript_id AS id FROM transcript WHERE snapshot_id=%(s)s AND gene_id=%(id)s')
        if kind=='rna':
            p['rna']=[ident]
        p['proteins']=[ident] if kind=='protein' else ids("""SELECT DISTINCT accession AS id FROM v_mapping
            WHERE snapshot_id=%(s)s AND transcript_id=ANY(%(rna)s) AND ref_gene_id=gene_id""")
        p['targets']=ids("""SELECT DISTINCT t.chembl_id AS id FROM component c
            JOIN target_component t USING(snapshot_id,chembl_component_id)
            WHERE c.snapshot_id=%(s)s AND c.accession=ANY(%(proteins)s) AND c.component_type='PROTEIN'""")
    if 'rna' not in p:
        p['rna']=ids("""SELECT DISTINCT transcript_id AS id FROM v_mapping
             WHERE snapshot_id=%(s)s AND accession=ANY(%(proteins)s) AND ref_gene_id=gene_id""")
    p['known']=ids("""SELECT DISTINCT target_id AS id FROM mechanism
        WHERE snapshot_id=%(s)s AND compound_id=%(id)s""") if kind=='compound' else []
    p['genes']=[ident] if kind=='gene' else ids("""SELECT DISTINCT gene_id AS id FROM transcript
         WHERE snapshot_id=%(s)s AND transcript_id=ANY(%(rna)s)""")
    return p

GENES="""SELECT gene_id,symbol,species,version,assembly,region,file_label FROM gene
    WHERE snapshot_id=%(s)s AND gene_id=ANY(%(genes)s) ORDER BY species,gene_id"""
RNA="""SELECT t.transcript_id,t.version,t.gene_id,g.symbol,t.biotype,t.translation_id,t.is_canonical,
    t.start_pos,t.end_pos,t.strand,g.species,g.assembly,g.region,t.file_label FROM transcript t JOIN gene g USING(snapshot_id,gene_id)
    WHERE t.snapshot_id=%(s)s AND t.transcript_id=ANY(%(rna)s) ORDER BY t.is_canonical DESC,t.transcript_id"""
PROTEINS="""SELECT a.accession,p.symbol,coalesce(pr.name,cs.description) AS name,pr.taxon_id,
    pr.accession IS NOT NULL AS annotated,cs.aa_sha256 IS NOT NULL AS has_sequence,pr.function_text
    FROM unnest(%(proteins)s::text[]) AS a(accession)
    LEFT JOIN protein pr ON pr.snapshot_id=%(s)s AND pr.accession=a.accession
    LEFT JOIN protein_symbol p ON p.snapshot_id=%(s)s AND p.accession=a.accession
    LEFT JOIN LATERAL (SELECT description,aa_sha256 FROM component c
     LEFT JOIN component_sequence USING(snapshot_id,chembl_component_id)
     WHERE c.snapshot_id=%(s)s AND c.accession=a.accession AND c.component_type='PROTEIN'
     ORDER BY aa_sha256 NULLS LAST,chembl_component_id LIMIT 1) cs ON true ORDER BY a.accession"""
TARGETS="""SELECT t.chembl_id AS target_id,t.name,t.target_type,t.organism,
    (t.chembl_id=ANY(%(known)s)) AS mechanism_link,
    (SELECT string_agg(DISTINCT c.accession,', ' ORDER BY c.accession)
      FROM target_component tc JOIN component c USING(snapshot_id,chembl_component_id)
      WHERE tc.snapshot_id=t.snapshot_id AND tc.chembl_id=t.chembl_id AND c.accession=ANY(%(proteins)s)
        AND c.component_type='PROTEIN') AS accessions
    FROM v_target t WHERE snapshot_id=%(s)s AND t.chembl_id=ANY(%(targets)s)
    ORDER BY mechanism_link DESC,(t.target_type='SINGLE PROTEIN') DESC,t.chembl_id"""
MAPPINGS="""SELECT accession,isoform_id,transcript_id,transcript_version,ref_transcript_version,gene_id,
    gene_version,ref_gene_version,translation_id,translation_version,ref_translation_version,mapping_status,
    sequence_check,old_cdna_sha256,new_cdna_sha256,old_peptide_sha256,new_peptide_sha256,file_label FROM v_checked_mapping
    WHERE snapshot_id=%(s)s AND accession=ANY(%(proteins)s) AND transcript_id=ANY(%(rna)s)
    AND ref_gene_id=gene_id ORDER BY mapping_status DESC,accession,transcript_id,isoform_id"""
GO_DATA="""WITH proteins AS MATERIALIZED (SELECT %(s)s::bigint AS snapshot_id,
    unnest(%(proteins)s::text[]) AS accession) """+GO
TSS_DATA="""WITH selected AS MATERIALIZED (SELECT * FROM v_transcript_start
    WHERE snapshot_id=%(s)s AND transcript_id=ANY(%(rna)s)) """+TSS
ACT="""SELECT a.activity_id,a.compound_id,b.target_id,a.assay_id,a.standard_type,a.standard_relation,
    a.standard_value,a.standard_units,coalesce(a.document_id,b.document_id) AS document_id,
    a.potential_duplicate,a.data_validity_comment,a.file_label
    FROM assay b JOIN activity a USING(snapshot_id,assay_id) WHERE b.snapshot_id=%(s)s AND """
MECH="""SELECT mechanism_id,compound_id,target_id,action_type,description,file_label FROM mechanism
    WHERE snapshot_id=%(s)s AND """
COMPOUNDS="""WITH hits AS MATERIALIZED (
    SELECT a.compound_id,b.target_id,count(*) AS n,0 AS mech FROM assay b JOIN activity a USING(snapshot_id,assay_id)
     WHERE b.snapshot_id=%(s)s AND {a} GROUP BY a.compound_id,b.target_id
    UNION ALL
    SELECT compound_id,target_id,0,count(*) FROM mechanism WHERE snapshot_id=%(s)s AND {m} GROUP BY compound_id,target_id),
   pairs AS MATERIALIZED (
    SELECT compound_id,target_id,sum(n)::bigint AS measurements,sum(mech)::bigint AS mechanisms
    FROM hits GROUP BY compound_id,target_id ORDER BY mechanisms DESC,measurements DESC,compound_id,target_id
    LIMIT %(lim)s OFFSET %(off)s)
    SELECT x.compound_id,c.name,x.target_id,x.measurements,x.mechanisms,c.max_phase
    FROM pairs x JOIN compound c ON c.snapshot_id=%(s)s AND c.compound_id=x.compound_id
    ORDER BY mechanisms DESC,measurements DESC,x.compound_id,x.target_id"""
SEQ="""SELECT c.accession,c.chembl_component_id,s.aa_sha256,s.residues {fields}
     FROM component c JOIN component_sequence cs USING(snapshot_id,chembl_component_id)
     JOIN aa_sequence s USING(aa_sha256) {extra}
     WHERE c.snapshot_id=%(s)s AND c.accession=ANY(%(proteins)s) AND c.component_type='PROTEIN'
     ORDER BY c.accession,c.chembl_component_id"""
# Slice distinct IDs before fetching any large vectors. A compound tested on
# multiple targets occurs only once per requested root in structures.jsonl.
STRUCTURE_IDS="""SELECT a.compound_id FROM assay b CROSS JOIN LATERAL (
        SELECT x.compound_id FROM activity x WHERE x.snapshot_id=b.snapshot_id
        AND x.assay_id=b.assay_id OFFSET 0) a
    WHERE b.snapshot_id=%(s)s AND b.target_id=ANY(%(targets)s)
    UNION SELECT compound_id FROM mechanism WHERE snapshot_id=%(s)s AND target_id=ANY(%(targets)s)"""
STRUCTURES="""WITH wanted AS MATERIALIZED (
    SELECT unnest(%(cids)s::text[]) AS compound_id)
    SELECT c.compound_id,c.name,c.canonical_smiles,f.smiles_sha,f.model_key,f.fingerprint,f.embedding
    FROM wanted w CROSS JOIN LATERAL (
       SELECT compound_id,name,canonical_smiles FROM compound
       WHERE snapshot_id=%(s)s AND compound_id=w.compound_id OFFSET 0) c
    LEFT JOIN LATERAL (
       SELECT smiles_sha,model_key,fingerprint,embedding FROM v_molecule_feature
       WHERE snapshot_id=%(s)s AND compound_id=w.compound_id AND model_key=%(model)s OFFSET 0) f ON true
    ORDER BY c.compound_id"""
BASIC={'genes':GENES,'rna':RNA,'proteins':PROTEINS,'targets':TARGETS,'mappings':MAPPINGS,'go':GO_DATA,'tss':TSS_DATA,
       'fasta':SEQ.format(fields='',extra=''),'structures':STRUCTURES,
       'esm':SEQ.format(fields=',f.model_key,f.token_ids,f.residue_f16,m.embedding_dim',
                extra='JOIN esm_feature f ON f.aa_sha256=s.aa_sha256 AND f.model_key=%(esm)s JOIN esm_model m USING(model_key)')}
def query(group,kind):
    a,m=('a.compound_id=%(id)s','compound_id=%(id)s') if kind=='compound' else (
          'b.target_id=ANY(%(targets)s)','target_id=ANY(%(targets)s)')
    if group=='structures':
        return STRUCTURES
    if group=='compounds':
        if kind=='compound':
            return COMPOUNDS.format(a=a,m=m)
        return COMPOUNDS.replace('FROM assay b JOIN activity a USING(snapshot_id,assay_id)',
            '''FROM assay b CROSS JOIN LATERAL (SELECT x.compound_id FROM activity x
                WHERE x.snapshot_id=b.snapshot_id AND x.assay_id=b.assay_id OFFSET 0) a''').format(a=a,m=m)
    if group=='activity' and kind!='compound':
        return """SELECT y.* FROM (SELECT unnest(%(targets)s::text[]) AS tid ORDER BY tid) t
           CROSS JOIN LATERAL (
             SELECT x.activity_id,x.compound_id,b.target_id,b.assay_id,x.standard_type,x.standard_relation,
                 x.standard_value,x.standard_units,coalesce(x.document_id,b.document_id) AS document_id,
                 x.potential_duplicate,x.data_validity_comment,x.file_label
             FROM assay b CROSS JOIN LATERAL (
                 SELECT * FROM activity WHERE snapshot_id=b.snapshot_id AND assay_id=b.assay_id
                 ORDER BY activity_id LIMIT (%(off)s::bigint+%(lim)s)) x
             WHERE b.snapshot_id=%(s)s AND b.target_id=t.tid ORDER BY b.assay_id,x.activity_id
             LIMIT (%(off)s::bigint+%(lim)s)) y
           ORDER BY t.tid,y.assay_id,y.activity_id LIMIT %(lim)s OFFSET %(off)s"""
    if group=='mechanisms':sql=MECH+m+' ORDER BY mechanism_id'
    elif group=='activity':sql=ACT+a+' ORDER BY b.target_id,b.assay_id,a.activity_id'
    else:sql=BASIC[group]
    return sql+' LIMIT %(lim)s OFFSET %(off)s'

def records(p,group,limit,offset=0):
    # Never expand a molecule to the unrelated compounds sharing its targets.
    q=dict(p,lim=limit,off=offset)
    if group=='structures':
        # Fetch a bounded set of narrow IDs first, then read the vectors in
        # small ordered chunks even when the complete export is requested.
        if p['kind']=='compound':
            ids=[p['id']] if offset==0 else []
        else:
            with g.db.cursor() as cur:
                cur.execute(STRUCTURE_IDS+' ORDER BY compound_id LIMIT %(lim)s OFFSET %(off)s',q)
                ids=[row[0] for row in cur]
        with g.db.cursor(row_factory=dict_row) as cur:
            for i in range(0,len(ids),250):
                q['cids']=ids[i:i+250]
                yield from cur.execute(STRUCTURES,q)
        return
    with g.db.cursor(name='dtr_related',row_factory=dict_row) as cur:
        cur.itersize=4 if group=='esm' else 250
        cur.execute(query(group,p['kind']),q)
        yield from cur

PART_SIZE=1000
TIME_BUDGET=38  # less than the local 45s worker / 50s proxy timeouts
BITS=tuple(tuple(i for i in range(8) if byte & (1<<i)) for byte in range(256))
def unpack_bits(fp):
    return [8*j+i for j,byte in enumerate(fp) for i in BITS[byte]]
MAX_ROWS=50000
MAX_BYTES=64*1024*1024
def valid_sid(sid):
    if not 0<sid<2**63:abort(400)
def register(app,rows,single):
    @app.get('/api/<int:sid>/related/<kind>/<oid>')
    def related(sid,kind,oid):
        valid_sid(sid)
        arg=request.args
        page=arg.get('page','1')
        group=arg.get('group','')
        if (not re.fullmatch('[1-9][0-9]{0,6}',page) or group and group not in (*GROUPS,'core','evidence')
            or set(arg)-{'page','group'} or any(len(arg.getlist(k))!=1 for k in arg)):abort(400)
        p=scope(sid,kind,oid,rows,single)
        if not p:abort(404)
        num=int(page)
        result={}
        subset={'core':('genes','rna','proteins','targets','mappings'),
                'evidence':('go','mechanisms','tss')}
        for name in subset.get(group,[group] if group else GROUPS):
            items=list(records(p,name,11,(num-1)*10))
            result[name]=dict(items=items[:10],more=len(items)>10)
        return jsonify(snapshot_id=sid,kind=kind,object=p['root'],groups=result,page=num)

    @app.post('/api/<int:sid>/batch')
    def batch(sid):
        valid_sid(sid)
        body=request.json
        ids=body.get('ids')
        groups=body.get('groups')
        kind=body.get('kind')
        part=body.get('part')
        if 'part' in body and (type(part) is not int or not 1<=part<=100000
                               or not isinstance(ids,list) or len(ids)!=1 or not isinstance(groups,list) or len(groups)!=1):
            abort(400)
        if (set(body)-{'part'}!={'kind','ids','groups'} or kind not in KINDS or not isinstance(ids,list)
            or not 1<=len(ids)<=50 or not isinstance(groups,list) or not 1<=len(groups)<=len(FILES)
            or any(k not in FILES for k in groups) or len(set(groups))!=len(groups)
            or any(not isinstance(x,str) or not re.fullmatch('[a-zA-Z0-9_.-]{1,80}',x) for x in ids)):
            abort(400)
        if not single('SELECT 1 FROM dataset_snapshot WHERE snapshot_id=%s',(sid,)):abort(404)
        # A wrong version remains on the missing list even when a valid alias is present.
        ids=list(dict.fromkeys(stable_id(sid,kind,x,single) or x
                               for x in (normalize(kind,item) for item in ids)))
        return archive(sid,kind,ids,groups,rows,single,part)

def archive(sid,kind,ids,groups,rows,single,part):
    from time import monotonic
    start=monotonic()
    def check_time():
        if monotonic()-start>TIME_BUDGET:
            abort(503,description='本次打包耗时过长，未发送不完整的文件。请按份下载或减少数据组后重试。')
    manifest=dict(snapshot_id=sid,kind=kind,requested=ids,missing=[],objects={},groups=groups,
        format='CSV UTF-8 BOM; JSON Lines; FASTA',morgan='radius 2, chirality, 2048 bits, zero-based on_bits',
        embedding='centered PCA 64',esm='ESM-2 tokens and FP32 mean; single-protein NPZ includes all residues')
    if part:
        manifest.update(part=part,part_size=PART_SIZE,more=False)
    out=io.BytesIO()
    files={}
    total=size=0
    def append(name,line):
        nonlocal size
        data=line.encode()
        size+=len(data)
        if size>MAX_BYTES:abort(413)
        files.setdefault(name,io.BytesIO()).write(data)
    def line(values):
        f=io.StringIO(newline='')
        csv.writer(f).writerow(safe(v) for v in values)
        return f.getvalue()
    for oid in ids:
        check_time()
        p=scope(sid,kind,oid,rows,single,groups[0] if len(groups)==1 else None)
        if not p:
            manifest['missing'].append(oid)
            continue
        context=dict(snapshot_id=sid,root_kind=kind,root_id=oid)
        counts=manifest['objects'][oid]={}
        for group in groups:
            check_time()
            n=0
            limit,offset=(PART_SIZE+1,(part-1)*PART_SIZE) if part else (MAX_ROWS-total+1,0)
            for r in records(p,group,limit,offset):
                if part and n==PART_SIZE:
                    manifest['more']=True
                    break
                n+=1
                total+=1
                if total>MAX_ROWS:abort(413)
                if n%100==0:check_time()
                if group=='fasta':
                    append('proteins.fasta',f">{r['accession']} snapshot={sid} {kind}={oid} component={r['chembl_component_id']} sha256={r['aa_sha256']}\n"+textwrap.fill(r['residues'],60)+'\n')
                elif group=='esm':
                    import numpy as np
                    mat=np.frombuffer(r.pop('residue_f16'),dtype='<f2').reshape(len(r.pop('residues')),r['embedding_dim'])
                    r.update(token_ids=list(r['token_ids']),protein_embedding=mat.mean(axis=0,dtype='<f4').tolist())
                    append('esm.jsonl',json.dumps({**context,**r},ensure_ascii=False)+'\n')
                elif group=='structures':
                    fp=r.pop('fingerprint')
                    v=r.pop('embedding')
                    r.update(on_bits=unpack_bits(fp) if fp else None,
                             embedding=list(struct.unpack('<64f',v)) if v else None)
                    append('structures.jsonl',json.dumps({**context,**r},ensure_ascii=False)+'\n')
                else:
                    name=group+'.csv'
                    obj={**context,**r}
                    if name not in files:append(name,'\ufeff'+line(obj.keys()))
                    append(name,line(obj.values()))
            counts[group]=n
    if not manifest['objects']:return jsonify(error='没有匹配的稳定编号，请检查快照及对象类型。'),404
    if part and not total:
        return jsonify(error='这一份没有数据，请检查分组和份号。'),404
    manifest['rows']=total
    manifest['empty']=[oid for oid,counts in manifest['objects'].items() if not any(counts.values())]
    metadata=json.dumps(manifest,indent=2,ensure_ascii=False)
    if size+len(metadata.encode())>MAX_BYTES:abort(413)
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        z.writestr('manifest.json',metadata)
        for name,stream in files.items():z.writestr(name,stream.getvalue())
    check_time()
    out.seek(0)
    suffix=f'-{groups[0]}-part{part}' if part else ''
    result=send_file(out,mimetype='application/zip',download_name=f'DTR-{sid}-{kind}-batch{suffix}.zip',as_attachment=True)
    if part:result.headers['X-Has-More']='1' if manifest['more'] else '0'
    result.headers['X-Row-Count']=str(total)
    result.headers['X-Empty-Ids']=','.join(manifest['empty'])
    result.headers['X-Missing-Ids']=','.join(manifest['missing'])
    return result
