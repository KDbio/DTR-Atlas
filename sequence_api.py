"""Read-only sequence and ESM-2 downloads. Never return large tensors in search results."""
import io,re,textwrap
from query_rules import protein_ids
from flask import Response,abort,jsonify,request,send_file
from import_sequence import KEY

def register(app,rows,single):
    @app.get('/api/<int:sid>/sequences')
    def sequences(sid):
        q=request.args.get('q','').strip()
        page=request.args.get('page','1')
        mode=request.args.get('mode','all')
        if len(q)>100 or not re.fullmatch('[1-9][0-9]{0,4}',page) or mode not in ('all','long','shared'):abort(400)
        if not single('SELECT 1 FROM dataset_snapshot WHERE snapshot_id=%s',(sid,)):abort(404)
        exact=protein_ids(sid,q.upper(),rows)
        found=rows('''WITH catalog AS (
          SELECT c.accession,c.description,c.chembl_component_id,p.symbol,
            length(s.residues) AS length,count(*) OVER (PARTITION BY cs.aa_sha256) AS shared
          FROM component_sequence cs JOIN component c USING(snapshot_id,chembl_component_id)
          JOIN aa_sequence s USING(aa_sha256)
          LEFT JOIN protein_symbol p USING(snapshot_id,accession)
          WHERE c.snapshot_id=%(sid)s AND c.component_type='PROTEIN')
          SELECT * FROM catalog WHERE (%(mode)s='all' OR (%(mode)s='long' AND length>1022) OR (%(mode)s='shared' AND shared>1))
          AND CASE WHEN %(acc)s::text[] IS NOT NULL THEN accession=ANY(%(acc)s::text[])
                   ELSE (%(q)s='' OR upper(accession)=%(q)s OR upper(symbol)=%(q)s OR strpos(upper(description),%(q)s)>0) END
          ORDER BY (upper(accession)=%(q)s) DESC NULLS LAST, (upper(symbol)=%(q)s) DESC NULLS LAST,accession,chembl_component_id
          LIMIT 21 OFFSET %(offset)s''',dict(q=q.upper(),acc=exact,mode=mode,sid=sid,offset=(int(page)-1)*20))
        return jsonify(items=found[:20],more=len(found)>20)

    @app.get('/api/<int:sid>/sequences/<accession>')
    def sequence(sid,accession):
        acc=accession.strip().upper()
        if not re.fullmatch('[A-Z0-9_.-]{1,60}',acc):abort(400)
        fmt=request.args.get('format','json')
        if fmt not in ('json','fasta','npz'):abort(400)
        result=rows("""SELECT c.accession,c.chembl_component_id,c.description,d.source_release,
               cs.file_label,s.aa_sha256,s.residues,f.model_key,f.token_ids,
               m.model_layer,m.embedding_dim,m.window_aa,m.weights_sha256,m.encoding_method
            FROM component c JOIN component_sequence cs USING(snapshot_id,chembl_component_id)
            JOIN aa_sequence s USING(aa_sha256)
            JOIN dataset_snapshot d USING(snapshot_id)
            LEFT JOIN esm_feature f ON f.aa_sha256=s.aa_sha256 AND f.model_key=%s
            LEFT JOIN esm_model m ON m.model_key=f.model_key
            WHERE c.component_type='PROTEIN' AND c.snapshot_id=%s AND c.accession=%s
            ORDER BY c.chembl_component_id LIMIT 2""",(KEY,sid,acc))
        if not result:abort(404)
        if len(result)>1:abort(409)
        r=result[0]
        seq=r['residues']
        filename=f'DTR-{sid}-{acc}'
        if fmt=='fasta':
            header=f">{acc} ChEMBL_component={r['chembl_component_id']} release={r['source_release']} snapshot={sid} sha256={r['aa_sha256']}"
            return Response(header+'\n'+textwrap.fill(seq,60)+'\n',mimetype='text/x-fasta',
                headers={'Content-Disposition':f'attachment; filename="{filename}.fasta"'})
        mean=None
        if r['model_key']:
            import numpy as np
            raw=single('SELECT residue_f16 FROM esm_feature WHERE aa_sha256=%s AND model_key=%s',(r['aa_sha256'],KEY))
            matrix=np.frombuffer(raw['residue_f16'],dtype='<f2').reshape(len(seq),r['embedding_dim'])
            mean=matrix.mean(axis=0,dtype='<f4')
        if fmt=='npz':
            if mean is None:abort(404)
            buf=io.BytesIO()
            np.savez(buf,accession=acc,snapshot_id=sid,sequence=seq,sha256=r['aa_sha256'],model_key=KEY,
                weights_sha256=r['weights_sha256'],layer=r['model_layer'],window_aa=r['window_aa'],
                token_ids=np.frombuffer(r['token_ids'],dtype='u1'),
                residue_embeddings=matrix,
                protein_embedding=mean)
            buf.seek(0)
            return send_file(buf,mimetype='application/octet-stream',download_name=filename+'-ESM2.npz',as_attachment=True)
        r['snapshot_id']=sid
        r['length']=len(seq)
        r['protein_embedding']=mean.tolist() if mean is not None else None
        r['token_ids']=list(r['token_ids']) if r['token_ids'] else None
        return jsonify(r)
