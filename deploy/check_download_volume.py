"""Read-only cross-check of complete real exports, every part, and independent base rows."""
import csv,io,sys,json,time,zipfile,hashlib,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import psycopg
from server import app,options
from import_molecules import KEY

def main():
    client=app.test_client()
    sid=10
    gene='ENSG00000146648'
    def get(group,part=None,code=200):
        body=dict(kind='gene',ids=[gene],groups=[group])
        if part:body['part']=part
        started=time.monotonic()
        r=client.post('/api/v1/10/batch',json=body,headers={'X-DTR':'1'})
        if part is None:print('whole',group,r.status_code,'seconds',round(time.monotonic()-started,3),flush=True)
        assert r.status_code==code,(group,part,r.status_code,r.json if r.is_json else 'unexpected attachment')
        if code!=200:return
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            assert z.testzip() is None
            m=json.loads(z.read('manifest.json'))
            assert m['snapshot_id']==sid and m['requested']==[gene] and not m['missing']
            if group=='structures':data=z.read('structures.jsonl').splitlines()
            else:data=list(csv.DictReader(io.StringIO(z.read(group+'.csv').decode('utf-8-sig'))))
            n=len(data)
            assert n==int(r.headers['X-Row-Count'])==m['rows']==m['objects'][gene][group]
            assert sum(i.file_size for i in z.infolist())<=64*1024*1024
            if part:
                assert m['part']==part and m['more']==(r.headers['X-Has-More']=='1')
            return data,m
    with psycopg.connect(**options()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute('set search_path=drugtarget,pg_catalog')
        tg=[r[0] for r in db.execute("""SELECT DISTINCT tc.chembl_id FROM transcript t
            JOIN protein_transcript_map m USING(snapshot_id,transcript_id)
            JOIN isoform i USING(snapshot_id,isoform_id)
            JOIN component c USING(snapshot_id,accession)
            JOIN target_component tc USING(snapshot_id,chembl_component_id)
            WHERE t.snapshot_id=10 AND t.gene_id=%s AND m.ref_gene_id=t.gene_id AND c.component_type='PROTEIN'""",(gene,))]
        assert len(tg)==16
        measurements=db.execute("""select compound_id,target_id,activity_id from assay s join lateral (
            select compound_id,activity_id from activity where snapshot_id=s.snapshot_id and assay_id=s.assay_id offset 0) a on true
            where snapshot_id=10 and target_id=any(%s) order by target_id,assay_id,activity_id""",(tg,)).fetchall()
        mechanism=db.execute('select compound_id,target_id from mechanism where snapshot_id=10 and target_id=any(%s)',(tg,)).fetchall()
        from collections import Counter
        a=Counter((cid,tid) for cid,tid,_ in measurements)
        b=Counter(mechanism)
        expected=set(a)|set(b)
        assert len(expected)==19743
        print('SQL targets, activity, distinct pairs, compounds:',len(tg),len(measurements),len(expected),len(set(cid for cid,_ in expected)),flush=True)
        for group in ('structures','activity','compounds'):
            if group=='activity':
                assert len(measurements)>50000
                get(group,code=413)
                whole=[str(x[2]) for x in measurements]
            else:
                whole,_=get(group)
            if group=='compounds':
                assert len(whole)==len(expected)
                assert {(x['compound_id'],x['target_id']) for x in whole}==expected
                assert all((int(x['measurements']),int(x['mechanisms']))==(a[(x['compound_id'],x['target_id'])],b[(x['compound_id'],x['target_id'])]) for x in whole)
            if group=='structures':
                keys=sorted({cid for cid,_ in expected})
                assert len(keys)==len(whole)==19530
                sql="""select id,canonical_smiles,f.fingerprint,f.embedding from unnest(%s::text[]) t(id)
                    join lateral (select compound_id,canonical_smiles from compound where snapshot_id=10 and compound_id=t.id offset 0) c on true
                    left join lateral (select fingerprint,embedding from v_molecule_feature where snapshot_id=10 and compound_id=c.compound_id and model_key=%s offset 0) f on true
                    order by id"""
                for start in range(0,len(keys),250):
                    result=db.execute(sql,(keys[start:start+250],KEY.hex())).fetchall()
                    assert len(result)==len(keys[start:start+250])
                    for i,(cid,smi,fp,embedding) in enumerate(result,start):
                        x=json.loads(whole[i])
                        assert x['root_id']==gene and x['snapshot_id']==sid and x['compound_id']==keys[i]==cid and x['canonical_smiles']==smi
                        if fp is not None:
                            assert sum(1<<bit for bit in x['on_bits'])==int.from_bytes(fp,'little')
                            assert struct.pack('<64f',*x['embedding'])==embedding
                        else:assert x['on_bits'] is None and x['embedding'] is None
            print(group,'verified reference',len(whole),flush=True)
            last=(len(whole)+999)//1000
            for part in range(1,last+1):
                data,m=get(group,part)
                assert m['more']==(part<last)
                if group=='activity':data=[x['activity_id'] for x in data]
                assert data==whole[(part-1)*1000:part*1000],(part,group)
                if part==1 or part%10==0 or part==last:print(group,part,len(data),m['more'],flush=True)
            get(group,last+1,404)
            print('PASS',group,'all parts, order, final page, beyond end',flush=True)
if __name__=='__main__':main()
