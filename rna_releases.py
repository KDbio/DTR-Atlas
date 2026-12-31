"""Compare only version-discordant Ensembl cross-references, preserving the snapshot."""
import gzip, hashlib, json, re, subprocess as sp
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from bulk_common import db, snapshot, source, copy
from local_db import DISK
from fetch_goa import fetch, sha
RAW=DISK/'GOA-RNA'/'raw'
SPECIES={'homo_sapiens':'Homo_sapiens.GRCh38','mus_musculus':'Mus_musculus.GRCm39'}
def acquire(args):
    species,release,kind=args
    stem=SPECIES[species]
    url=f'https://ftp.ensembl.org/pub/release-{release}/fasta/{species}/{kind}/'
    name=f'{stem}.{kind}.all.fa.gz'
    file=RAW/f'{stem}.{release}.{kind}.all.fa.gz'
    check=RAW/(file.name+'.checksums')
    if not check.exists():fetch(url+'CHECKSUMS',check,'*/*')
    if not file.exists():
        tmp=RAW/(file.name+'.download')
        sp.run(['curl','-fsSL','--retry','4','--retry-all-errors','--max-time','1600',url+name,'-o',tmp],check=True)
        tmp.replace(file)
    values=sp.check_output(['sum',file],text=True).split()[:2]
    if not any(line.split()==values+[name] for line in check.read_text().splitlines()):
        raise ValueError('Ensembl CHECKSUMS mismatch: '+file.name)
    return file,url+name
def digests(file,kind,wanted):
    seq=None
    with gzip.open(file,'rb') as f:
        for line in f:
            if line.startswith(b'>'):
                if seq is not None:yield key,version,seq.hexdigest()
                seq=None
                head=line[1:].decode().split(None,6)
                tid=head[0] if kind=='cdna' else head[4].removeprefix('transcript:')
                key=tid.partition('.')[0]
                if key not in wanted:continue
                version,gene,peptide=wanted[key]
                if (tid!=f'{key}.{version}' or head[3]!='gene:'+gene
                    or (kind=='pep' and head[0]!=peptide)):
                    raise ValueError((file.name,key,head[:5],wanted[key]))
                seq=hashlib.sha256()
            elif seq is not None:
                seq.update(line.strip())
        if seq is not None:yield key,version,seq.hexdigest()

def prepare(c,sid):
    RAW.mkdir(exist_ok=True,parents=True)
    wanted={(s,n):{} for s in SPECIES for n in (115,116)}
    data=c.execute("""SELECT g.species,m.transcript_id,m.ref_transcript_version,m.transcript_version,
          m.gene_id,m.ref_gene_version,m.gene_version,m.translation_id,m.translation_version,
          m.ref_translation_id,m.ref_translation_version,m.ref_gene_id
       FROM v_mapping m JOIN gene g USING(snapshot_id,gene_id)
       WHERE m.snapshot_id=%s AND m.mapping_status='version_mismatch'""",(sid,)).fetchall()
    for spc,tid,v1,v2,g,gv1,gv2,p,pv,refp,refpv,refg in data:
        if (g,p,pv)!=(refg,refp,refpv) or None in (g,p,pv,gv1,gv2,v1,v2):
            raise ValueError('Unmatched identity '+tid)
        for n,v,gv in [(115,v1,gv1),(116,v2,gv2)]:
            expected=(v,f'{g}.{gv}',f'{p}.{pv}')
            if wanted[spc,n].setdefault(tid,expected)!=expected:raise ValueError('Conflicting reference '+tid)
    tasks=[(s,n,k) for s,n in wanted for k in ('cdna','pep')]
    dig=[]; meta=[]
    with ThreadPoolExecutor(2) as pool:
        for (s,n,k),(p,url) in zip(tasks,pool.map(acquire,tasks)):
            rows=list(digests(p,k,wanted[s,n]))
            if len(rows)!=len(wanted[s,n]) or {r[0] for r in rows}!=set(wanted[s,n]):raise ValueError(p.name)
            dig.extend((sid,tid,p.name,v,h) for tid,v,h in rows)
            meta.append((p,url,sha(p)))
            print('FASTA',p.name,len(rows),flush=True)
    return dig,meta,len(data)

def load(c,sid,prepared):
    dig,meta,expected=prepared
    for p,url,h in meta:source(c,sid,p,url,sha=h)
    copy(c,'rna_release_digest','snapshot_id,transcript_id,file_label,transcript_version,sequence_sha256',
         dig,'ON CONFLICT DO NOTHING')
    diff=c.execute("""SELECT count(*) FROM (TABLE stage_rna_release_digest EXCEPT
        SELECT * FROM rna_release_digest WHERE snapshot_id=%s) x""",(sid,)).fetchone()[0]
    result=c.execute("""SELECT sequence_check,count(*) FROM v_checked_mapping
        WHERE snapshot_id=%s AND mapping_status='version_mismatch' GROUP BY 1""",(sid,)).fetchall()
    if diff or sum(v for k,v in result if k)!=expected:raise ValueError((diff,result,expected))
    return dict(result)
if __name__=='__main__':
    with db() as c:
        s=snapshot(c)
        rows,meta,n=prepare(c,s)
        print(n,len(rows))
