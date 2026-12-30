"""Shared D: sources, provenance and bounded PostgreSQL COPY."""
from local_db import DISK,VOLUME,connection_options,check_data_location
from archives import RAW,digest
from fetch_bulk import OUT
from datetime import datetime,timezone
from psycopg import connect,sql
import json

def db():
    check_data_location()
    c=connect(**connection_options(),options='-c search_path=drugtarget,pg_catalog')
    if c.execute('SHOW data_directory').fetchone()[0]!=str(VOLUME/'main'):
        raise RuntimeError('不是 D 盘项目实例')
    return c

def snapshot(c):
    return c.execute("""SELECT snapshot_id FROM dataset_snapshot WHERE scope='catalog'
           AND source_release='ChEMBL_37' AND EXISTS(SELECT FROM bulk_checkpoint b
           WHERE b.snapshot_id=dataset_snapshot.snapshot_id AND b.job='directory' AND b.complete)
           ORDER BY snapshot_id DESC LIMIT 1""").fetchone()[0]

def mark(c,s,job,n,cursor=0,done=True):
    c.execute("""INSERT INTO bulk_checkpoint VALUES(%s,%s,%s,%s,%s,now())
       ON CONFLICT(snapshot_id,job) DO UPDATE SET cursor_id=excluded.cursor_id,n=excluded.n,
       complete=excluded.complete,updated_at=now()""",(s,job,cursor,n,done))
    print(datetime.now().isoformat(timespec='seconds'),s,job,n,cursor,done,flush=True)

def state(c,s,job):
    return c.execute('SELECT cursor_id,n,complete FROM bulk_checkpoint WHERE snapshot_id=%s AND job=%s',
                     (s,job)).fetchone() or (0,0,False)

def source(c,s,p,url,label=None,sha=None):
    label=label or p.name
    sha=sha or digest(p)
    c.execute("""INSERT INTO source_file(snapshot_id,file_label,url,sha256,retrieved_at)
         VALUES (%s,%s,%s,%s,%s) ON CONFLICT(snapshot_id,file_label) DO NOTHING""",
         (s,label,url,sha,datetime.fromtimestamp(p.stat().st_mtime,timezone.utc)))
    if c.execute('SELECT sha256 FROM source_file WHERE snapshot_id=%s AND file_label=%s',(s,label)).fetchone()[0]!=sha:
        raise ValueError('同名文件已更新 '+label)
    return label

def copy(c,table,cols,rows,conflict=''):
    # table/cols/conflict are internal constants only.
    tmp='stage_'+table
    c.execute(f'CREATE TEMP TABLE IF NOT EXISTS {tmp} AS SELECT {cols} FROM {table} WITH NO DATA')
    c.execute(f'TRUNCATE {tmp}')
    with c.cursor().copy(f'COPY {tmp} FROM STDIN') as stream:
        for row in rows:stream.write_row(row)
    return c.execute(f'INSERT INTO {table} ({cols}) SELECT * FROM {tmp} {conflict}').rowcount
