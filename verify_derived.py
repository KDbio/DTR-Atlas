"""Check the normalized base attributes and the live derived data, optionally against a v11 backup."""
from bulk_common import db
from pathlib import Path
import numpy as np
import sys,json,hashlib

def main():
    backup=Path(sys.argv[1]) if len(sys.argv)>1 else None
    with db() as c:
        assert c.execute("""SELECT count(*) FROM information_schema.columns WHERE table_schema='drugtarget'
          AND (table_name,column_name) IN (('tss_experiment','assay'),('tss_track','assembly'),('esm_feature','mean_f32'))""").fetchone()==(0,)
        result=c.execute((Path(__file__).parent/'db'/'nf_audit.sql').read_text()).fetchall()
        print('Projection and reconstruction',result,flush=True)
        assert all(diff==0 for _,_,diff in result)
        if backup:
            manifest=json.loads((backup/'manifest.json').read_text())
            payload=(backup/'mean.tsv').read_bytes()
            assert hashlib.sha256(payload).hexdigest()==manifest['sha256']
            old={(h,k):v for h,k,v in (line.split('\t') for line in payload.decode().splitlines())}
            for t in ('tss_experiment','tss_track'):
                assert c.execute('SELECT * FROM v_'+t+' ORDER BY 1,2').fetchall()==[tuple(r) for r in manifest[t]]
        n=0
        with c.cursor(name='audit_esm') as cur:
            cur.itersize=24
            cur.execute("""SELECT f.aa_sha256,f.model_key,m.embedding_dim,f.residue_f16,length(f.token_ids)
                FROM esm_feature f JOIN esm_model m USING(model_key)""")
            for key,model,dim,raw,length in cur:
                calc=np.frombuffer(raw,dtype='<f2').reshape(length,dim).mean(axis=0,dtype='<f4')
                if not np.isfinite(calc).all() or (backup and calc.tobytes().hex()!=old.pop((key,model))):
                    raise ValueError(key)
                n+=1
        if backup:
            assert not old and n==manifest['features']
        print('ESM-2 means reconstructed',n,'checked against v11',bool(backup))
if __name__=='__main__':main()
