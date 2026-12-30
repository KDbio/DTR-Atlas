from bulk_common import *
import catalog
from build_db import migrate

def records(c,s,k):
    folder=OUT/k
    manifest=json.loads((folder/'manifest.json').read_bytes())
    n=0
    for f in manifest['files']:
        p=folder/f['file']
        if digest(p)!=f['sha256']:raise ValueError(p)
        label=source(c,s,p,f['url'],k+'/'+p.name,f['sha256'])
        for row in json.loads(p.read_bytes())[k+'s']:
            n+=1
            yield row,label
    if n!=manifest['source_total']:raise ValueError(k)

def run():
    with db() as c:
        migrate(c)
        params=catalog.downloaded_files(OUT/'target/manifest.json')
        s=catalog.run_import(*params,connection=c)
        if state(c,s,'directory')[2]:return
        alts={(s,r['tax_id'],r['organism']) for r,_ in records(c,s,'target') if r['tax_id'] and r['organism']}
        copy(c,'taxon_alias','snapshot_id,taxon_id,source_name',alts)
        comp={r['molecule_chembl_id']:(s,r['molecule_chembl_id'],r.get('pref_name'),r.get('max_phase'),label)
              for r,label in records(c,s,'molecule')}
        mechanisms=[]
        for r,label in records(c,s,'mechanism'):
            key=r['molecule_chembl_id']
            comp.setdefault(key,(s,key,None,r['max_phase'],label))
            mechanisms.append((s,r['mec_id'],key,r['target_chembl_id'],r['action_type'],r['mechanism_of_action'],label))
        copy(c,'compound','snapshot_id,compound_id,name,max_phase,file_label',comp.values())
        copy(c,'mechanism','snapshot_id,mechanism_id,compound_id,target_id,action_type,description,file_label',mechanisms)
        mark(c,s,'mechanism',len(mechanisms))
        mark(c,s,'clinical_catalog',len(comp))
        mark(c,s,'directory',params[-1])

if __name__=='__main__':run()
