"""GO → protein, transcripts and assayed compounds. Feature lookup is read-only."""
import re
import struct
from flask import abort, jsonify, request
from import_molecules import META, KEY

TARGETS = """SELECT DISTINCT tc.chembl_id AS target_id
 FROM component c JOIN target_component tc USING(snapshot_id,chembl_component_id)
 WHERE c.snapshot_id=%(s)s AND c.accession=%(acc)s AND c.component_type='PROTEIN'"""
QUERIES = {
 'rna': """SELECT gene_id,transcript_id,transcript_version,isoform_id,translation_id,mapping_status,ref_transcript_version,sequence_check
        FROM v_checked_mapping WHERE snapshot_id=%(s)s AND accession=%(acc)s AND ref_gene_id=gene_id
        ORDER BY (mapping_status='verified') DESC,transcript_id,isoform_id""",
 'compounds': """WITH targets AS (""" + TARGETS + """),
    hits AS MATERIALIZED (
      SELECT a.compound_id,b.target_id,count(*) AS n,min(a.activity_id) AS example_id
      FROM targets t JOIN assay b ON b.snapshot_id=%(s)s AND b.target_id=t.target_id
      JOIN activity a USING(snapshot_id,assay_id)
      GROUP BY a.compound_id,b.target_id
      ORDER BY n DESC,a.compound_id,b.target_id LIMIT 21 OFFSET %(offset)s)
    SELECT h.*,c.name,
           EXISTS (SELECT 1 FROM v_molecule_feature f WHERE f.snapshot_id=c.snapshot_id
             AND f.compound_id=c.compound_id AND f.model_key=%(model)s) AS encoded
      FROM hits h JOIN compound c ON c.snapshot_id=%(s)s AND c.compound_id=h.compound_id
      ORDER BY h.n DESC,h.compound_id,h.target_id"""
}
def register(app,rows,single):
    @app.get('/api/<int:sid>/go-context')
    def go_context(sid):
        arg=request.args
        go=arg.get('go','').strip().upper()
        acc=arg.get('protein','').strip().upper()
        branch=arg.get('branch','rna')
        page=arg.get('page','1')
        if (not 0<sid<2**63 or not re.fullmatch(r'GO:[0-9]{7}',go)
            or (acc and not re.fullmatch('[A-Z0-9_.-]{1,40}',acc))
            or branch not in QUERIES or not re.fullmatch('[1-9][0-9]{0,4}',page)
            or set(arg)-{'go','protein','branch','page'} or any(len(arg.getlist(k))!=1 for k in arg)):
            abort(400)
        p=dict(model=KEY.hex(),s=sid,go=go,branch=branch,offset=(int(page)-1)*20)
        term=single("""SELECT go_id,name,aspect FROM go_term WHERE snapshot_id=%(s)s
              AND go_id=%(go)s AND is_obsolete IS NOT TRUE""",p)
        if not term:abort(404)
        proteins=rows("""SELECT DISTINCT g.accession,ps.symbol FROM v_annotation g
           LEFT JOIN protein_symbol ps USING(snapshot_id,accession)
           WHERE g.snapshot_id=%(s)s AND g.go_id=%(go)s AND coalesce(g.qualifier,'') !~* '(^|[|,[:space:]])NOT($|[|,[:space:]])' ORDER BY g.accession""",p)
        if acc and not any(r['accession']==acc for r in proteins):abort(404)
        p['acc']=acc or (proteins[0]['accession'] if proteins else None)
        data=rows(QUERIES[branch]+(' LIMIT 21 OFFSET %(offset)s' if branch=='rna' else ''),p) if proteins else []
        return jsonify(term=term,proteins=proteins,protein=p['acc'],branch=branch,
                       items=data[:20],more=len(data)>20)

    @app.get('/api/<int:sid>/molecule-features/<cid>')
    def features(sid,cid):
        cid=cid.upper()
        if not 0<sid<2**63 or not re.fullmatch(r'CHEMBL[0-9]{1,16}',cid) or request.args:abort(400)
        mol=single("""SELECT compound_id,name,canonical_smiles FROM compound
                      WHERE snapshot_id=%s AND compound_id=%s""",(sid,cid))
        if not mol:abort(404)
        values=rows("""SELECT smiles_sha,model_key,fingerprint,embedding FROM v_molecule_feature
            WHERE snapshot_id=%s AND compound_id=%s AND model_key=%s""",(sid,cid,KEY.hex()))
        for row in values:
            row.update(rdkit_version=META['rdkit'],algorithm=META['fingerprint']+' / '+META['embedding'],
                       corpus=META['corpus'],n_train=META['training_count'],explained_variance=META['explained_variance'])
            fp=row.pop('fingerprint')
            row['on_bits']=[i for i in range(2048) if fp[i//8] & (1<<(i%8))]
            row['embedding']=list(struct.unpack('<64f',row['embedding']))
        return jsonify(snapshot_id=sid,**mol,features=values)
