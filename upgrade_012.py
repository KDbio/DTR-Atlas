"""Transactional v11 upgrade for the local D: cluster. Keep the backup outside the repository."""
import argparse, hashlib, json, os
from pathlib import Path
import numpy as np
from bulk_common import db
from local_db import ROOT,DISK

def upgrade(c,folder):
    c.execute("SET LOCAL lock_timeout='5s'")
    c.execute("LOCK TABLE esm_feature,tss_experiment,tss_track,esm_model IN SHARE ROW EXCLUSIVE MODE")
    needed=c.execute("""SELECT count(*) FROM information_schema.columns WHERE table_schema='drugtarget'
        AND (table_name,column_name) IN (('tss_experiment','assay'),('tss_track','assembly'),('esm_feature','mean_f32'))""").fetchone()[0]
    if not needed:
        print('v12 already installed')
        return
    if needed!=3:
        raise ValueError('Unexpected partial schema')
    folder.mkdir(parents=True,exist_ok=False)
    meta={}
    for t in ['tss_experiment','tss_track']:
        cols='experiment,term_id,assay' if t=='tss_experiment' else 'snapshot_id,file_label,experiment,assembly,genome_annotation,md5sum'
        rows=c.execute(f'SELECT {cols} FROM {t} ORDER BY 1,2').fetchall()
        meta[t]=rows
    out=folder/'mean.tsv'
    with out.open('x') as f,c.cursor(name='old_means') as cur:
        cur.itersize=24
        cur.execute("""SELECT aa_sha256,model_key,embedding_dim,residue_f16,mean_f32
            FROM esm_feature JOIN esm_model USING(model_key)""")
        n=0
        for h,key,dim,raw,mean in cur:
            rebuilt=np.frombuffer(raw,dtype='<f2').reshape(-1,dim).mean(axis=0,dtype='<f4').tobytes()
            if mean!=rebuilt or any(ch in key for ch in '\t\r\n'):
                raise ValueError('Cannot reconstruct '+h)
            print(h,key,mean.hex(),sep='\t',file=f)
            n+=1
        f.flush()
        os.fsync(f.fileno())
    meta.update(features=n,sha256=hashlib.sha256(out.read_bytes()).hexdigest())
    (folder/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    print('Backed up and matched',n,'means',flush=True)
    c.execute("SET LOCAL dtr.mean_checked='yes'")
    c.execute((ROOT/'db/012_normalize_features.sql').read_text())
    for t in ['tss_experiment','tss_track']:
        if meta[t]!=c.execute(f'SELECT * FROM v_{t} ORDER BY 1,2').fetchall():
            raise ValueError(t+' failed to reconstruct')
        print(t,len(meta[t]),'rows matched')
    if n!=c.execute('SELECT count(*) FROM esm_feature').fetchone()[0]:
        raise ValueError('Feature count mismatch')
    c.execute('GRANT SELECT ON v_tss_track,v_tss_experiment TO dtr_web')
    print('v12 checks passed')

def restore(c,folder):
    """Return to the old layout with the old application, before accepting new data."""
    m=json.loads((folder/'manifest.json').read_text())
    src=folder/'mean.tsv'
    if hashlib.sha256(src.read_bytes()).hexdigest()!=m['sha256']:
        raise ValueError('Backup digest mismatch')
    c.execute('LOCK TABLE esm_feature,tss_experiment,tss_track IN ACCESS EXCLUSIVE MODE')
    for t in ['tss_experiment','tss_track']:
        if [tuple(r) for r in m[t]]!=c.execute(f'SELECT * FROM v_{t} ORDER BY 1,2').fetchall():
            raise ValueError('TSS content has changed')
    c.execute("""CREATE TEMP TABLE old_means(h text,k text,v text,PRIMARY KEY(h,k)) ON COMMIT DROP""")
    with c.cursor().copy('COPY old_means FROM STDIN') as cp,src.open() as f:
        for line in f:cp.write_row(line.rstrip('\n').split('\t'))
    if m['features']!=c.execute('SELECT count(*) FROM esm_feature').fetchone()[0]:
        raise ValueError('Feature count mismatch')
    c.execute("""ALTER TABLE esm_feature ADD COLUMN mean_f32 bytea;
       UPDATE esm_feature SET mean_f32=decode(v,'hex') FROM old_means WHERE aa_sha256=h AND model_key=k;
       ALTER TABLE esm_feature ALTER COLUMN mean_f32 SET NOT NULL;
       ALTER TABLE tss_experiment ADD COLUMN assay text NOT NULL DEFAULT 'RAMPAGE' CHECK(assay='RAMPAGE');
       ALTER TABLE tss_experiment ALTER COLUMN assay DROP DEFAULT;
       DROP VIEW v_tss_track,v_tss_experiment;
       ALTER TABLE tss_track RENAME COLUMN genome_annotation TO tmp_annotation;
       ALTER TABLE tss_track RENAME COLUMN md5sum TO tmp_md5;
       ALTER TABLE tss_track ADD COLUMN assembly text NOT NULL DEFAULT 'GRCh38' CHECK(assembly='GRCh38');
       ALTER TABLE tss_track ALTER COLUMN assembly DROP DEFAULT;
       ALTER TABLE tss_track ADD COLUMN genome_annotation text, ADD COLUMN md5sum text;
       UPDATE tss_track SET genome_annotation=tmp_annotation,md5sum=tmp_md5;
       ALTER TABLE tss_track ALTER COLUMN genome_annotation SET NOT NULL,ALTER COLUMN md5sum SET NOT NULL,
         ADD CHECK(md5sum ~ '^[a-f0-9]{32}$'),DROP COLUMN tmp_annotation,DROP COLUMN tmp_md5""")
    c.execute("""CREATE OR REPLACE FUNCTION check_feature_shape() RETURNS trigger LANGUAGE plpgsql
       SET search_path=pg_catalog,drugtarget AS $$
       DECLARE n int; width int;
       BEGIN
         SELECT length(residues) INTO STRICT n FROM aa_sequence WHERE aa_sha256=NEW.aa_sha256;
         SELECT embedding_dim INTO STRICT width FROM esm_model WHERE model_key=NEW.model_key;
         IF octet_length(NEW.token_ids)<>n OR octet_length(NEW.residue_f16)<>2*n*width OR octet_length(NEW.mean_f32)<>4*width THEN
           RAISE EXCEPTION 'ESM feature shape mismatch' USING ERRCODE='23514';
         END IF;
         RETURN NEW;
       END $$""")
    print('v11 columns restored.')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('backup',type=Path)
    ap.add_argument('--restore',action='store_true')
    args=ap.parse_args()
    with db() as c:
        (restore if args.restore else upgrade)(c,args.backup)
    print('Committed')
