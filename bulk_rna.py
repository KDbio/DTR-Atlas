"""Join ChEMBL protein accessions to UniProt evidence and Ensembl transcript models."""
import csv, gzip, re, time, json
from archives import SP, GTF, urls,digest
from bulk_common import *
from load_data import split_id
HUMAN='https://rest.uniprot.org/uniprotkb/stream?format=tsv&query=%28organism_id%3A9606%29%20AND%20%28reviewed%3Atrue%29&fields=accession,protein_name,gene_primary,organism_id,xref_ensembl,cc_function,go_id'

def reviewed(p):
    with gzip.open(p,'rt') as f:
        record=[]
        for line in f:
            if not line.startswith('//'):
                if line[:2] in ('AC','DE','GN','OX','DR','CC'):record.append(line.rstrip())
                continue
            text='\n'.join(record)
            record=[]
            ac=re.search(r'^AC   ([^;]+)',text,re.M)[1]
            yield ac,text

def swiss(text,ac):
    tax=int(re.search(r'NCBI_TaxID=(\d+)',text)[1])
    name=re.search(r'RecName: Full=([^;{]+)',text)
    gene=re.search(r'^GN   Name=([^;{ ]+)',text,re.M)
    func=''
    within=False
    for line in text.splitlines():
        if line.startswith('CC   -!- FUNCTION: '):
            within=True
            func+=' '+line[19:]
        elif within and line.startswith('CC       '):func+=' '+line.strip()[2:].strip()
        else:within=False
    xrefs=[]
    for tid,pid,gid,iso in re.findall(r'^DR   Ensembl; ([^;]+); ([^;]+); ([^; .]+(?:\.\d+)?)(?:\.?) *(?:\[([^\]]+)\])?',text,re.M):
        xrefs.append((tid,iso or ac,gid,pid))
    terms=[]
    for gid,aspect,title,ev,provider in re.findall(r'^DR   GO; (GO:\d+); ([CFP]):(.+?); ([^:;]+):(.+)\.$',text,re.M):
        terms.append((gid,{'F':'molecular_function','P':'biological_process','C':'cellular_component'}[aspect],title,ev,provider))
    return tax,name[1].strip() if name else None,gene[1] if gene else None,func.strip(),xrefs,terms

def human(p):
    with p.open() as f:
        rows=csv.reader(f,delimiter='\t',quoting=csv.QUOTE_NONE)
        next(rows)
        for ac,name,sym,tax,refs,func,terms in rows:
            links=[]
            for x in refs.split(';'):
                if not x.strip():continue
                t,*iso=x.strip().split()
                links.append((t,iso[0].strip('[]') if iso else ac,None,None))
            yield ac,(int(tax),name,sym,func,links,[(g,None,None,None,None) for g in terms.split('; ') if g])

def load_proteins(c,s,full=False):
    p=RAW/(SP if full else 'uniprot-human.tsv')
    label=source(c,s,p,urls[SP][0] if full else HUMAN)
    wanted=dict(c.execute("""SELECT DISTINCT accession,1 FROM component WHERE snapshot_id=%s
        AND component_type='PROTEIN' AND accession IS NOT NULL""",(s,)).fetchall())
    proteins=[];symbols=[];refs={};go={};annotations=[]
    entries=((ac,swiss(txt,ac)) for ac,txt in reviewed(p) if ac in wanted) if full else human(p)
    for ac,(tax,name,symbol,func,links,terms) in entries:
        if ac not in wanted:continue
        proteins.append((s,ac,name,tax,func or None,label))
        if symbol:symbols.append((s,ac,symbol))
        for t,iso,gid,pid in links:
            tid,v=split_id(t)
            refs[(ac,tid,iso)]=(s,ac,tid,iso,v,gid,pid,label)
        for i,(gid,aspect,title,ev,provider) in enumerate(terms):
            go[gid]=(s,gid,title,aspect,label)
            annotations.append((s,'SP:'+ac+':'+str(i),ac,gid,ev,provider,label))
    if not proteins or not refs or not go:raise ValueError('empty protein source')
    if full:
        # Replace only the provisional human links with the richer release, in one transaction.
        c.execute("DELETE FROM annotation WHERE snapshot_id=%s AND file_label='uniprot-human.tsv' AND accession=ANY(%s)",(s,[r[1] for r in proteins]))
        c.execute("DELETE FROM rna_xref WHERE snapshot_id=%s AND file_label='uniprot-human.tsv' AND accession=ANY(%s)",(s,[r[1] for r in proteins]))
    copy(c,'protein','snapshot_id,accession,name,taxon_id,function_text,file_label',proteins,
        'ON CONFLICT(snapshot_id,accession) DO UPDATE SET name=coalesce(excluded.name,protein.name),function_text=coalesce(excluded.function_text,protein.function_text),file_label=excluded.file_label')
    copy(c,'protein_symbol','snapshot_id,accession,symbol',symbols,'ON CONFLICT DO NOTHING')
    copy(c,'rna_xref','snapshot_id,accession,transcript_id,isoform_label,ref_version,ref_gene,ref_translation,file_label',refs.values())
    copy(c,'go_term','snapshot_id,go_id,name,aspect,file_label',go.values(),
        'ON CONFLICT(snapshot_id,go_id) DO UPDATE SET name=excluded.name,aspect=excluded.aspect,file_label=excluded.file_label')
    copy(c,'annotation','snapshot_id,annotation_id,accession,go_id,evidence,assigned_by,file_label',annotations)
    mark(c,s,label,len(proteins))
    print('xref,GO',len(refs),len(annotations))

