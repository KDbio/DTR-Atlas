"""Read-only acceptance tests against both course snapshots."""
import io,csv,json,zipfile,unittest,struct
from unittest.mock import patch
from server import app
from related_api import FILES,GROUPS
from local_db import start
class Links(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start()
        cls.c=app.test_client()
    def get(self,q):
        res=self.c.get('/api/v1/'+q)
        self.assertEqual(res.status_code,200,(res.json,q))
        return res.json
    def post(self,kind,ids,groups,sid=10):
        return self.c.post(f'/api/v1/{sid}/batch',json=dict(kind=kind,ids=ids,groups=groups),headers={'X-DTR':'1'})
    def archive(self,*args,**kwargs):
        r=self.post(*args,**kwargs)
        self.assertEqual(r.status_code,200)
        z=zipfile.ZipFile(io.BytesIO(r.data))
        self.assertIsNone(z.testzip())
        manifest=json.loads(z.read('manifest.json'))
        self.assertEqual(int(r.headers['X-Row-Count']),manifest['rows'])
        return z,manifest
    def test_gene_species(self):
        genes=self.get('10/find/genes?q=EGFR')['items']
        self.assertEqual({x['species'] for x in genes},{'homo_sapiens','mus_musculus','rattus_norvegicus'})
        self.assertEqual(len(self.get('1/find/genes?q=EGFR')['items']),1)
        self.assertEqual(self.get('10/find/proteins?q=P00533')['items'][0]['taxon_id'],9606)
        alt=self.get('10/find/proteins?q=Q0SRB6')['items'][0]
        self.assertFalse(alt['annotated'])
        self.assertTrue(alt['has_sequence'])
    def test_traversal(self):
        for path in ['gene/ENSG00000146648','rna/ENST00000275493.7','protein/P00533','target/CHEMBL203','compound/CHEMBL68920']:
            r=self.get('1/related/'+path)['groups']
            self.assertEqual(set(r),set(GROUPS))
            for k,f,v in [('genes','gene_id','ENSG00000146648'),('proteins','accession','P00533'),('targets','target_id','CHEMBL203')]:
                self.assertIn(v,[x[f] for x in r[k]['items']])
            self.assertEqual(len(r['go']['items']),5)
            if path.startswith('compound/'):
                self.assertTrue(all(x['compound_id']=='CHEMBL68920' for x in r['activity']['items']))
            if path.startswith('rna/'):
                self.assertEqual(len(r['rna']['items']),1)
    def test_unmapped(self):
        r=self.get('10/related/rna/ENST00000450046?group=core')['groups']
        self.assertEqual(r['genes']['items'][0]['gene_id'],'ENSG00000146648')
        self.assertFalse(r['proteins']['items'])
        self.assertFalse(r['targets']['items'])
    def test_pages_and_files(self):
        ids=[]
        for page in range(1,4):
            r=self.get('1/related/target/CHEMBL203?group=compounds&page='+str(page))['groups']['compounds']
            ids.extend(x['compound_id'] for x in r['items'])
            self.assertEqual(r['more'],page!=3)
        z,m=self.archive('gene',['ENSG00000146648'],list(FILES),1)
        def read(name):
            return list(csv.DictReader(io.StringIO(z.read(name+'.csv').decode('utf-8-sig'))))
        self.assertEqual(len(set(ids)),25)
        self.assertEqual(ids,[x['compound_id'] for x in read('compounds')])
        self.assertEqual(len(read('activity')),25)
        self.assertEqual(len(read('go')),5)
        self.assertIn(b'>P00533 ',z.read('proteins.fasta'))
        esm=json.loads(z.read('esm.jsonl'))
        self.assertEqual(len(esm['token_ids']),1210)
        self.assertEqual(len(esm['protein_embedding']),320)
        self.assertEqual(esm['protein_embedding'],self.get('1/sequences/P00533')['protein_embedding'])
        self.assertEqual(len(z.read('structures.jsonl').splitlines()),25)
        self.assertEqual(m['objects']['ENSG00000146648']['mechanisms'],0)
    def test_zip_missing_and_dedup(self):
        z,m=self.archive('compound',['CHEMBL939','chembl939','CHEMBL9999999999','CHEMBL1200943'],['structures'])
        self.assertEqual(m['missing'],['CHEMBL9999999999'])
        a,b=map(json.loads,z.read('structures.jsonl').splitlines())
        self.assertEqual(len(a['on_bits']),60)
        self.assertEqual(len(a['embedding']),64)
        self.assertIsNone(b['embedding'])
    def test_input_limits(self):
        for kind,ids,groups,code in [('protein',['P00533']*51,['go'],400),('bad',['P00533'],['go'],400),
            ('gene',[],['go'],400),('protein',['P00533'],['credential'],400),('protein',['P00533'],['go','go'],400),
            ('gene',['ENSG00000000000'],['go'],404)]:
            self.assertEqual(self.post(kind,ids,groups).status_code,code)
        with patch('related_api.MAX_ROWS',2):
            self.assertEqual(self.post('gene',['ENSG00000146648'],['rna']).status_code,413)
        with patch('related_api.MAX_BYTES',2):
            self.assertEqual(self.post('protein',['P00533'],['fasta']).status_code,413)
        for q in ['?group=app_user','?page=0','?group=genes&group=go']:
            self.assertEqual(self.c.get('/api/v1/1/related/protein/P00533'+q).status_code,400)
        self.assertEqual(self.c.post('/api/v1/10/batch',json={}).status_code,403)
    def test_parts(self):
        def send(part,**changes):
            d=dict(kind='gene',ids=['ENSG00000146648'],groups=['structures'],part=part)
            d.update(changes)
            return self.c.post('/api/v1/1/batch',json=d,headers={'X-DTR':'1'})
        with patch('related_api.PART_SIZE',13):
            ids=[]
            for i,more in [(1,True),(2,False)]:
                r=send(i)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers['X-Has-More'],str(int(more)))
                with zipfile.ZipFile(io.BytesIO(r.data)) as z:
                    meta=json.loads(z.read('manifest.json'))
                    self.assertEqual((meta['part'],meta['more']),(i,more))
                    ids.extend(json.loads(row)['compound_id'] for row in z.read('structures.jsonl').splitlines())
            self.assertEqual(len(set(ids)),25)
            self.assertEqual(sorted(set(ids)),ids)
            self.assertEqual(send(3).status_code,404)
            for part in [0,None,True,'2',100001]:
                self.assertEqual(send(part).status_code,400)
            self.assertEqual(send(1,groups=['structures','go']).status_code,400)
            self.assertEqual(send(1,ids=['a','b']).status_code,400)
            z,m=self.archive('gene',['ENSG00000146648','ENSG00000146648.1'],['genes'],1)
            self.assertEqual(m['rows'],1)
    def test_tss(self):
        z,m=self.archive('gene',['ENSG00000141510'],['tss'])
        data=list(csv.DictReader(io.StringIO(z.read('tss.csv').decode('utf-8-sig'))))
        hits=[row for row in data if row['encode_file']]
        self.assertEqual(len(hits),383)
        self.assertTrue(all(r['assay']=='RAMPAGE' and r['assembly']=='GRCh38' for r in hits))
if __name__=='__main__':unittest.main()
