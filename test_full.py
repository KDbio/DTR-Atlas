"""只读验收，直接连接现有 D 盘快照。无需启动网页。"""
import unittest
from decimal import Decimal
from server import app
import local_db


class FullCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        local_db.start()
        cls.client=app.test_client()
        cls.root='/api/10/'

    def read(self, path):
        response=self.client.get(self.root+path)
        self.assertEqual(response.status_code,200,path)
        return response.json

    def test_pair(self):
        path='compare?a=CHEMBL203&b=CHEMBL1824&measure=IC50&max_nm=100&group=both'
        data=self.read(path)
        self.assertEqual([data[k] for k in ['only_a','shared','only_b','total','rows_a','rows_b']],[5301,668,536,668,9229,1492])
        self.assertTrue(all(row['a_id'] and row['b_id'] for row in data['items']))
        self.assertEqual(self.client.get(self.root+path.replace('1824','203')).status_code,400)

    def test_filtered_bins(self):
        path='distribution?assay=CHEMBL674637&measure=IC50'
        data=self.read(path)
        self.assertEqual(data['bins'],[1,8,5,6,2,0])
        self.assertEqual(sum(data['bins']),data['total'])
        self.assertEqual(len(self.read(path+'&page=2')['items']),2)
        exact=self.read(path+'&cid=CHEMBL68920&units=nM&min_nm=41&max_nm=41')
        self.assertEqual((exact['total'],exact['items'][0]['activity_id']),(1,32260))
        self.assertEqual(sum(self.read(path+'&cid=CHEMBL68920&max_nm=40')['bins']),0)
        self.assertEqual(self.client.get(self.root+path+'&min_nm=42&max_nm=41').status_code,400)

    def test_catalog(self):
        data=self.read('resources')
        self.assertEqual(data['stats']['mapping'],{'verified':13645,'version_mismatch':24467})
        self.assertTrue(data['jobs'] and all(x['complete'] for x in data['jobs']))
        for k,n in dict(targets=18552,drugs=2921148,activity=24527044,rejected=0,rna=1224005,go=650912,goa=649278,rna_checked=24467,rna_same_protein=24467,xref=38112).items():
            self.assertEqual(data['stats'][k],n)
        self.assertEqual(self.read('find/drugs?q=gefitinib')['items'][0]['compound_id'],'CHEMBL939')
        self.assertEqual(self.read('compound/CHEMBL939')['links'][0]['target_id'],'CHEMBL203')

    def test_rna(self):
        t=self.read('targets/CHEMBL203')
        self.assertIn('IC50',t['eligible'])
        self.assertTrue(any(m['transcript_id']=='ENST00000275493' and m['mapping_status']=='verified' for m in t['maps']))
        self.assertTrue(any(m['mapping_status']=='version_mismatch' for m in t['maps']))
        self.assertTrue(t['go'])
        self.assertEqual(self.read('find/rna?q=ENST00000275493.7')['items'][0]['accessions'],'P00533')
        self.assertTrue(self.read('find/go?q=P00533')['items'])

    def test_distribution(self):
        e=self.read('activities/32260')
        self.assertEqual(Decimal(e['published_value'])*1000,Decimal(e['standard_value']))
        self.assertEqual(e['distribution'],dict(total=25,included=22,bins=[1,8,5,6,2,0]))
        self.assertEqual(str(e['pubmed_id']),'12127526')
        lower=self.read('activities/31863')
        self.assertEqual(lower['standard_relation'],'>')
        self.assertIsNone(lower['value_nm'])
        self.assertEqual(lower['distribution']['included'],0)
        self.assertEqual(self.client.get(self.root+'activities/0').status_code,404)

    def test_filter(self):
        url='targets/CHEMBL203?only=activities&measure=IC50&exact=1'
        a=self.read(url)['activities']
        b=self.read(url+'&offset=100')['activities']
        self.assertEqual(len({r['activity_id'] for r in a+b}),200)
        self.assertTrue(all(r['standard_type']=='IC50' and r['value_nm'] is not None for r in a+b))
        c=self.read(url+'&units=nM&max_nm=41&cid=CHEMBL68920')['activities']
        self.assertIn(32260,[r['activity_id'] for r in c])
        self.assertTrue(all(Decimal(r['value_nm'])<=41 and r['standard_units']=='nM' and r['compound_id']=='CHEMBL68920' for r in c))
        for bad in ['NaN','0','abc','-1','1e999']:
            self.assertEqual(self.client.get(self.root+url+'&max_nm='+bad).status_code,400)
        self.assertEqual(self.client.get(self.root+'targets/CHEMBL203?max_nm=41').status_code,400)

    def test_activity_paths(self):
        for q,key in [('CHEMBL203','target_id'),('CHEMBL939','compound_id'),('CHEMBL674637','assay_id'),('32260','activity_id')]:
            rows=self.read('find/activity?q='+q)['items']
            self.assertTrue(rows and all(str(r[key])==q for r in rows))

if __name__=='__main__':
    unittest.main(verbosity=2)