def attrs(line):
    return dict(re.findall(r'(\w+) "([^"]*)"',line))

def gtf(c,s,name):
    p=RAW/name
    label=source(c,s,p,urls[name][0])
    species,asm=name.split('.')[:2]
    genes={};trans={};tr_to_prot={};products={}
    with gzip.open(p,'rt') as f:
        for line in f:
            if line.startswith('#'):continue
            a=line.rstrip().split('\t')
            if a[2] not in ('transcript','gene','CDS'):continue
            if a[2]=='CDS':
                match=re.search(r'transcript_id "([^"]+)"',a[8])
                if not match or match[1] in tr_to_prot:continue
            d=attrs(a[8]);gid=d['gene_id']
            if a[2]=='gene':
                genes[gid]=(s,gid,d.get('gene_version'),d.get('gene_name'),species.lower(),asm,a[0],label)
            elif a[2]=='transcript':
                t=d['transcript_id']
                trans[t]=(s,t,d.get('transcript_version'),gid,d['transcript_biotype'],'"Ensembl_canonical"' in a[8],
                          int(a[3]),int(a[4]),1 if a[6]=='+' else -1,label)
            elif 'protein_id' in d:
                pid=d['protein_id']
                products[pid]=(s,pid,d.get('protein_version'))
                tr_to_prot[d['transcript_id']]=pid
    if not trans or not products:raise ValueError('empty GTF')
    # Full gene set retained; linked target transcripts are explicitly distinguished in queries.
    copy(c,'gene','snapshot_id,gene_id,version,symbol,species,assembly,region,file_label',genes.values())
    copy(c,'translation','snapshot_id,translation_id,version',products.values())
    copy(c,'transcript','snapshot_id,transcript_id,version,gene_id,biotype,is_canonical,start_pos,end_pos,strand,file_label,translation_id',
        ((*r,tr_to_prot.get(t)) for t,r in trans.items()))
    mark(c,s,name,len(trans))

def link(c,s):
    rows=c.execute("""SELECT x.accession,x.transcript_id,x.isoform_label,x.ref_version,x.ref_gene,x.ref_translation,x.file_label
       FROM rna_xref x JOIN transcript t USING(snapshot_id,transcript_id)
       JOIN gene g USING(snapshot_id,gene_id) JOIN protein p USING(snapshot_id,accession)
       WHERE x.snapshot_id=%s AND (p.taxon_id,g.species) IN
         ((9606,'homo_sapiens'),(10090,'mus_musculus'),(10116,'rattus_norvegicus'))""",(s,)).fetchall()
    iso=set();links=[]
    for ac,tid,i,v,g,p,label in rows:
        iso.add((s,i,ac))
        links.append((s,i,tid,v,*split_id(g),*split_id(p),label))
    c.execute("DELETE FROM protein_transcript_map WHERE snapshot_id=%s",(s,))
    copy(c,'isoform','snapshot_id,isoform_id,accession',iso,'ON CONFLICT DO NOTHING')
    copy(c,'protein_transcript_map','snapshot_id,isoform_id,transcript_id,ref_transcript_version,ref_gene_id,ref_gene_version,ref_translation_id,ref_translation_version,file_label',links)
    c.execute("""INSERT INTO enrichment_record(snapshot_id,chembl_component_id,provider,status)
        SELECT c.snapshot_id,c.chembl_component_id,'Ensembl',CASE WHEN c.component_type<>'PROTEIN' THEN 'not_applicable'
        WHEN p.accession IS NULL THEN 'pending' WHEN r.accession IS NULL THEN 'unmapped' ELSE 'mapped' END
        FROM component c LEFT JOIN protein p USING(snapshot_id,accession)
        LEFT JOIN (SELECT DISTINCT snapshot_id,accession FROM rna_xref) r USING(snapshot_id,accession)
        WHERE c.snapshot_id=%s ON CONFLICT(snapshot_id,chembl_component_id,provider) DO UPDATE SET status=excluded.status""",(s,))
    # 同一事务刷新后再发布完成标记，网页在刷新期间仍能读到上次提交的汇总。
    c.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_mapping_counts")
    mark(c,s,'linked',len(links))

def process():
    with db() as c:
        s=snapshot(c)
        c.execute("SELECT pg_advisory_lock(3514116)")
        for name in ['uniprot-human.tsv',*GTF,SP]:
            if state(c,s,name)[2]:continue
            if name!='uniprot-human.tsv' and not (RAW/(name+'.sha256')).exists():continue
            if name in GTF:gtf(c,s,name)
            else:load_proteins(c,s,name==SP)
            link(c,s)
            c.commit()
        return all(state(c,s,n)[2] for n in [*GTF,SP])

if __name__=='__main__':
    import sys
    while not process() and '--watch' in sys.argv:time.sleep(45)
