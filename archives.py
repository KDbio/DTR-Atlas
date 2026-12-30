"""Download pinned bulk archives to D: in verified, restartable ranges."""
from local_db import DISK
import concurrent.futures as cf
import subprocess as sp, time,hashlib,os,re,fcntl,shutil,json,traceback
RAW=DISK/'raw'
CHEM='chembl_37_sqlite.tar.gz'
SP='uniprot_sprot.dat.gz'
GTF={'Homo_sapiens.GRCh38.116.gtf.gz':141121632,'Mus_musculus.GRCm39.116.gtf.gz':107856522,'Rattus_norvegicus.GRCr8.116.gtf.gz':23181146}
urls={CHEM:('https://ftp.ebi.ac.uk/pub/databases/chembl/ChEMBLdb/releases/chembl_37/'+CHEM,5764252857),
      SP:('https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/'+SP,700446097)}
for name,size in GTF.items():
    urls[name]=('https://ftp.ensembl.org/pub/release-116/gtf/'+name.split('.')[0].lower()+'/'+name,size)

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(2**21),b''):h.update(buf)
    return h.hexdigest()

def download(name,workers):
    url,total=urls[name]
    dest=RAW/name
    if dest.exists() and (RAW/(name+'.sha256')).exists():return
    folder=RAW/(name+'.ranges')
    folder.mkdir(exist_ok=True)
    partial=RAW/(name+'.part')
    offset=partial.stat().st_size if partial.exists() else 0
    def part(i):
        end=min(total,i+6*1024**2)-1
        p=folder/str(i)
        if p.exists() and p.stat().st_size==end-i+1:return p
        tmp=p.with_suffix('.tmp')
        for attempt in range(8):
            cmd=['curl','-fsSL','--connect-timeout','18','--max-time','130','--range',f'{i}-{end}','-D','-',url,'-o',str(tmp)]
            r=sp.run(cmd,capture_output=True)
            header=r.stdout.decode('latin1').lower()
            if r.returncode==0 and f'content-range: bytes {i}-{end}/{total}' in header and tmp.stat().st_size==end-i+1:
                if name==SP and '29bff591-65f7725c9e800' not in header:raise RuntimeError('Swiss-Prot 已换版')
                tmp.replace(p)
                return p
            time.sleep(min(30,2**attempt))
        raise RuntimeError((name,i,r.stderr))
    merged=RAW/(name+'.assembling')
    with cf.ThreadPoolExecutor(workers) as pool, merged.open('wb') as out:
        if offset:
            with partial.open('rb') as f:shutil.copyfileobj(f,out,2**20)
        for path in pool.map(part,range(offset,total,6*1024**2)):
            with path.open('rb') as f:shutil.copyfileobj(f,out,2**20)
            print(name,out.tell(),total,flush=True)
    if merged.stat().st_size!=total:raise ValueError(name)
    sha=digest(merged)
    if name==CHEM and sha!='33c203740555f96067710cdfc1c3c55d890660e5908ec5cbf5817492c290d281':
        raise ValueError('ChEMBL SHA256 mismatch')
    if name!=CHEM:sp.run(['gzip','-t',str(merged)],check=True)
    merged.replace(dest)
    (RAW/(name+'.sha256')).write_text(sha)
    print('DONE',name,sha)
    for path in folder.iterdir():
        if path.name.isdigit():path.unlink()

if __name__=='__main__':
    lock=open('/mnt/dtr-db/download.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def group(names,threads):
        for name in names:
            try:download(name,threads)
            except Exception:traceback.print_exc()
    with cf.ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(group,[SP],3),pool.submit(group,list(GTF),3),pool.submit(group,[CHEM],5)]
        for j in jobs:j.result()
