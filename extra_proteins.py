"""Fill remaining exact accession matches. Never silently substitute a secondary ID."""
from bulk_rna import *
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor

def fetch(ids):
    url='https://rest.uniprot.org/uniprotkb/accessions?format=txt&size=100&accessions='+','.join(ids)
    p=RAW/('additional-'+__import__('hashlib').sha256(url.encode()).hexdigest()[:16]+'.txt')
    if not p.exists():
        tmp=p.with_suffix('.partial')
        hdr=sp.check_output(['curl','-fsSL','--compressed','--max-time','90','--retry','4','-D','-',url,'-o',str(tmp)]).lower()
        if b'x-uniprot-release: 2026_04' not in hdr or b'rel="next"' in hdr:raise ValueError(hdr[:700])
        tmp.replace(p)
    return p,url

def run():
    with db() as c:
        s=snapshot(c)
        if not state(c,s,SP)[2]:raise ValueError('先完成 Swiss-Prot')
        if state(c,s,'more_proteins')[2]:return
        ids=[r[0] for r in c.execute("""SELECT DISTINCT c.accession FROM component c LEFT JOIN protein p USING(snapshot_id,accession)
          WHERE c.snapshot_id=%s AND c.component_type='PROTEIN' AND c.accession IS NOT NULL
          AND p.accession IS NULL ORDER BY 1""",(s,))]
        seen=set();proteins=[];symbols=[];refs=[];annotations=[];go={}
        with ThreadPoolExecutor(3) as pool:
            for p,url in pool.map(fetch,[ids[i:i+80] for i in range(0,len(ids),80)]):
                label=source(c,s,p,url)
                for text in p.read_text().split('\n//'):
                    hit=re.search(r'^AC   ([^;]+)',text,re.M)
                    if not hit or hit[1] not in ids or hit[1] in seen:continue
                    ac=hit[1]
                    tax,name,sym,func,links,terms=swiss(text,ac)
                    sub=re.search(r'SubName: Full=([^;{]+)',text)
                    proteins.append((s,ac,name or (sub[1].strip() if sub else None),tax,func or None,label))
                    if sym:symbols.append((s,ac,sym))
                    for t,iso,gid,pid in links:
                        tid,v=split_id(t)
                        refs.append((s,ac,tid,iso,v,gid,pid,label))
                    for i,(gid,aspect,title,ev,provider) in enumerate(terms):
                        go[gid]=(s,gid,title,aspect,label)
                        annotations.append((s,'UP:'+ac+':'+str(i),ac,gid,ev,provider,label))
                    seen.add(ac)
        copy(c,'protein','snapshot_id,accession,name,taxon_id,function_text,file_label',proteins)
        copy(c,'protein_symbol','snapshot_id,accession,symbol',symbols)
        copy(c,'rna_xref','snapshot_id,accession,transcript_id,isoform_label,ref_version,ref_gene,ref_translation,file_label',refs,'ON CONFLICT DO NOTHING')
        copy(c,'go_term','snapshot_id,go_id,name,aspect,file_label',go.values(),'ON CONFLICT DO NOTHING')
        copy(c,'annotation','snapshot_id,annotation_id,accession,go_id,evidence,assigned_by,file_label',annotations)
        link(c,s)
        mark(c,s,'more_proteins',len(proteins))
        (DISK/'unmatched.txt').write_text('\n'.join(sorted(set(ids)-seen)))

if __name__=='__main__':run()
