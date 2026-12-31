"""Read-only full catalog checks. No external network and no web listener required."""
import csv,io,unittest
from unittest.mock import patch
import local_db
from server import app
from export_api import safe

class Downloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        local_db.start()
        cls.http=app.test_client()
        cls.base='/api/10/exports/'
        cls.gene='gene/ENSG00000146648/'
        cls.tp53='gene/ENSG00000141510/tss'

    def data(self,path):
        res=self.http.get(self.base+path)
        self.assertEqual(res.status_code,200)
        return res.json

    def csv(self,path):
        res=self.http.get(self.base+path+('&' if '?' in path else '?')+'format=csv')
        self.assertEqual(res.status_code,200)
        self.assertEqual(res.mimetype,'text/csv')
        self.assertTrue(res.data.startswith(b'\xef\xbb\xbf'))
        rows=list(csv.DictReader(io.StringIO(res.data.decode('utf-8-sig'))))
        self.assertEqual(int(res.headers['X-Row-Count']),len(rows))
        return rows

    def test_species(self):
        d=self.http.get('/api/10/export-objects?q=EGFR').json
        self.assertEqual({o['context'] for o in d['items']},{'homo_sapiens','mus_musculus','rattus_norvegicus'})

    def test_all_rows(self):
        d=self.data(self.gene+'go')
        self.assertEqual((d['total'],len(d['items'])),(969,20))
        ids=[x['annotation_id'] for x in self.csv(self.gene+'go')]
        self.assertEqual(len(set(ids)),969)
        self.assertEqual(ids,[r['annotation_id'] for r in self.csv('target/CHEMBL203/go')])
        self.assertEqual(ids,[r['annotation_id'] for p in range(1,(d['total']+19)//20+1) for r in self.data(self.gene+'go?page='+str(p))['items']])

    def test_filter(self):
        rows=self.csv('protein/P00533/go?aspect=molecular_function')
        self.assertEqual(len(rows),659)
        self.assertTrue(all(x['aspect']=='molecular_function' and x['evidence'] and x['source_sha256'] for x in rows))

    def test_tss(self):
        rows=self.csv(self.tp53+'?hits=1')
        self.assertEqual(len(rows),383)
        self.assertTrue(all(r['strand']=='-1' and int(r['bed_start0'])<=int(r['annotated_tss_1based'])-1<int(r['bed_end0']) and r['assembly']=='GRCh38' and r['assay']=='RAMPAGE' for r in rows))
        self.assertEqual(int(rows[0]['annotated_tss_1based']),7687490)
        egfr=self.data('target/CHEMBL203/tss')
        self.assertEqual(egfr['items'][0]['annotated_tss_1based'],55019017)
        self.assertEqual(egfr['total'],4)
        self.assertEqual(self.data('target/CHEMBL203/tss?hits=1')['total'],0)
        self.assertEqual(self.data('gene/ENSMUSG00000020122/tss?hits=1')['total'],0)

    def test_errors(self):
        for path,code in [('target/NONE/go',404),(self.gene+'go?aspect=invalid',400),(self.gene+'go?page=0',400),
                          (self.tp53+'?hits=yes',400),('target/CHEMBL203/tss?format=csv&hits=1',404)]:
            self.assertEqual(self.http.get(self.base+path).status_code,code)
        with patch('export_api.LIMIT',5):
            self.assertEqual(self.http.get(self.base+self.gene+'go?format=csv').status_code,413)
        self.assertEqual(safe(' =2+2'),"' =2+2")
        self.assertEqual(safe(-1),-1)
