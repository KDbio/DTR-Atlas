"""Load pinned GOA evidence and RNA checks atomically into a DTR catalog."""
from pathlib import Path
import argparse,datetime,hashlib,json,re
from bulk_common import db,snapshot,source,copy,mark
from local_db import ROOT
from fetch_goa import sha,HEADER,BASE,OBO,roster
from rna_releases import prepare,load,RAW
ASPECT={'P':'biological_process','C':'cellular_component','F':'molecular_function'}
def require(ok,detail):
    if not ok:raise ValueError(detail)

def ontology(p):
    for block in p.read_text().split('\n[Term]\n')[1:]:
        d=dict(line.split(': ',1) for line in block.split('\n\n',1)[0].splitlines()
               if line.startswith(('id: ','namespace: ','name: ','is_obsolete: ')))
        yield d['id'],(d['name'],d['namespace'],d.get('is_obsolete')=='true')

def read_goa(c,s):
    m=json.loads((RAW/'manifest.json').read_bytes())
    taxa=dict(c.execute('SELECT accession,taxon_id FROM protein WHERE snapshot_id=%s',(s,)))
    ids,extra=roster(c,s)
    require([a for b in m['batches'] for a in b['keys']]==ids+extra,'roster changed')
    additional={}
    extra=set(extra)
    obo=RAW/'go-basic.obo'
    require(m['ontology']['url']==OBO and sha(obo)==m['ontology']['sha256'],'ontology changed')
    terms=dict(ontology(obo))
    labels=[(obo,OBO,sha(obo))]
    seen=set(); used=set(); counts=0; records=[]; refs=[]
    for b in m['batches']:
        acs=b['keys']
        q=','.join(acs)
        label='goa-'+hashlib.sha256(q.encode()).hexdigest()[:16]
        path=RAW/(label+'.tsv')
        count=RAW/(label+'.count.json')
        require(b['file']==path.name and b['url']==BASE+'downloadSearch?geneProductId='+q and
                sha(path)==b['sha256'] and sha(count)==b['count_sha256'],label)
        lines=path.read_text().splitlines()
        require(lines[0].split('\t')==HEADER and len(lines)-1==b['rows']==json.loads(count.read_bytes())['numberOfHits'],label)
        labels.append((path,b['url'],b['sha256']))
        for i,line in enumerate(lines[1:],2):
            counts+=1
            product_db,product,symbol,qual,go,aspect,eco,ev,ref,w,taxon,provider,ext,date=line.split('\t')
            ac,sep,suffix=product.partition('-')
            if ac in extra:
                entry=(s,ac,int(taxon),path.name,symbol)
                require(additional.setdefault(ac,entry)==entry,('ambiguous product',ac))
                taxa.setdefault(ac,int(taxon))
            require(product_db=='UniProtKB' and ac in acs and int(taxon)==taxa[ac] and
                    (not sep or re.fullmatch(r'(?:PRO_)?[0-9]+',suffix)) and qual and ref and provider and re.fullmatch(r'ECO:\d{7}',eco),
                    (label,i,product))
            require(terms[go][1]==ASPECT[aspect] and not terms[go][2],go)
            used.add(go)
            aid='QG:'+hashlib.sha256(line.encode()).hexdigest()
            if aid in seen:continue
            seen.add(aid)
            dt=datetime.date.fromisoformat(date[:4]+'-'+date[4:6]+'-'+date[6:])
            records.append((s,aid,ac,go,qual,ev or None,eco,provider,dt,path.name,
                            sep+suffix if sep else None,w or None,ext or None,i))
            refs.extend((s,aid,r) for r in sorted(set(ref.split('|'))) if r)
    require(counts==m['total'] and counts>0 and len(refs)>=len(records),'unexpected row count')
    go_rows=[(s,g,*terms[g],obo.name) for g in sorted(used)]
    print('GOA',m['about'],counts,'rows',len(records),'distinct',len(used),'terms',flush=True)
    return records,refs,go_rows,labels,list(additional.values())

