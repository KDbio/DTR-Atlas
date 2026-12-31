"""Pin complete QuickGO TSV batches for the local protein roster on D:."""
from pathlib import Path
import subprocess as sp,hashlib,json,os,time,concurrent.futures as cf,sys
from datetime import datetime,timezone
BASE='https://www.ebi.ac.uk/QuickGO/services/annotation/'
OBO='https://current.geneontology.org/ontology/go-basic.obo'
HEADER='GENE PRODUCT DB,GENE PRODUCT ID,SYMBOL,QUALIFIER,GO TERM,GO ASPECT,ECO ID,GO EVIDENCE CODE,REFERENCE,WITH/FROM,TAXON ID,ASSIGNED BY,ANNOTATION EXTENSION,DATE'.split(',')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fetch(url,p,accept):
    tmp=p.with_suffix(p.suffix+'.part')
    sp.run(['curl','-fLsS','--max-time','130','--connect-timeout','15','--retry','3','--retry-all-errors',
            '-H','Accept: '+accept,url,'-o',str(tmp)],check=True)
    tmp.replace(p)
def batch(directory,keys):
    token=','.join(keys)
    base='goa-'+hashlib.sha256(token.encode()).hexdigest()[:16]
    path=directory/(base+'.tsv')
    count=directory/(base+'.count.json')
    url=BASE+'downloadSearch?geneProductId='+token
    check=BASE+'search?geneProductId='+token+'&limit=1'
    for attempt in range(3):
        try:
            if not count.exists() or attempt:fetch(check,count,'application/json')
            n=json.loads(count.read_bytes())['numberOfHits']
            if n>9500 and len(keys)>1:
                mid=len(keys)//2
                halves=batch(directory,keys[:mid])+batch(directory,keys[mid:])
                if sum(x['rows'] for x in halves)!=n:raise ValueError('split total drift')
                return halves
            if not path.exists() or attempt:fetch(url,path,'text/tsv')
            rows=path.read_text().splitlines()
            if not rows or rows[0].split('\t')!=HEADER or len(rows)!=n+1:raise ValueError((n,len(rows)))
            for row in rows[1:]:
                a=row.split('\t')
                if len(a)!=14 or a[0]!='UniProtKB' or a[1].split('-')[0] not in keys:raise ValueError(a[:3])
            print(base,len(keys),n,flush=True)
            return [dict(file=path.name,sha256=sha(path),url=url,rows=n,keys=keys,count_url=check,count_sha256=sha(count))]
        except Exception as exc:
            print('retry',base,exc,flush=True)
            if attempt==2:raise
            time.sleep(2**attempt)
def roster(c,s):
    original=sorted(x[0] for x in c.execute(
        "SELECT accession FROM protein WHERE snapshot_id=%s AND file_label NOT LIKE 'goa-%%'",(s,)))
    components={x[0] for x in c.execute("""SELECT DISTINCT accession FROM component WHERE snapshot_id=%s
        AND component_type='PROTEIN' AND accession IS NOT NULL""",(s,))}
    return original,sorted(components.difference(original))

def main():
    from bulk_common import db,snapshot
    from local_db import DISK
    d=DISK/'GOA-RNA'/'raw'
    d.mkdir(parents=True,exist_ok=True)
    with db() as c:
        sid=snapshot(c)
        ids,extra=roster(c,sid)
    if not ids:raise ValueError('no proteins')
    outfile=d/'manifest.json'
    if outfile.exists():
        raise SystemExit('Pinned manifest exists. Use a fresh source directory for another release.')
    about=d/'about-before.json'
    if not about.exists():fetch(BASE+'about',about,'application/json')
    obo=d/'go-basic.obo'
    if not obo.exists():fetch(OBO,obo,'text/plain')
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        batches=list(pool.map(lambda k:batch(d,k),[group[i:i+110] for group in (ids,extra) for i in range(0,len(group),110)]))
    final=d/'about-after.json'
    fetch(BASE+'about',final,'application/json')
    if json.loads(about.read_bytes())!=json.loads(final.read_bytes()):raise ValueError('QuickGO release changed')
    batches=[b for group in batches for b in group]
    total=sum(b['rows'] for b in batches)
    data=dict(sid=sid,created=datetime.now(timezone.utc).isoformat(),about=json.loads(about.read_bytes()),batches=batches,
              ontology=dict(url=OBO,sha256=sha(obo),release=obo.open().readline().strip()),total=total)
    with obo.open() as f:
        data['ontology']['release']=next(x.strip() for x in f if x.startswith('data-version:'))
    outfile.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print('PASS',len(ids)+len(extra),'accessions',len(batches),'files',total,'annotations',data['about'])
if __name__=='__main__':main()
