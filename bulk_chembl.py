"""Pinned SQLite release -> PostgreSQL, per-block cursor and totals in the same transaction."""
import sqlite3, tarfile, os, shutil, fcntl, time, math
from bulk_common import *
from archives import CHEM,urls
EXPECTED='33c203740555f96067710cdfc1c3c55d890660e5908ec5cbf5817492c290d281'
BATCH=25000

def extract():
    path=RAW/CHEM
    if digest(path)!=EXPECTED:raise ValueError('ChEMBL digest')
    dest=DISK/'chembl_37.db'
    if not dest.exists():
        tmp=dest.with_suffix('.extracting')
        if shutil.disk_usage(DISK).free<35*1024**3:raise RuntimeError('D 盘剩余空间不足')
        with tarfile.open(path,mode='r|gz') as tar:
            for entry in tar:
                if entry.name=='chembl_37/chembl_37_sqlite/chembl_37.db' and entry.isfile():
                    with tmp.open('wb') as out:
                        shutil.copyfileobj(tar.extractfile(entry),out,4*1024**2)
                    if tmp.stat().st_size!=entry.size:raise ValueError(entry.name)
                    tmp.replace(dest)
                    break
    src=sqlite3.connect(dest.as_uri()+'?mode=ro&immutable=1',uri=True)
    src.execute('PRAGMA cache_size=-262144')
    src.execute('PRAGMA temp_store=MEMORY')
    return src

def num(v):
    if v is None or v=='':return None
    if not math.isfinite(float(v)):return None
    return v

def job(c,s,src,table,origin,cols,select,convert,conflict='',joins=''):
    cursor,n,done=state(c,s,table)
    if done:return
    total=src.execute(f'SELECT COUNT(*) FROM {origin}').fetchone()[0]
    while True:
        if shutil.disk_usage(VOLUME).free<5*1024**3:raise RuntimeError('D 盘数据卷剩余不足 5 GiB')
        batch=src.execute(f'SELECT x.rowid,{select} FROM {origin} x {joins} WHERE x.rowid>? ORDER BY x.rowid LIMIT ?',
                          (cursor,BATCH)).fetchall()
        if not batch:break
        rows=[];rejects=[]
        for r in batch:
            try:rows.append((s,*convert(*r[1:]),CHEM))
            except (KeyError,ValueError,TypeError) as e:rejects.append((s,EXPECTED,CHEM,origin+':'+str(r[0]),repr(e)))
        if rejects:
            copy(c,'import_reject','snapshot_id,batch_key,file_label,record_key,reason',rejects,'ON CONFLICT DO NOTHING')
        if rows:copy(c,table,'snapshot_id,'+cols+',file_label',rows,conflict)
        n+=len(batch)
        cursor=batch[-1][0]
        mark(c,s,table,n,cursor,False)
        c.commit()
    if n!=total:raise RuntimeError((table,n,total))
    accepted=c.execute(f'SELECT count(*) FROM {table} WHERE snapshot_id=%s AND file_label=%s',(s,CHEM)).fetchone()[0]
    rejected=c.execute("SELECT count(*) FROM import_reject WHERE snapshot_id=%s AND batch_key=%s AND record_key LIKE %s",
                       (s,EXPECTED,origin+':%')).fetchone()[0]
    if accepted+rejected!=n:raise ValueError((table,n,accepted,rejected))
    mark(c,s,table,n,cursor)
    c.execute(f'ANALYZE {table}')
    c.commit()

def import_all(c,s,src):
    targets=dict(src.execute('SELECT tid,chembl_id FROM target_dictionary'))
    valid={x[0] for x in c.execute('SELECT chembl_id FROM target WHERE snapshot_id=%s',(s,))}
    if set(targets.values())!=valid:raise ValueError('目录与归档靶点不符')
    job(c,s,src,'document','docs','document_id,pubmed_id,doi,title,pub_year,journal',
        'x.chembl_id,x.pubmed_id,x.doi,x.title,x.year,x.journal',lambda *r:r)
    docs=dict(src.execute('SELECT doc_id,chembl_id FROM docs'))
    docs[None]=None
    job(c,s,src,'compound','molecule_dictionary','compound_id,name,max_phase,canonical_smiles',
        'x.chembl_id,x.pref_name,x.max_phase,y.canonical_smiles',lambda *r:r,
        """ON CONFLICT(snapshot_id,compound_id) DO UPDATE SET name=excluded.name,max_phase=excluded.max_phase,
         canonical_smiles=excluded.canonical_smiles,file_label=excluded.file_label""",
        'LEFT JOIN compound_structures y ON x.molregno=y.molregno')
    variants=dict(src.execute('SELECT variant_id,mutation FROM variant_sequences'))
    job(c,s,src,'assay','assays','assay_id,target_id,document_id,assay_type,confidence_score,relationship_type,description,variant_description',
        'x.chembl_id,x.tid,x.doc_id,x.assay_type,x.confidence_score,x.relationship_type,x.description,x.variant_id',
        lambda aid,t,d,k,score,rel,desc,v:(aid,targets[t],docs[d],k,score,rel,desc,variants.get(v)))
    molecules=dict(src.execute('SELECT molregno,chembl_id FROM molecule_dictionary'))
    assays={aid:key for aid,key,tid in src.execute('SELECT assay_id,chembl_id,tid FROM assays') if tid in targets}
    def activity(id,m,a,d,k,r,v,u,sk,sr,sv,su,dup,quality):
        return id,molecules[m],assays[a],docs[d],k,r,num(v),u,sk,sr,num(sv),su,None if dup is None else bool(dup),quality
    cols='activity_id,compound_id,assay_id,document_id,published_type,published_relation,published_value,published_units,standard_type,standard_relation,standard_value,standard_units,potential_duplicate,data_validity_comment'
    job(c,s,src,'activity','activities',cols,
       'x.activity_id,x.molregno,x.assay_id,x.doc_id,x.type,x.relation,x.value,x.units,x.standard_type,x.standard_relation,x.standard_value,x.standard_units,x.potential_duplicate,x.data_validity_comment',activity)

if __name__=='__main__':
    check_data_location()
    lock=open(VOLUME/'chembl-load.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    print('Waiting for verified archive on D:')
    while not (RAW/(CHEM+'.sha256')).exists():time.sleep(45)
    with db() as c:
        s=snapshot(c)
        if not state(c,s,'activity')[2]:
            src=extract()
            source(c,s,RAW/CHEM,urls[CHEM][0],sha=EXPECTED)
            c.execute('INSERT INTO batch_manifest(batch_key) VALUES (%s) ON CONFLICT DO NOTHING',(EXPECTED,))
            c.execute('INSERT INTO import_batch(snapshot_id,batch_key) VALUES(%s,%s) ON CONFLICT DO NOTHING',(s,EXPECTED))
            c.commit()
            import_all(c,s,src)
            src.close()
            print('Completed',c.execute('SELECT count(*) FROM import_reject WHERE snapshot_id=%s',(s,)).fetchone())
