"""Install the frozen chemistry model and import the offline pilot or a verified catalog."""
from pathlib import Path
import hashlib, json, math, struct, time, argparse
DIR=Path(__file__).resolve().parent/'samples'/'chemistry'
META=json.loads((DIR/'model.json').read_text())
KEY=bytes.fromhex(META['weights_sha256'])
def digest(data):
    return hashlib.sha256(data).digest()

def register(c):
    weights=(DIR/'pca.f32').read_bytes()
    if digest(weights)!=KEY or digest((DIR/'training.tsv').read_bytes()).hex()!=META['training_sha256']:
        raise ValueError('Model or training manifest is damaged')
    c.execute('INSERT INTO molecule_model VALUES (%s,%s) ON CONFLICT DO NOTHING',(KEY,weights))
    if c.execute('SELECT weights FROM molecule_model WHERE model_key=%s',(KEY,)).fetchone()!=(weights,):
        raise ValueError('Model key conflict')

def start(c):
    c.execute("SELECT pg_advisory_xact_lock(3514011)")
    register(c)
    c.execute("""CREATE TEMP TABLE incoming_mol(
        s bytea NOT NULL,k bytea NOT NULL,b bytea NOT NULL,v bytea NOT NULL) ON COMMIT DROP""")

def merge(c):
    c.execute('ANALYZE incoming_mol')
    result={}
    for table,query,params in [
        ('fingerprint_dictionary','SELECT DISTINCT ON (k) k,b FROM incoming_mol ORDER BY k',()),
        ('molecule_fingerprint','SELECT DISTINCT ON (s) s,k FROM incoming_mol ORDER BY s',()),
        ('molecule_embedding','SELECT DISTINCT ON (k) k,%s,v FROM incoming_mol ORDER BY k',(KEY,))]:
        result[table]=c.execute('INSERT INTO '+table+' '+query+' ON CONFLICT DO NOTHING',params).rowcount
        print(table,result[table],flush=True)
    bad=c.execute("""SELECT 1 FROM incoming_mol i
         LEFT JOIN molecule_fingerprint s ON s.smiles_sha=i.s
         LEFT JOIN fingerprint_dictionary d ON d.fp_key=i.k
         LEFT JOIN molecule_embedding e ON e.fp_key=i.k AND e.model_key=%s
         WHERE s.fp_key IS DISTINCT FROM i.k OR d.fingerprint IS DISTINCT FROM i.b
            OR e.embedding IS DISTINCT FROM i.v LIMIT 1""",(KEY,)).fetchone()
    if bad:
        raise ValueError('Conflicting feature, aborted')
    c.execute('DROP TABLE pg_temp.incoming_mol')
    return result

def sample_features(c,sid):
    with c.transaction():
        records=dict(c.execute('SELECT compound_id,canonical_smiles FROM compound WHERE snapshot_id=%s',(sid,)))
        rows=json.loads((DIR/'pilot.json').read_text())
        if set(records)!={r['id'] for r in rows} or len(records)!=len(rows):
            raise ValueError('Unexpected teaching snapshot')
        start(c)
        for r in rows:
            s=digest(records[r['id']].encode())
            b,v=bytes.fromhex(r['fp']),bytes.fromhex(r['vector'])
            if s.hex()!=r['input_sha'] or r['model']!=KEY.hex() or not all(map(math.isfinite,struct.unpack('<64f',v))):
                raise ValueError('Invalid teaching features')
            c.execute('INSERT INTO incoming_mol VALUES(%s,%s,%s,%s)',(s,digest(b),b,v))
        return merge(c)

def load_binary(c,path):
    m=json.loads(path.with_suffix('.json').read_text())
    if (m['model']!=KEY.hex() or path.stat().st_size!=544*m['encoded'] or m['encoded']<=0
            or m['total']!=m['encoded']+m['missing']+m['invalid']):
        raise ValueError('Invalid manifest')
    sid=m['snapshot_id']
    with c.transaction():
        c.execute("SET LOCAL work_mem='384MB'")
        c.execute("SET LOCAL maintenance_work_mem='512MB'")
        start(c)
        h=hashlib.sha256()
        with path.open('rb') as f, c.cursor() as cur, cur.copy('COPY incoming_mol FROM STDIN (FORMAT BINARY)') as cp:
            cp.set_types(['bytea']*4)
            while chunk:=f.read(544*8192):
                h.update(chunk)
                for i in range(0,len(chunk),544):
                    b=chunk[i+32:i+288]
                    v=chunk[i+288:i+544]
                    if not all(map(math.isfinite,struct.unpack('<64f',v))):
                        raise ValueError('Nonfinite embedding')
                    cp.write_row((chunk[i:i+32],digest(b),b,v))
        if h.hexdigest()!=m['sha256']:
            raise ValueError('Digest mismatch')
        print('COPY and checksum OK',flush=True)
        if c.execute('SELECT count(*),count(nullif(canonical_smiles,\'\')) FROM compound WHERE snapshot_id=%s',(sid,)).fetchone()!=(m['total'],m['total']-m['missing']):
            raise ValueError('Snapshot changed')
        c.execute("CREATE TEMP TABLE incoming_sources(s bytea NOT NULL) ON COMMIT DROP")
        c.execute("INSERT INTO incoming_sources SELECT s FROM incoming_mol")
        with path.with_suffix('.invalid.tsv').open() as f:
            for line in f:
                cid,key=line.strip().split('\t')
                if not c.execute("SELECT 1 FROM compound WHERE snapshot_id=%s AND compound_id=%s AND sha256(convert_to(canonical_smiles,'UTF8'))=%s",(sid,cid,bytes.fromhex(key))).fetchone():
                    raise ValueError('Invalid reject')
                c.execute('INSERT INTO incoming_sources VALUES (%s)',(bytes.fromhex(key),))
        mismatch=c.execute("""SELECT 1 FROM (
          SELECT s,sum(n) FROM (
            SELECT s,1 AS n FROM incoming_sources UNION ALL
            SELECT sha256(convert_to(canonical_smiles,'UTF8')),-1 FROM compound
              WHERE snapshot_id=%s AND nullif(canonical_smiles,'') IS NOT NULL
          ) u GROUP BY s HAVING sum(n)<>0) bad LIMIT 1""",(sid,)).fetchone()
        if mismatch:
            raise ValueError('Input structure multiset mismatch')
        print('Source structures OK',flush=True)
        c.execute('DROP TABLE pg_temp.incoming_sources')
        return merge(c)

if __name__=='__main__':
    from bulk_common import db
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path)
    args=parser.parse_args()
    then=time.monotonic()
    with db() as c:
        result=load_binary(c,args.file)
    print('Committed',result,round(time.monotonic()-then,1),'s')
