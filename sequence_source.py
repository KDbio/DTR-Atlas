"""Validate ChEMBL protein components before staging model inputs on D:."""
from local_db import DISK,connection_options
from pathlib import Path
import sqlite3,json,psycopg,hashlib,re
FOLDER=DISK/'esm2'
RELEASE='ChEMBL_37'
ARCHIVE='chembl_37_sqlite.tar.gz'
def digest(seq):return hashlib.sha256(seq.encode()).hexdigest()
def load():
    with sqlite3.connect((DISK/'chembl_37.db').as_uri()+'?mode=ro&immutable=1',uri=True) as raw:
        mapping={i:(a,s,m) for i,a,s,m in raw.execute("SELECT component_id,accession,sequence,sequence_md5sum FROM component_sequences WHERE component_type='PROTEIN'")}
    with psycopg.connect(**connection_options(),options='-c default_transaction_read_only=on') as db:
        rows=db.execute("""SELECT c.snapshot_id,chembl_component_id,accession FROM drugtarget.component c
          JOIN drugtarget.dataset_snapshot USING(snapshot_id)
          WHERE component_type='PROTEIN' AND source_release=%s AND snapshot_id IN (1,10)
          ORDER BY snapshot_id,chembl_component_id""",(RELEASE,)).fetchall()
    result=[]
    for sid,i,a in rows:
        original,seq,md5=mapping[i]
        if original!=a or not re.fullmatch('[A-Z]+',seq) or hashlib.md5(seq.encode()).hexdigest()!=md5.lower():
            raise ValueError((sid,i,a,'source mismatch'))
        result.append((sid,i,a,digest(seq),seq))
    if not result:raise ValueError('No protein components')
    return result
if __name__=='__main__':
    rows=load()
    seqs={k:s for sid,i,a,k,s in rows}
    FOLDER.mkdir(exist_ok=True)
    (FOLDER/'inputs.json').write_text(json.dumps(seqs))
    print('verified',len(rows),len(seqs))
