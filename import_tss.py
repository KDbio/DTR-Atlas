"""Import verified human ENCODE RAMPAGE BED peaks into the current ChEMBL catalog."""
import json,gzip,hashlib
from pathlib import Path
from fetch_tss import ROOT, BASE, catalog, valid
from bulk_common import db,snapshot,source,copy

def parse(s,label,raw):
    for n,line in enumerate(gzip.decompress(raw).decode('utf8').splitlines(),1):
        f=line.split('\t')
        if len(f)!=14 or f[5] not in ('+','-') or not f[0].startswith('chr'):
            raise ValueError((label,n,'invalid BED'))
        yield (s,label,n,f[0],int(f[1]),int(f[2]),1 if f[5]=='+' else -1,int(f[4]))

def load(c,s,entry):
    fid=entry['accession']
    m=json.loads((ROOT/(fid+'.json')).read_text())
    label=fid+'.bed.gz'
    path=ROOT/label
    raw=path.read_bytes()
    if (not valid(m) or fid!=m['accession'] or m['href']!=entry['href']
        or m['sha256_local']!=entry['sha256_local'] or m['md5sum']!=entry['md5sum']
        or len(raw)!=m['file_size'] or hashlib.md5(raw,usedforsecurity=False).hexdigest()!=m['md5sum']
        or hashlib.sha256(raw).hexdigest()!=m['sha256_local']):
        raise ValueError('源文件校验失败 '+fid)
    source(c,s,path,BASE+m['href'],sha=m['sha256_local'])
    if c.execute("SELECT 1 FROM tss_track WHERE snapshot_id=%s AND file_label=%s",(s,label)).fetchone():
        return 0
    sample=m['biosample_ontology']
    exp=m['dataset'].split('/')[2]
    c.execute('INSERT INTO tss_biosample VALUES(%s,%s) ON CONFLICT DO NOTHING',(sample['term_id'],sample['term_name']))
    c.execute('INSERT INTO tss_experiment(experiment,term_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',(exp,sample['term_id']))
    c.execute('INSERT INTO tss_track(snapshot_id,file_label,experiment,genome_annotation,md5sum) VALUES(%s,%s,%s,%s,%s)',(s,label,exp,m['genome_annotation'],m['md5sum']))
    vals=list(parse(s,label,raw))
    if not vals:raise ValueError('空文件 '+fid)
    with c.cursor().copy('COPY tss_peak(snapshot_id,file_label,line_no,chrom,start0,end0,strand,bed_score) FROM STDIN') as cur:
        for row in vals:cur.write_row(row)
    return len(vals)

def main():
    with db() as c:
        s=snapshot(c)
        c.execute("SELECT pg_advisory_xact_lock(35141009)")
        c.execute((Path(__file__).parent/'db/009_tss.sql').read_text())
        c.execute('GRANT SELECT ON tss_biosample,tss_experiment,tss_track,tss_peak,v_transcript_start,source_file TO dtr_web')
        loaded=skipped=0
        for entry in catalog():
            n=load(c,s,entry)
            loaded+=n
            if not n:skipped+=1
        if loaded:c.execute('ANALYZE tss_peak')
        counts=c.execute("""SELECT count(DISTINCT file_label),count(DISTINCT experiment),count(DISTINCT term_id),count(*)
          FROM tss_peak JOIN tss_track USING(snapshot_id,file_label) JOIN tss_experiment USING(experiment)
          WHERE snapshot_id=%s""",(s,)).fetchone()
        print('files, experiments, terms, peaks:',counts,'new peaks:',loaded,'existing files:',skipped)
        if counts[0]!=len(catalog()):raise ValueError('目录文件数不符')
if __name__=='__main__':main()
