from deploy.pilot import main
def test():
 import server,local_db,psycopg,upgrade_012
 from test_db import disposable
 from build_db import migrate,sample
 import numpy as np
 server.setup()
 with disposable() as c:
    migrate(c)
    sid=sample(c)
    c.execute("ALTER TABLE tss_experiment ADD COLUMN assay text NOT NULL DEFAULT 'RAMPAGE'; ALTER TABLE tss_track ADD COLUMN assembly text NOT NULL DEFAULT 'GRCh38'; ALTER TABLE esm_feature ADD COLUMN mean_f32 bytea")
    c.execute("INSERT INTO tss_biosample VALUES('t','sample');INSERT INTO tss_experiment(experiment,term_id) VALUES('ENCSR001AAA','t')")
    c.execute("""INSERT INTO tss_track(snapshot_id,file_label,experiment,genome_annotation,md5sum)
          SELECT snapshot_id,file_label,'ENCSR001AAA','test',repeat('1',32) FROM source_file LIMIT 1""")
    for k,v in c.execute('select aa_sha256,residue_f16 from esm_feature').fetchall():
        c.execute('UPDATE esm_feature SET mean_f32=%s WHERE aa_sha256=%s',(np.frombuffer(v,dtype='<f2').reshape(-1,320).mean(axis=0,dtype='<f4').tobytes(),k))
    back=local_db.VOLUME/'backup'
    upgrade_012.upgrade(c,back)
    upgrade_012.restore(c,back)
    with c.transaction(force_rollback=True):
        c.execute("update esm_feature set mean_f32=decode(repeat('00',1280),'hex')")
        try:upgrade_012.upgrade(c,local_db.VOLUME/'bad')
        except ValueError:pass
        else:raise AssertionError('corrupt means not rejected')
    upgrade_012.upgrade(c,local_db.VOLUME/'second')
    migrate(c)
    assert c.execute("select count(*) from esm_feature").fetchone()==(14,)
    print('Upgrade, rollback, corrupt cache rejection and second migration passed')
if __name__=='__main__':main(test)
