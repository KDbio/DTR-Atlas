"""Read-only verification of the original schema and the encoded D: catalog."""
import json, csv, time
from pathlib import Path
from bulk_common import db
from import_molecules import KEY, META
from server import app
from local_db import ROOT

def main():
    expected={}
    with (ROOT/'docs/database/关系模式.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            expected[r['表']]='PRIMARY KEY ('+r['主键']+')'
    with db() as c:
        c.execute("SET LOCAL work_mem='400MB'")
        c.execute("SET LOCAL enable_nestloop=off")
        c.execute("SET LOCAL max_parallel_workers_per_gather=0")
        real=dict(c.execute("""SELECT conrelid::regclass::text,pg_get_constraintdef(oid) FROM pg_constraint
             WHERE connamespace='drugtarget'::regnamespace AND contype='p'"""))
        assert real==expected and len(real)==49
        assert not c.execute("select 1 from pg_constraint where connamespace='drugtarget'::regnamespace and not convalidated").fetchone()
        assert c.execute("SHOW listen_addresses").fetchone()==('',)
        counts=dict(c.execute("""SELECT 'structures',count(*) FROM molecule_fingerprint
            UNION ALL SELECT 'fingerprints',count(*) FROM fingerprint_dictionary
            UNION ALL SELECT 'embeddings',count(*) FROM molecule_embedding WHERE model_key=%s""",(KEY,)))
        print('Feature counts',counts,flush=True)
        rows=c.execute("""SELECT snapshot_id,count(*) FROM v_molecule_feature
                   WHERE model_key=%s GROUP BY snapshot_id ORDER BY 1""",(KEY.hex(),)).fetchall()
        assert dict(rows)=={1:25,10:2897802},rows
        print('Snapshot coverage',rows,flush=True)
        for name,proj in [('tss_experiment',"experiment,term_id,'RAMPAGE'::text AS assay"),
            ('tss_track',"snapshot_id,file_label,experiment,'GRCh38'::text AS assembly,genome_annotation,md5sum")]:
            diff=c.execute(f"""WITH reconstructed AS (SELECT {proj} FROM {name})
                SELECT count(*) FROM ((SELECT * FROM v_{name} EXCEPT ALL SELECT * FROM reconstructed)
                    UNION ALL (SELECT * FROM reconstructed EXCEPT ALL SELECT * FROM v_{name})) AS mismatch""").fetchone()[0]
            assert not diff
            print('TSS projection and reconstruction',name,'differences',diff)
        c.execute("SET LOCAL enable_nestloop=on")
        missing=c.execute("SELECT compound_id FROM compound WHERE snapshot_id=10 AND canonical_smiles IS NULL LIMIT 1").fetchone()[0]
        size=c.execute("""SELECT sum(pg_total_relation_size(oid))::bigint FROM pg_class WHERE
          relnamespace='drugtarget'::regnamespace AND relname IN ('molecule_fingerprint',
              'molecule_model','fingerprint_dictionary','molecule_embedding')""").fetchone()[0]
    client=app.test_client()
    timings={}
    for path in ['go-context?go=GO:1900087&protein=P00533&branch=rna',
            'go-context?go=GO:1900087&protein=P00533&branch=compounds',
            'molecule-features/CHEMBL939','molecule-features/'+missing,'molecule-features/CHEMBL386025']:
        start=time.monotonic()
        res=client.get('/api/v1/10/'+path)
        timings[path]=round((time.monotonic()-start)*1000,1)
        print(path,res.status_code,timings[path],'ms',flush=True)
        assert res.status_code==200
        data=res.json
        if path.endswith('rna'):
            assert any(r['transcript_id']=='ENST00000275493' for r in data['items'])
        elif path.endswith('compounds'):
            assert any(r['encoded'] and r['target_id']=='CHEMBL203' for r in data['items'])
        elif path.endswith('CHEMBL939'):
            assert len(data['features'])==1
            feat=data['features'][0]
            assert len(feat['embedding'])==64 and feat['model_key']==KEY.hex() and 0<len(feat['on_bits'])<=2048
            print('CHEMBL939',len(feat['on_bits']),'on bits, first three dimensions',feat['embedding'][:3])
        else:
            assert data['features']==[]
    out=dict(keys=len(real),snapshots=dict(rows),**counts,bytes_including_indexes=size,
        model=META,api_ms=timings,tss_reconstruction_differences=0)
    (ROOT/'docs/database/验证/分子表征验收.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
    print('All checks passed')
if __name__=='__main__':main()
