"""Import immutable ChEMBL sequences and ESM-2 tensors, resuming at file boundaries."""
from pathlib import Path
import hashlib,json,sys,psycopg
from sequence_source import FOLDER,load,digest,ARCHIVE
from local_db import ROOT,connection_options
MODEL='esm2_t6_8M_UR50D'
WEIGHTS='46f002a9870c9bdecd0ea887acb1f9a38a6b561e8f8bf8a6990b679b9d31b928'
KEY=MODEL+'-layer6-chunk1022-v1'
PILOT=ROOT/'samples'/'protein'
def insert_map(c,rows):
    sequences={k:s for _,_,_,k,s in rows}
    with c.cursor() as cur:
        cur.executemany("INSERT INTO aa_sequence VALUES(%s,%s) ON CONFLICT DO NOTHING",sequences.items())
        cur.executemany("""INSERT INTO component_sequence VALUES(%s,%s,%s,%s)
           ON CONFLICT DO NOTHING""",[(sid,i,k,ARCHIVE) for sid,i,a,k,s in rows])
    for sid in {r[0] for r in rows}:
        actual=dict(c.execute("SELECT chembl_component_id,aa_sha256 FROM component_sequence WHERE snapshot_id=%s",(sid,)))
        if actual!={i:k for x,i,a,k,s in rows if x==sid}:raise ValueError('conflicting sequence mapping')
    return sequences

def setup_model(c,vocab):
    row=(KEY,WEIGHTS,'https://dl.fbaipublicfiles.com/fair-esm/models/'+MODEL+'.pt',6,320,1022,
         json.dumps(vocab),'fair-esm 2.0.0 | fp32 inference | contiguous nonoverlapping windows | BOS/EOS and padding excluded | mean over all fp16 residue rows, fp32 accumulation')
    c.execute("INSERT INTO esm_model VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT DO NOTHING",row)
    if c.execute("SELECT weights_sha256,vocabulary FROM esm_model WHERE model_key=%s",(KEY,)).fetchone()!=(WEIGHTS,vocab):
        raise ValueError('model metadata mismatch')

def add_source(c,sid,source):
    c.execute("""INSERT INTO source_file(snapshot_id,file_label,url,sha256,retrieved_at)
        VALUES(%s,%s,%s,%s,%s) ON CONFLICT(snapshot_id,file_label) DO NOTHING""",(sid,ARCHIVE,*source))
    if c.execute("SELECT sha256 FROM source_file WHERE snapshot_id=%s AND file_label=%s",(sid,ARCHIVE)).fetchone()[0]!=source[1]:
        raise ValueError('source conflict')

def sample_sequences(c,sid):
    manifest=json.loads((PILOT/'manifest.json').read_text())
    add_source(c,sid,manifest['source'])
    rows=[]
    for i,a in c.execute("SELECT chembl_component_id,accession FROM component WHERE snapshot_id=%s AND component_type='PROTEIN'",(sid,)).fetchall():
        rec=manifest['components'][str(i)]
        if rec['accession']!=a:raise ValueError('sample accession mismatch')
        rows.append((sid,i,a,digest(rec['residues']),rec['residues']))
    insert_map(c,rows)
    setup_model(c,manifest['vocabulary'])
    for h,filehash in manifest['features'].items():
        raw=(PILOT/(h+'.bin')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=filehash:raise ValueError('sample ESM checksum')
        seq=next(r[-1] for r in rows if r[3]==h)
        n=len(seq)
        if ''.join(manifest['vocabulary'][i] for i in raw[:n])!=seq:raise ValueError('sample token mismatch')
        c.execute("INSERT INTO esm_feature(aa_sha256,model_key,token_ids,residue_f16) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(h,KEY,raw[:n],raw[n:-1280]))

def main():
    import numpy as np
    rows=load()
    vocab=json.loads((FOLDER/'vocab.json').read_text())
    with psycopg.connect(**connection_options(),options='-c search_path=drugtarget,public') as c:
        c.execute((ROOT/'db/010_protein_sequence.sql').read_text())
        source=list(c.execute("SELECT url,sha256,retrieved_at FROM source_file WHERE snapshot_id=10 AND file_label=%s",(ARCHIVE,)).fetchone())
        source[2]=source[2].isoformat()
        if source[1]!='33c203740555f96067710cdfc1c3c55d890660e5908ec5cbf5817492c290d281':raise ValueError('unexpected release')
        add_source(c,1,source)
        seqs=insert_map(c,rows)
        setup_model(c,vocab)
        c.execute("GRANT SELECT ON aa_sequence,component_sequence,esm_model,esm_feature TO dtr_web")
        c.commit()
        existing={k for k, in c.execute('SELECT aa_sha256 FROM esm_feature WHERE model_key=%s',(KEY,))}
        print('mappings',len(rows),'unique',len(seqs),'already computed',len(existing),flush=True)
        pilot={k for sid,i,a,k,s in rows if sid==1}
        PILOT.mkdir(parents=True,exist_ok=True)
        manifest=dict(source=source,vocabulary=vocab,components={i:dict(accession=a,residues=s) for sid,i,a,k,s in rows if sid==1},features={})
        seen=set()
        for j,p in enumerate(sorted((FOLDER/'encoded').glob('*.npz'))):
            with np.load(p,allow_pickle=False) as z:
                keys=z['keys'].tolist()
                if hashlib.sha256(''.join(keys).encode()).hexdigest()!=p.stem:raise ValueError(p)
                if all(k in existing and k not in pilot for k in keys):
                    seen.update(keys);continue
                t=z['tokens'];m=z['residues']
                if t.dtype!='u1' or m.dtype!='<f2' or m.shape!=(len(t),320) or not np.isfinite(m).all():raise ValueError(p)
                pos=0
                with c.cursor() as cur,cur.copy("COPY esm_feature(aa_sha256,model_key,token_ids,residue_f16) FROM STDIN (FORMAT BINARY)") as cp:
                    cp.set_types(['text','text','bytea','bytea'])
                    for k in keys:
                        seq=seqs[k];n=len(seq)
                        ids=t[pos:pos+n].tobytes();vec=m[pos:pos+n];pos+=n
                        if ''.join(vocab[i] for i in ids)!=seq:raise ValueError(k)
                        mean=vec.mean(axis=0,dtype='<f4').tobytes()
                        if k not in existing:cp.write_row((k,KEY,ids,vec.tobytes()))
                        if k in pilot:
                            raw=ids+vec.tobytes()+mean
                            (PILOT/(k+'.bin')).write_bytes(raw)
                            manifest['features'][k]=hashlib.sha256(raw).hexdigest()
                        seen.add(k)
                if pos!=len(t):raise ValueError('unexpected size')
                c.commit()
                if j%10==0:print('feature rows verified',len(seen),flush=True)
        if seen!=set(seqs) or pilot!=set(manifest['features']):raise ValueError(('incomplete',len(seen),len(seqs)))
        (PILOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
        c.execute("ANALYZE component_sequence");c.execute("ANALYZE esm_feature")
        print('completed',len(seen),len(pilot))
if __name__=='__main__':main()
