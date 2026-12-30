"""Fit a fixed structure embedding, or encode a JSONL stream. No network, no pickle."""
import argparse, hashlib, json, sqlite3, sys
from pathlib import Path
import numpy as np
import rdkit
from rdkit import Chem, DataStructs, RDLogger
from rdkit.Chem import rdFingerprintGenerator

ROOT = Path(__file__).resolve().parent
DIR = ROOT / 'samples' / 'chemistry'
FP = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048, includeChirality=True)
RDLogger.DisableLog('rdApp.warning')

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def fingerprint(smiles):
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if not mol or not mol.GetNumAtoms():
        return None
    return FP.GetFingerprint(mol)

def fit(source):
    # Fixed equidistant source identifiers, independent of any response or outcome.
    con = sqlite3.connect(source.resolve().as_uri()+'?mode=ro&immutable=1', uri=True)
    if not con.execute("SELECT 1 FROM version WHERE name='ChEMBL_37'").fetchone():
        raise ValueError('expected ChEMBL 37')
    hi = con.execute('SELECT max(molregno) FROM compound_structures').fetchone()[0]
    records, vectors = {}, []
    for offset in np.random.default_rng(3514).permutation(np.linspace(1, hi, num=8192, dtype=int)):
        rec = con.execute("""SELECT molregno,canonical_smiles FROM compound_structures
                 WHERE molregno>=? AND canonical_smiles IS NOT NULL ORDER BY molregno LIMIT 1""",
                 (int(offset),)).fetchone()
        if not rec or rec[0] in records:
            continue
        v = fingerprint(rec[1])
        if v is None:
            continue
        records[rec[0]] = sha(rec[1].encode())
        vectors.append(np.array(v,dtype=np.float32))
        if len(vectors)==4096:
            break
    if len(vectors)!=4096:
        raise ValueError(f'incomplete training sample: {len(vectors)}')
    x = np.stack(vectors).astype('float64')
    mean = x.mean(axis=0)
    x -= mean
    vals, vecs = np.linalg.eigh(x.T @ x)
    projection = vecs[:,::-1][:,:64].copy()
    # Resolve sign ambiguity for non-degenerate principal axes.
    projection *= np.sign(projection[np.argmax(np.abs(projection),axis=0),np.arange(64)])
    DIR.mkdir(parents=True,exist_ok=True)
    weights=np.vstack([mean,projection.T]).astype('<f4').tobytes()
    file = DIR / 'pca.f32'
    if file.exists() and file.read_bytes()!=weights:
        raise ValueError('model differs, train in a fresh directory and version separately')
    file.write_bytes(weights)
    (DIR/'training.tsv').write_text('molregno\tsmiles_sha256\n'+''.join(f'{k}\t{v}\n' for k,v in records.items()))
    meta=dict(rdkit=rdkit.__version__, numpy=np.__version__, corpus='ChEMBL_37',
              fingerprint='Morgan radius=2 bits=2048 chirality=true',embedding='centered PCA 64, float32',
              training_count=len(records), training_sha256=sha((DIR/'training.tsv').read_bytes()),
              explained_variance=float(vals[-64:].sum()/vals.sum()), weights_sha256=sha(weights))
    (DIR/'model.json').write_text(json.dumps(meta,indent=2)+'\n')
    print(meta)

def encode():
    meta=json.loads((DIR/'model.json').read_text())
    weights=(DIR/'pca.f32').read_bytes()
    if rdkit.__version__!=meta['rdkit'] or sha(weights)!=meta['weights_sha256']:
        raise ValueError('RDKit version or PCA digest mismatch')
    mats=np.frombuffer(weights,dtype='<f4').reshape(65,2048)
    for line in sys.stdin:
        cid,smiles=json.loads(line)
        v=fingerprint(smiles)
        r={'id':cid, 'input_sha':sha(smiles.encode()) if smiles else None}
        if v is None:
            r['error']='invalid_smiles' if smiles else 'missing_smiles'
        else:
            emb=mats[1:] @ (np.asarray(v,dtype=np.float32)-mats[0])
            r.update(fp=DataStructs.BitVectToBinaryText(v).hex(), vector=emb.astype('<f4').tobytes().hex(),
                     model=meta['weights_sha256'])
        print(json.dumps(r,separators=(',',':')))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--fit', type=Path)
    opts=ap.parse_args()
    if opts.fit:
        fit(opts.fit)
    else:
        encode()
