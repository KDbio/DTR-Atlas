"""Read-only. Requires both DTR snapshots. Run with python -m unittest test_query_edges."""
import csv,io,json,zipfile,unittest,hashlib
from decimal import Decimal
from unittest.mock import patch
from collections import Counter
from psycopg import connect
import numpy as np
from server import app,options
from related_api import FILES,GROUPS
from export_api import safe
from query_rules import parse_ensembl

class QueryEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=app.test_client()
        cls.db=connect(**options())
        cls.addClassCleanup(cls.db.close)
        cls.db.execute('SET TRANSACTION READ ONLY')
        cls.db.execute('SET search_path=drugtarget,pg_catalog')

    def get(self,path,code=200):
        r=self.c.get('/api/v1/'+path)
        self.assertEqual(r.status_code,code,(path,r.status_code,r.json if r.is_json and r.status_code>=400 else None)
                         if r.status_code!=code else path)
        return r.json if r.is_json else r.data

    def post(self,kind,ids,groups,sid=10,part=None,code=200):
        body=dict(kind=kind,ids=ids,groups=groups)
        if part is not None:body['part']=part
        r=self.c.post(f'/api/v1/{sid}/batch',json=body,headers={'X-DTR':'1'})
        self.assertEqual(r.status_code,code,(body,r.status_code))
        if code!=200:
            self.assertTrue(r.is_json)
            self.assertNotIn('Content-Disposition',r.headers)
            return r.json
        z=zipfile.ZipFile(io.BytesIO(r.data))
        self.assertIsNone(z.testzip())
        m=json.loads(z.read('manifest.json'))
        self.assertEqual(m['rows'],int(r.headers['X-Row-Count']))
        self.assertEqual(m['rows'],sum(sum(v.values()) for v in m['objects'].values()))
        self.assertEqual(','.join(m['empty']),r.headers['X-Empty-Ids'])
        self.assertEqual(','.join(m['missing']),r.headers['X-Missing-Ids'])
        return z,m

    def csv(self,data):
        self.assertTrue(data.startswith(b'\xef\xbb\xbf'))
        return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'),newline='')))

    def test_response_contract(self):
        from pathlib import Path
        from jsonschema import Draft202012Validator
        import re
        spec=json.loads((Path(__file__).parent/'docs/openapi.json').read_text())
        def check(path):
            raw='/'+path.split('?',1)[0]
            route,= [r for r in spec['paths'] if re.fullmatch(re.sub(r'\{[^}]+\}',r'[^/]+',r),raw)]
            schema=spec['paths'][route]['get']['responses']['200']['content']['application/json']['schema']
            validator=Draft202012Validator({**schema,'components':spec['components']})
            err=next(validator.iter_errors(self.get(path)),None)
            if err:self.fail(f'{path} {list(err.absolute_path)} {err.message[:280]}')
        for sid in [1,10]:
            for part in ['find/'+k for k in ['targets','genes','activity','drugs','go','rna','proteins']]+[
                'resources','targets/CHEMBL203','targets/CHEMBL203?only=activities','protein/P00533',
                'export-objects?q=EGFR','exports/protein/P00533/go','exports/gene/ENSG00000146648/tss',
                'go-context?go=GO:0007173&branch=compounds','related/rna/ENST00000275493',
                'related/target/CHEMBL203','sequences?q=P00533','sets']:
                with self.subTest(sid=sid,part=part):check(f'{sid}/{part}')
        for path in ['10/protein/Q0SRB6','10/related/protein/Q0SRB6','10/compound/CHEMBL254857',
                     '10/related/compound/CHEMBL254857','10/export-objects?q=Q0SRB6',
                     '10/exports/protein/Q0SRB6/go','10/find/genes?q=GS1-204I12.4',
                     '10/exports/target/CHEMBL203/go?page=50','10/activities/32260','10/molecule-features/CHEMBL939']:
            with self.subTest(path=path):check(path)

    def test_offset_overflow(self):
        page=self.get('10/targets/CHEMBL203?only=activities&offset=32700')['activities']
        self.assertEqual(len(page),100)
        short=self.get('10/find/activity?q=CHEMBL203&page=1639')['items']
        self.assertEqual([x['activity_id'] for x in short],[x['activity_id'] for x in page[60:80]])
        root='ENSG00000146648'
        rows=self.get('10/related/gene/'+root+'?group=activity&page=3277')['groups']['activity']['items']
        z,m=self.post('gene',[root],['activity'],part=33)
        download=self.csv(z.read('activity.csv'))[760:770]
        self.assertEqual(len(rows),10)
        self.assertEqual([str(x['activity_id']) for x in rows],[x['activity_id'] for x in download])

    def test_preserve_source_labels(self):
        rows=self.get('10/targets/CHEMBL3880?only=activities&measure=KD')['activities']
        self.assertEqual([x['standard_type'] for x in rows],['KD']*3)
        self.get('10/targets/CHEMBL203?measure=IC50&max_nm=1_0',400)
        items=self.get('10/find/genes?q=GS1-204I12.4')['items']
        self.assertEqual(items[0]['gene_id'],'ENSG00000261729')
        rows=self.get('10/related/compound/CHEMBL254857?group=mechanisms')['groups']['mechanisms']['items']
        self.assertEqual([x['target_id'] for x in rows],[None])

    def test_version_identity(self):
        for kind,id,version in [('gene','ENSG00000146648','23'),('rna','ENST00000275493','7'),('translation','ENSP00000275493','2')]:
            route='10/find/'+('genes' if kind=='gene' else 'rna')+'?q='
            unversioned=self.get(route+id)
            self.assertTrue(unversioned['items'])
            self.assertEqual(unversioned,self.get(route+id.lower()+'.'+version))
            for suffix in ['.999','.0','.oops','.'+version+'.3','.']:
                self.assertFalse(self.get(route+id+suffix)['items'],id+suffix)
            if kind=='translation':continue
            for path in ['10/related/'+kind+'/'+id+'.999?group=core']:
                self.get(path,404)
            group='genes' if kind=='gene' else 'rna'
            z,m=self.post(kind,[id,id+'.'+version,id+'.999',id.lower()],[group])
            self.assertEqual((m['missing'],m['rows']),([id+'.999'],1))
            self.assertEqual(self.csv(z.read(group+'.csv'))[0]['root_id'],id)
            self.post(kind,[id+'.999'],[group],code=404)
        self.assertFalse(self.get('10/export-objects?q=ENSG00000146648.999')['items'])
        self.get('10/exports/gene/ENSG00000146648.999/go',404)
        self.assertEqual(self.get('10/exports/gene/ensg00000146648.23/go')['total'],969)
        self.assertEqual(parse_ensembl('AC007.1'),('AC007.1',None,None))
        self.assertEqual(self.get('10/find/rna?q=P00533-1')['items'][0]['transcript_id'],'ENST00000275493')

    def test_identifier_and_symbol(self):
        for sid in [1,10]:
            refs={r[0] for r in self.db.execute("""select distinct accession from protein_symbol
              where snapshot_id=%s and upper(symbol)='EGFR' union select distinct accession from v_mapping
              join gene using(snapshot_id,gene_id) where snapshot_id=%s and upper(symbol)='EGFR' and ref_gene_id=gene_id""",(sid,sid))}
            for path in ['find/proteins','sequences']:
                rows=self.get(f'{sid}/{path}?q=%20eGfR%20')['items']
                self.assertEqual({r['accession'] for r in rows},refs)
            self.assertTrue(self.get(f'{sid}/find/go?q=egfr')['items'])
            targets=self.get(f'{sid}/find/targets?q=egfr')
            self.assertFalse(targets['more'])
            self.assertEqual({r['chembl_id'] for r in targets['items']},{r[0] for r in self.db.execute("""
                SELECT DISTINCT chembl_id FROM target_component JOIN component USING(snapshot_id,chembl_component_id)
                WHERE snapshot_id=%s AND accession=ANY(%s) AND component_type='PROTEIN'""",(sid,list(refs)))})
        self.assertTrue(self.get('10/find/targets?q=EGFR&match=text')['more'])
        for path,field,key in [('targets','chembl_id','CHEMBL203'),('compound','compound_id','CHEMBL939'),
                ('protein','accession','P00533'),('sequences','accession','P00533'),
                ('molecule-features','compound_id','CHEMBL939')]:
            self.assertEqual(self.get('10/'+path+'/'+key.lower()),self.get('10/'+path+'/'+key))
        for char in ['%25','_','%21']:
            self.assertFalse(self.get('1/find/targets?q='+char)['items'])
        self.assertIsNone(self.get('10/protein/Q0SRB6')['taxon_id'])
        self.assertEqual(self.get('10/exports/protein/Q0SRB6/go')['total'],0)
        self.assertEqual(self.get('10/export-objects?q=Q0SRB6')['items'][0]['kind'],'protein')
        self.get('10/exports/protein/Q0SRB6/go?format=csv',404)

    def test_find_edges(self):
        cases=[('genes','gene_id','gene','gene_id',200649),('targets','chembl_id',None,None,18552),
            ('proteins','accession',None,None,12325),('activity','activity_id','activity','activity_id',24527044),
            ('go','annotation_id','v_annotation','annotation_id',650912),('rna','transcript_id','transcript','transcript_id',1224005),
            ('drugs','compound_id','compound','compound_id',2921148)]
        for kind,k,table,key,total in cases:
            with self.subTest(kind=kind):
                last=(total+19)//20
                ids=[]
                for page in [last-1,last,last+1]:
                    d=self.get(f'10/find/{kind}?page={page}')
                    self.assertEqual(len(d['items']),max(0,min(20,total-(page-1)*20)))
                    self.assertEqual(d['more'],page<last)
                    ids.extend(r[k] for r in d['items'])
                self.assertEqual(len(ids),len(set(ids)))
                if table:
                    ref=[r[0] for r in self.db.execute(f'select {key} from {table} where snapshot_id=10 order by {key} desc limit %s',(len(ids),))]
                    self.assertEqual(ids,ref[::-1])
        p=self.get('10/find/activity?page=150001')['items']+self.get('10/find/activity?page=150002')['items']
        self.assertEqual(len(set(x['activity_id'] for x in p)),40)

    def test_bad_params(self):
        paths=['find/genes?q=TP53&q=EGFR','find/go?q=%00','find/rna?page=0','find/activity?page=5000001',
            'find/drugs?q='+'G'*101,'find/go?page=3.1','find/rna?type=phase','find/genes?match=text',
            'find/activity?q=999999999999999999999','find/genes?page=-2','find/genes?page=abc','find/drugs?paeg=2',
            'targets/CHEMBL203?offset=-1','targets/CHEMBL203?offset=1.2','targets/CHEMBL203?exact=true',
            'targets/CHEMBL203?only=foo','targets/CHEMBL203?cid=ABC','targets/CHEMBL203?units='+'n'*51,
            'targets/CHEMBL203?measure=Ki&measure=IC50','compare?a=CHEMBL203&b=CHEMBL1824&measure=IC50&cid=CHEMBL939',
            'sequences?mode=bad','sequences/P00533?format=fasta&format=npz','sequences?page=0','sets?size=101',
            'sets?page=0','sets?q=x&q=y','distribution?measure=IC50&assay=CHEMBL674637&min_nm=NaN',
            'exports/protein/P00533/go?aspect=wrong','exports/protein/P00533/go?page=0&format=csv',
            'export-objects?q=%20','export-objects?q=EGFR&query=TP53','exports/target/CHEMBL203/tss?hits=2',
            'related/gene/ENSG00000146648?page=0','go-context?go=GO:0007173&branch=X','go-context?go=GO:13',
            'compound/CHEMBL939?other=0','molecule-features/CHEMBL939?model=1','activities/99999999999999999999']
        for path in paths:
            with self.subTest(path=path):self.get('10/'+path,400)
        for path in ['overview','resources','find/genes','target','sets','sequences','export-objects?q=A',
                     'exports/gene/ENSG00000146648/go','related/protein/P00533','activities/32260','go-context?go=GO:0007173']:
            self.get('98765/'+path,404)
        self.get('10/go-context?go=GO:0007173&protein=P00000',404)
        self.get('10/admin/log',404)
        self.get('admin/log',403)

    def test_all_roots_all_groups(self):
        for kind,id in [('gene','ENSG00000146648'),('protein','P00533'),('target','CHEMBL203'),
                        ('rna','ENST00000275493'),('compound','CHEMBL68920')]:
            z,m=self.post(kind,[id],list(FILES),sid=1)
            groups=self.get(f'1/related/{kind}/{id}')['groups']
            for k in GROUPS:
                with self.subTest(kind=kind,group=k):
                    page=1
                    part=groups[k]
                    rows=part['items'][:]
                    while part['more']:
                        page+=1
                        self.assertLess(page,20)
                        part=self.get(f'1/related/{kind}/{id}?group={k}&page={page}')['groups'][k]
                        rows.extend(part['items'])
                    self.assertEqual(len(rows),m['objects'][id][k])
                    if rows:
                        csvrows=self.csv(z.read(k+'.csv'))
                        self.assertEqual(len(csvrows),len(rows))
                        for expected,actual in zip(rows,csvrows):
                            self.assertEqual(actual['root_id'],id)
                            self.assertEqual(actual['snapshot_id'],'1')
                            self.assertEqual(actual['root_kind'],kind)
                            for name,v in expected.items():self.assertEqual(actual[name],'' if v is None else str(safe(v)),name)
                    else:self.assertNotIn(k+'.csv',z.namelist())
            if 'structures.jsonl' in z.namelist():
                mol=list(map(json.loads,z.read('structures.jsonl').splitlines()))
                self.assertEqual(len(mol),len(set(x['compound_id'] for x in mol)))
                for r in mol:
                    d=self.get('1/molecule-features/'+r['compound_id'])
                    self.assertEqual(d['features'][0]['on_bits'],r['on_bits'])
                    self.assertEqual(d['features'][0]['embedding'],r['embedding'])
            if 'proteins.fasta' in z.namelist():
                self.assertEqual(z.read('proteins.fasta').count(b'>'),m['objects'][id]['fasta'])
                self.assertEqual(len(z.read('esm.jsonl').splitlines()),m['objects'][id]['esm'])

    def test_export_filters_totals(self):
        for sid in [1,10]:
            for kind,id in [('gene','ENSG00000146648'),('target','CHEMBL203'),('protein','P00533')]:
                for mode in ['go','tss']:
                    path=f'{sid}/exports/{kind}/{id}/{mode}?'
                    d=self.get(path)
                    full=self.csv(self.get(path+'format=csv'))
                    exp=[]
                    last=(d['total']+19)//20
                    for page in range(1,last+2):
                        obj=self.get(path+'page='+str(page))
                        self.assertEqual(obj['total'],len(full))
                        exp.extend(obj['items'])
                    self.assertEqual(len(exp),len(full))
                    for j,x in zip(exp,full):
                        for k,v in j.items():self.assertEqual('' if v is None else str(safe(v)),x[k],k)
                    z,m=self.post(kind,[id],[mode],sid=sid)
                    batch=self.csv(z.read(mode+'.csv'))
                    self.assertEqual([{k:r[k] for k in full[0]} for r in batch],full)
        allrows=self.csv(self.get('10/exports/protein/P00533/go?format=csv'))
        bygroup=[]
        for a in ['molecular_function','biological_process','cellular_component']:
            rows=self.csv(self.get('10/exports/protein/P00533/go?format=csv&aspect='+a))
            self.assertTrue(all(x['aspect']==a for x in rows))
            bygroup+=rows
        self.assertCountEqual(allrows,bygroup)
        self.assertEqual(self.get('10/exports/protein/P00533/go?page=50')['total'],969)
        self.assertEqual(self.get('10/exports/protein/P00533/go?page=50')['items'],[])

    def test_batch_exact_limits(self):
        keys=[x[0] for x in self.db.execute('select gene_id from gene where snapshot_id=10 order by gene_id limit 51')]
        z,m=self.post('gene',keys[:50],['genes'])
        self.assertEqual(m['rows'],50)
        self.assertEqual({x['gene_id'] for x in self.csv(z.read('genes.csv'))},set(keys[:50]))
        self.post('gene',keys,['genes'],code=400)
        self.post('protein',['P00533'],['esm','esm'],code=400)
        self.post('protein',['P00533'],['fasta'],part=True,code=400)
        self.post('protein',['P00533'],['fasta'],part=0,code=400)
        self.post('protein',['P00533'],['fasta'],part=2,code=404)
        z,m=self.post('protein',['P00533','Q0SRB6','UNKNOWN'],['go'])
        self.assertEqual((m['missing'],m['empty']),(['UNKNOWN'],['Q0SRB6']))
        with patch('related_api.MAX_ROWS',969):
            z,m=self.post('protein',['P00533'],['go'])
            n=sum(x.file_size for x in z.infolist())
        for v,code in [(n,200),(n-1,413)]:
            with patch('related_api.MAX_BYTES',v):
                self.post('protein',['P00533'],['go'],code=code)
        with patch('related_api.MAX_ROWS',968):self.post('protein',['P00533'],['go'],code=413)
        with patch('related_api.TIME_BUDGET',-1):self.post('protein',['P00533'],['go'],code=503)

    def test_sequences(self):
        for acc in ['P00533','Q0SRB6']:
            d=self.get('10/sequences/'+acc)
            self.assertEqual(hashlib.sha256(d['residues'].encode()).hexdigest(),d['aa_sha256'])
            seq=''.join(self.get('10/sequences/'+acc+'?format=fasta').decode().splitlines()[1:])
            self.assertEqual(seq,d['residues'])
            z,m=self.post('protein',[acc],['fasta','esm'])
            self.assertEqual(''.join(z.read('proteins.fasta').decode().splitlines()[1:]),seq)
            e=json.loads(z.read('esm.jsonl'))
            with np.load(io.BytesIO(self.get('10/sequences/'+acc+'?format=npz')),allow_pickle=False) as npz:
                self.assertEqual(e['token_ids'],npz['token_ids'].tolist())
                self.assertEqual(e['protein_embedding'],npz['protein_embedding'].tolist())
                self.assertEqual(npz['residue_embeddings'].shape,(len(seq),320))
                self.assertEqual(e['protein_embedding'],d['protein_embedding'])

    def test_go_and_assay(self):
        d=self.get('10/go-context?go=GO:0007173&protein=P00533')
        expect={r[0] for r in self.db.execute("""SELECT DISTINCT accession FROM v_annotation WHERE snapshot_id=10
            AND go_id='GO:0007173' AND coalesce(qualifier,'') NOT LIKE 'NOT|%%'""")}
        self.assertEqual({v['accession'] for v in d['proteins']},expect)
        self.assertEqual(len(d['items']),4)
        r=self.get('10/related/protein/P00533?group=mappings')['groups']['mappings']['items']
        self.assertCountEqual([x['transcript_id'] for x in d['items']],[x['transcript_id'] for x in r])
        d=self.get('10/distribution?assay=CHEMBL674637&measure=ic50&size=100')
        self.assertEqual(d['bins'],self.get('10/activities/32260')['distribution']['bins'])
        self.assertEqual(sorted(Decimal(row['value_nm']) for row in d['items']),[Decimal(row['value_nm']) for row in d['items']])
        self.assertEqual(sum(d['bins']),22)
        self.assertEqual(len({row['activity_id'] for row in d['items']}),22)
        a=self.get('10/compare?a=CHEMBL203&b=CHEMBL1824&measure=ic50&max_nm=100')
        b=self.get('10/compare?a=CHEMBL1824&b=CHEMBL203&measure=IC50&max_nm=100')
        self.assertEqual((a['shared'],a['only_a'],a['only_b']),(b['shared'],b['only_b'],b['only_a']))
        self.assertEqual(a['total'],a['shared']+a['only_a']+a['only_b'])

if __name__=='__main__':unittest.main(verbosity=2)
