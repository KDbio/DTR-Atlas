"""ChEMBL 37 public resource pages. Validate release, row counts and stable pagination."""
import concurrent.futures as cf
import json, time, subprocess, hashlib, os
from datetime import datetime,timezone
from local_db import DISK
from urllib.parse import urlencode
OUT=DISK/'raw'/'chembl37'
BASE='https://www.ebi.ac.uk/chembl/api/data/'
CONFIG={
 'target':('target_chembl_id','target_chembl_id,pref_name,target_type,organism,tax_id,target_components',{}),
 'mechanism':('mec_id','mec_id,action_type,mechanism_of_action,molecule_chembl_id,target_chembl_id,max_phase',{}),
 'molecule':('molecule_chembl_id','molecule_chembl_id,pref_name,max_phase',{'max_phase__gte':'0.5'}),
}
def fetch(url,path,refresh=False):
    if path.exists() and not refresh:
        return json.loads(path.read_bytes())
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix('.tmp')
    for i in range(5):
        try:
            subprocess.run(['curl','--compressed','-fsSL','--connect-timeout','15','--max-time','125',url,'-o',str(tmp)],check=True)
            result=json.loads(tmp.read_bytes())
            tmp.replace(path)
            return result
        except (ValueError,subprocess.CalledProcessError) as e:
            print('retry',path.name,e,flush=True)
            time.sleep(2**i)
    raise RuntimeError(url)

def pages(kind):
    folder=OUT/kind
    key,cols,extra=CONFIG[kind]
    def page(i):
        params=dict(limit=1000,offset=i,order_by=key,only=cols,**extra)
        url=BASE+kind+'.json?'+urlencode(params,safe=',')
        path=folder/f'{i:06}.json'
        data=fetch(url,path)
        meta=data['page_meta']
        rec=data[kind+'s']
        if meta['offset']!=i or len(rec)!=min(1000,meta['total_count']-i):
            raise ValueError(meta)
        ids=[r[key] for r in rec]
        print(kind,i,len(rec),meta['total_count'],flush=True)
        return meta['total_count'],ids,dict(file=path.name,url=url,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                retrieved_at=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat())
    total,ids,first=page(0)
    files=[first]
    with cf.ThreadPoolExecutor(3) as pool:
        for count,items,file in pool.map(page,range(1000,total,1000)):
            if count!=total:raise ValueError('目录总数变化')
            ids.extend(items)
            files.append(file)
    if len(set(ids))!=total:raise ValueError(f'{kind} nonunique')
    status=fetch(BASE+'status.json',folder/'status.json',True)
    if status['chembl_db_version']!='ChEMBL_37':raise ValueError('release changed')
    manifest=dict(release='ChEMBL_37',scope='catalog',source_total=total,downloaded_targets=total,files=files)
    p=folder/'manifest.json'
    p.with_suffix('.tmp').write_text(json.dumps(manifest,indent=2))
    p.with_suffix('.tmp').replace(p)

if __name__=='__main__':
    if fetch(BASE+'status.json',OUT/'status.json',True)['chembl_db_version']!='ChEMBL_37':
        raise SystemExit('API 发布版本已变更，使用固定版归档')
    with cf.ThreadPoolExecutor(2) as pool:
        for f in [pool.submit(pages,k) for k in CONFIG]:
            f.result()
