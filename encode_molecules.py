"""Encode compound.canonical_smiles using the frozen ChEMBL model, in bounded memory."""
import argparse, hashlib, json, os, multiprocessing as mp
from pathlib import Path
import numpy as np
from chemistry import DIR, fingerprint, rdkit, DataStructs, RDLogger, sha

RDLogger.DisableLog('rdApp.*')
META=json.loads((DIR/'model.json').read_text())
WEIGHTS=(DIR/'pca.f32').read_bytes()
if (rdkit.__version__!=META['rdkit'] or np.__version__!=META['numpy']
        or sha(WEIGHTS)!=META['weights_sha256'] or sha((DIR/'training.tsv').read_bytes())!=META['training_sha256']):
    raise ValueError("Check model weights, training manifest, RDKit and NumPy versions")
MATRIX=np.frombuffer(WEIGHTS,dtype='<f4').reshape(65,2048)
def encode(s):
    try:
        fp=fingerprint(s)
    except (ValueError, RuntimeError, OverflowError):
        return None
    if fp is None:
        return None
    bits=DataStructs.BitVectToBinaryText(fp)
    x=np.unpackbits(np.frombuffer(bits,dtype='u1'),bitorder='little').astype('float32')
    vec=(MATRIX[1:] @ (x-MATRIX[0])).astype('<f4')
    if not np.isfinite(vec).all():
        raise ValueError("Non-finite vector")
    return hashlib.sha256(s.encode()).digest()+bits+vec.tobytes()

def run(sid,dest,jobs):
    from bulk_common import db
    if dest.exists() or dest.with_suffix('.json').exists():
        raise FileExistsError(dest)
    partial=dest.with_suffix('.partial')
    h=hashlib.sha256()
    total=missing=invalid=0
    with mp.get_context('spawn').Pool(jobs) as pool, db() as conn, conn.cursor(name='smiles_read') as cur, partial.open('xb') as out, dest.with_suffix('.invalid.tsv').open('x') as rejects:
        cur.execute("SELECT compound_id,canonical_smiles FROM compound WHERE snapshot_id=%s",(sid,))
        while batch:=cur.fetchmany(32768):
            raw=bytearray()
            for (cid,s),row in zip(batch,pool.map(encode,[x[1] for x in batch],chunksize=128)):
                total+=1
                if not s:
                    missing+=1
                elif row is None:
                    invalid+=1
                    print(cid,sha(s.encode()),sep='\t',file=rejects)
                else:
                    raw.extend(row)
            h.update(raw)
            out.write(raw)
            print('snapshot',sid,'rows',total,'missing',missing,'invalid',invalid,flush=True)
    if total==0:
        raise ValueError('No compounds')
    partial.rename(dest)
    dest.with_suffix('.json').write_text(json.dumps(dict(snapshot_id=sid,total=total,missing=missing,invalid=invalid,
        encoded=total-missing-invalid,model=META['weights_sha256'],sha256=h.hexdigest()),indent=2)+'\n')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('snapshot',type=int)
    ap.add_argument('output',type=Path)
    ap.add_argument('--jobs',type=int,default=8)
    a=ap.parse_args()
    run(a.snapshot,a.output,a.jobs)
