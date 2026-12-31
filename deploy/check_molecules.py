"""Exercise the offline release in an isolated WSL cluster."""
from pathlib import Path
import json, os, unittest, sys, socket, struct
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deploy.pilot import main

def check():
    import local_db as db
    import build_db
    import psycopg
    from psycopg import errors
    from server import app,setup
    from import_molecules import sample_features,DIR,load_binary,KEY,digest
    from test_db import disposable
    assert db.SAMPLE_DIR and db.VOLUME.is_relative_to('/dev/shm')
    setup()
    with psycopg.connect(**db.connection_options()) as c:
        c.execute('SET search_path=drugtarget,pg_catalog')
        c.execute('REFRESH MATERIALIZED VIEW mv_mapping_counts')
        assert c.execute("SHOW listen_addresses").fetchone()==('',)
        assert c.execute('select count(*) from v_molecule_feature').fetchone()==(25,)
        assert not any(sample_features(c,1).values())
        assert not any(sample_features(c,1).values())
    client=app.test_client()

    class GoTests(unittest.TestCase):
        def test_migration(self):
            with disposable() as c:
                c.execute("SET LOCAL search_path=drugtarget,public")
                for f in build_db.SCRIPTS[:build_db.SCRIPTS.index('011_molecular_features')]:
                    c.execute((ROOT/'db'/(f+'.sql')).read_text())
                def keys():
                    return set(c.execute("""SELECT conrelid::regclass::text,pg_get_constraintdef(oid)
                       FROM pg_constraint WHERE connamespace='drugtarget'::regnamespace AND contype='p'"""))
                before=keys()
                self.assertEqual(len(before),45)
                for _ in range(2):
                    build_db.migrate(c)
                    self.assertTrue(before<=keys())
                    self.assertEqual(len(keys()),50)
                self.assertEqual({n for n,k in keys()-before},{'molecule_embedding','molecule_fingerprint','molecule_model','fingerprint_dictionary','rna_release_digest'})
        def test_binary(self):
            with psycopg.connect(**db.connection_options()) as c:
                c.execute("SET search_path=drugtarget,pg_catalog")
                path=db.VOLUME/'teach.bin'
                raw=b''.join(bytes.fromhex(r['input_sha']+r['fp']+r['vector']) for r in json.loads((DIR/'pilot.json').read_text()))
                path.with_suffix('.invalid.tsv').write_text('')
                def store(data):
                    path.write_bytes(data)
                    path.with_suffix('.json').write_text(json.dumps(dict(model=KEY.hex(),snapshot_id=1,total=25,encoded=25,invalid=0,missing=0,sha256=digest(data).hex())))
                store(raw)
                self.assertFalse(any(load_binary(c,path).values()))
                store(raw[:-4]+struct.pack('<f',42))
                with self.assertRaises(ValueError):
                    load_binary(c,path)
                store(raw[544:]+raw[544:1088])
                with self.assertRaises(ValueError):
                    load_binary(c,path)
                self.assertEqual(c.execute('SELECT count(*) FROM molecule_embedding').fetchone(),(25,))
        def test_go(self):
            def page(branch,p=1):
                r=client.get('/api/v1/1/go-context?go=GO:0007173&branch='+branch+'&page='+str(p))
                self.assertEqual(r.status_code,200)
                return r.json['items']
            self.assertEqual(sum(r['mapping_status']=='verified' for r in page('rna')),1)
            both=page('compounds')+page('compounds',2)
            self.assertEqual(len({r['compound_id'] for r in both}),25)
            self.assertTrue(all(r['encoded'] for r in both))
            self.assertEqual(client.get('/api/v1/1/go-context?go=GO:0007173&branch=knockout').status_code,400)
        def test_features(self):
            rows=json.loads((DIR/'pilot.json').read_text())
            for f in rows:
                url='/api/v1/1/molecule-features/'+f['id']
                val=client.get(url).json['features'][0]
                bits=int.from_bytes(bytes.fromhex(f['fp']),'little')
                self.assertEqual(sum(1<<bit for bit in val['on_bits']),bits)
                self.assertEqual(struct.pack('<64f',*val['embedding']).hex(),f['vector'])
            with psycopg.connect(**db.connection_options()) as c:
                c.execute('set search_path=drugtarget,public')
                with self.assertRaises(errors.CheckViolation),c.transaction():
                    c.execute("update molecule_embedding set embedding='x'::bytea")
                with self.assertRaises(errors.InsufficientPrivilege),c.transaction():
                    c.execute("SET LOCAL ROLE dtr_web")
                    c.execute("delete from molecule_embedding")

        def test_input(self):
            for query,code in [('go=GO:0007173&protein=BAD',404),('go=GO:0007173&page=0',400),
                    ('go=GO:0007173&branch=oops',400),('go=GO:0007173&go=GO:0007173',400),('go=oops',400)]:
                self.assertEqual(client.get('/api/v1/1/go-context?'+query).status_code,code)
            self.assertEqual(client.get('/api/v1/2/go-context?go=GO:0007173').status_code,404)
            self.assertEqual(client.get('/api/v1/1/molecule-features/CHEMBL123456789').status_code,404)


    suite=unittest.defaultTestLoader.loadTestsFromTestCase(GoTests)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromNames(['test_db','test_web','test_bulk']))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if '--browser' in sys.argv:
        browser_check()

def browser_check():
    from deploy.run import stack
    from playwright.sync_api import sync_playwright, expect
    with stack() as (url,_),sync_playwright() as pw:
        b=pw.chromium.launch()
        out=Path(os.environ.get('DTR_CHECK_DIR',ROOT/'.local'/'mol-check'))
        out.mkdir(parents=True,exist_ok=True)
        page=b.new_page(viewport={'width':1340,'height':860})
        page.set_default_timeout(8000)
        errors=[]
        page.on('pageerror',lambda err:errors.append(str(err)))
        page.goto(url+'/study')
        def click(t):
            page.get_by_role('button',name=t,exact=True).first.click()
        page.get_by_text('ENST00000275493.7',exact=True).wait_for()
        click('关联化合物')
        click('指纹与向量')
        with page.expect_download() as dl:
            click('下载指纹和向量 JSON')
        assert len(json.loads(dl.value.path().read_text())['features'][0]['embedding'])==64
        page.screenshot(path=out/'结构特征.png')
        click('下一页')
        expect(page.locator(".goStudy tbody tr")).to_have_count(5)

        click('上一页')
        expect(page.locator('.goStudy tbody tr')).to_have_count(20)
        click('指纹与向量')
        page.get_by_text('Morgan 指纹',exact=True).wait_for()
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=out/'移动端.png')
        assert not errors,errors
        b.close()
    with socket.socket() as s:
        assert s.connect_ex(('127.0.0.1',int(url.rsplit(':',1)[1])))!=0
    print('Browser OK: RNA, structure JSON, pagination, mobile, port closed')

if __name__=='__main__':
    main(check)
