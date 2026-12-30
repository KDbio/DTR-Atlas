from local_db import DISK
from urllib.request import Request,urlopen
from datetime import datetime,timezone
from pathlib import Path
import json,hashlib,gzip,time
ROOT=DISK/'raw'/'encode_tss'
BASE='https://www.encodeproject.org'
def get(url):
    with urlopen(Request(BASE+url,headers={'User-Agent':'DTR-Atlas/1.0 student bioinformatics project'}),timeout=24) as r:
        return r.read()
def catalog():
    return json.loads(Path(__file__).with_name('encode_tss_manifest.json').read_text())

from urllib.parse import urlencode
import re
from concurrent.futures import ThreadPoolExecutor
def valid(meta):
    return all(meta.get(k)==v for k,v in dict(assembly='GRCh38',status='released',file_format_type='idr_peak',
        output_type='transcription start sites',assay_title='RAMPAGE',file_format='bed').items())
def download(x):
    fid=x['accession']
    assert re.fullmatch('ENCFF[0-9]{3}[A-Z]{3}',fid)
    path=ROOT/(fid+'.bed.gz')
    meta=ROOT/(fid+'.json')
    for attempt in range(3):
        try:
            if path.exists() and meta.exists():
                m=json.loads(meta.read_text())
                data=path.read_bytes()
            else:
                time.sleep(1.2)
                m=json.loads(get('/files/'+fid+'/?format=json'))
                if not valid(m) or m['accession']!=fid or m['href']!=x['href']:raise ValueError('metadata drift')
                time.sleep(1.2)
                data=get(m['href'])
                m['fetched_utc']=datetime.now(timezone.utc).isoformat()
                m['sha256_local']=hashlib.sha256(data).hexdigest()
            if (not valid(m) or m['accession']!=fid or m['href']!=x['href']
                or m['md5sum']!=x['md5sum'] or hashlib.sha256(data).hexdigest()!=x['sha256_local']):
                raise ValueError('与固定清单不符')
            if len(data)!=m['file_size'] or hashlib.md5(data,usedforsecurity=False).hexdigest()!=m['md5sum']:raise ValueError('digest')
            n=len(gzip.decompress(data).splitlines())
            if not meta.exists() or not path.exists():
                path.write_bytes(data)
                meta.write_text(json.dumps(m))
            print(fid,n,flush=True)
            return True
        except Exception as e:
            print(fid,str(e)[:90],flush=True)
            time.sleep(4*2**attempt)
    return False
def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(download,catalog()))
    print('Verified',sum(results),'of',len(results))
    if not all(results):raise SystemExit(1)
if __name__=='__main__':main()