def write(c,s,goa,rna):
    c.execute('SELECT pg_advisory_xact_lock(3514116)')
    require(s==snapshot(c),'snapshot changed')
    c.execute("SET LOCAL lock_timeout='12s'")
    if not c.execute("SELECT to_regclass('drugtarget.v_checked_mapping')").fetchone()[0]:
        c.execute((ROOT/'db/013_goa_rna.sql').read_text())
    rows,refs,terms,labels,additional=goa
    for p,url,h in labels:source(c,s,p,url,sha=h)
    mark_rows=c.execute("select n from bulk_checkpoint where snapshot_id=%s and job='quickgo' and complete",(s,)).fetchone()
    if mark_rows:
        require(mark_rows[0]<=len(rows),'another release already loaded')
    # Only materialize components with an exact GOA product and a consistent taxon.
    n=copy(c,'protein','snapshot_id,accession,taxon_id,file_label',
           [x[:4] for x in additional],'ON CONFLICT DO NOTHING')
    copy(c,'protein_symbol','snapshot_id,accession,symbol',
         [(x[0],x[1],x[4]) for x in additional if x[4] and x[4]!=x[1]],'ON CONFLICT DO NOTHING')
    require(not c.execute("""SELECT 1 FROM stage_protein p JOIN protein q USING(snapshot_id,accession)
        WHERE (p.taxon_id,p.file_label) IS DISTINCT FROM (q.taxon_id,q.file_label) LIMIT 1""").fetchone(),'product conflict')
    require(not c.execute("""SELECT 1 FROM stage_protein_symbol p JOIN protein_symbol q USING(snapshot_id,accession)
        WHERE p.symbol IS DISTINCT FROM q.symbol LIMIT 1""").fetchone(),'symbol conflict')
    print('added',n,'protein records',flush=True)
    # Keep the original term labels for existing terms. Only append previously absent terms.
    copy(c,'go_term','snapshot_id,go_id,name,aspect,is_obsolete,file_label',terms,'ON CONFLICT DO NOTHING')
    a=c.execute("""select count(*) from stage_go_term t join go_term g using(snapshot_id,go_id)
        where t.aspect is distinct from g.aspect or g.is_obsolete is true""").fetchone()[0]
    require(not a,('term conflicts',a))
    cols='snapshot_id,annotation_id,accession,go_id,qualifier,evidence,eco,assigned_by,annotated_on,file_label,form_suffix,with_from,extension,source_line'
    n=copy(c,'annotation',cols,rows,'ON CONFLICT DO NOTHING')
    k=copy(c,'annotation_reference','snapshot_id,annotation_id,reference_id',refs,'ON CONFLICT DO NOTHING')
    print('inserted',n,'annotations',k,'references',flush=True)
    require(c.execute("select count(*) from annotation where snapshot_id=%s and annotation_id like 'QG:%%'",(s,)).fetchone()[0]==len(rows),'different GOA snapshot')
    require(not c.execute("""SELECT 1 FROM stage_annotation x LEFT JOIN annotation a USING(snapshot_id,annotation_id)
        WHERE ROW(x.*) IS DISTINCT FROM ROW(a.*) LIMIT 1""").fetchone(),'annotation replay conflict')
    require(not c.execute("""SELECT 1 FROM stage_annotation_reference x LEFT JOIN annotation_reference a
        USING(snapshot_id,annotation_id,reference_id) WHERE a.annotation_id IS NULL LIMIT 1""").fetchone(),'reference mismatch')
    require(c.execute("""SELECT count(*) FROM annotation_reference WHERE snapshot_id=%s
        AND annotation_id LIKE 'QG:%%'""",(s,)).fetchone()[0]==len(refs),'reference count')
    print('RNA',load(c,s,rna),flush=True)
    if not mark_rows or mark_rows[0]!=len(rows):
        mark(c,s,'quickgo',len(rows))
        mark(c,s,'rna_release_check',rna[2])
    if c.execute("select 1 from pg_roles where rolname='dtr_web'").fetchone():
        c.execute('GRANT SELECT ON v_annotation,v_checked_mapping,v_rna_comparison TO dtr_web')
    for table in ['annotation','annotation_reference','go_term','rna_release_digest']:
        c.execute('ANALYZE '+table)
    print('visible',c.execute("""select evidence_source,count(*),count(distinct accession),count(qualifier),
        count(eco),count(annotated_on) from v_annotation where snapshot_id=%s group by 1""",(s,)).fetchall(),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true',help='Commit after validation. Otherwise roll back.')
    args=p.parse_args()
    with db() as c:
        sid=snapshot(c)
        goa=read_goa(c,sid)
        rna=prepare(c,sid)
        c.commit()
        write(c,sid,goa,rna)
        if not args.apply:c.rollback()
        else:c.commit()
        print('COMMITTED' if args.apply else 'DRY RUN rolled back',sid)
if __name__=='__main__':main()
