"""End-to-end validation of protein sequence downloads and provenance."""
import sys,hashlib,io,json,socket,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import psycopg
from local_db import DISK,connection_options
from deploy.run import stack
from playwright.sync_api import sync_playwright
from import_sequence import KEY

def check_npz(content,acc,seq,vocab):
    with np.load(io.BytesIO(content),allow_pickle=False) as z:
        ids=z['token_ids'];mat=z['residue_embeddings']
        assert z['sequence'].item()==seq and z['accession'].item()==acc
        assert mat.shape==(len(seq),320) and z['protein_embedding'].shape==(320,)
        assert np.isfinite(mat).all()
        assert ''.join(vocab[k] for k in ids)==seq
        np.testing.assert_allclose(z['protein_embedding'],mat.mean(axis=0,dtype='float32'),rtol=1e-5,atol=1e-6)
        print('PASS NPZ',acc,mat.shape,'sequence, tokens, residue matrix, mean',flush=True)

def main():
    with psycopg.connect(**connection_options(),options='-c search_path=drugtarget,pg_catalog -c default_transaction_read_only=on') as c:
        vocab=c.execute('SELECT vocabulary FROM esm_model WHERE model_key=%s',(KEY,)).fetchone()[0]
        result=c.execute("""SELECT snapshot_id,count(*),count(distinct aa_sha256),count(f.token_ids)
         FROM component_sequence JOIN aa_sequence USING(aa_sha256)
         LEFT JOIN esm_feature f USING(aa_sha256) GROUP BY 1 ORDER BY 1""").fetchall()
        print('snapshot, component, unique, encoded',result)
        assert (10,12325,12216,12325) in result and (1,14,14,14) in result
        with c.cursor(name='check_tokens') as cur:
            cur.execute("""SELECT residues,token_ids,octet_length(residue_f16),embedding_dim,aa_sha256
                        FROM esm_feature JOIN esm_model USING(model_key) JOIN aa_sequence USING(aa_sha256) WHERE model_key=%s""",(KEY,))
            total=0
            for n,(seq,ids,size,mean,h) in enumerate(cur,1):
                assert ''.join(vocab[i] for i in ids)==seq and size==len(seq)*640 and mean==320
                assert hashlib.sha256(seq.encode()).hexdigest()==h
                total+=len(seq)
            assert n==12216
            print('PASS token roundtrip and embedding shapes',n,total)
        seqs=dict(c.execute("""SELECT accession,residues FROM component_sequence JOIN aa_sequence USING(aa_sha256)
         JOIN component USING(snapshot_id,chembl_component_id) WHERE snapshot_id=10 AND accession in ('P00533','Q8WZ42')""").fetchall())
    with stack() as (url,_),sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(viewport={'width':1440,'height':950})
        page.set_default_timeout(18000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url+'/sequences')
        page.locator('tbody tr').first.wait_for()
        page.locator('.examples').get_by_text('P00533').click()
        page.locator('tbody button').get_by_text('P00533',exact=True).first.click()
        page.locator('.seqPanel').get_by_text('Token ID',exact=True).wait_for()
        page.screenshot(path=DISK/'蛋白序列与ESM2.png',full_page=True)
        for label in ['下载 FASTA','下载 ESM-2 · NPZ']:
            with page.expect_download() as dl:
                page.get_by_text(label,exact=True).click()
            data=dl.value.path().read_bytes()
            if label=='下载 FASTA':
                lines=data.decode().splitlines()
                assert lines[0].startswith('>P00533 ') and ''.join(lines[1:])==seqs['P00533']
                print('PASS FASTA P00533',len(seqs['P00533']))
            else:check_npz(data,'P00533',seqs['P00533'],vocab)
        page.get_by_text('Token ID',exact=True).click()
        assert len(page.locator('.seqScroll').locator('code').all())==61
        page.get_by_text('蛋白向量',exact=True).click()
        assert page.locator('.seqScroll code').count()==40
        page.set_viewport_size({'width':390,'height':920})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({'width':1440,'height':950})
        page.goto(url+'/targets')
        page.locator('.examples').get_by_text('CHEMBL203').click()
        page.locator('tbody tr').filter(has_text='CHEMBL203').first.locator('button').first.click()
        page.locator('.subnav').get_by_text('蛋白序列').click()
        page.locator('.seqPanel h2').get_by_text('P00533',exact=False).first.wait_for()
        base=url+'/api/v1/10/'
        def get(path):
            with urllib.request.urlopen(base+path,timeout=25) as r:return r.read()
        check_npz(get('sequences/Q8WZ42?format=npz'),'Q8WZ42',seqs['Q8WZ42'],vocab)
        assert any(len(l['source_ids'])>1 for l in json.loads(get('compound/CHEMBL1735'))['links'])
        assert all(r['shared']>1 for r in json.loads(get('sequences?mode=shared'))['items'])
        assert page.request.get(base+'sequences/UNKNOWN').status==404
        assert page.request.get(base+'sequences/P00533?format=bad').status==400
        assert not errors,errors
        browser.close()
    with socket.socket() as s:assert s.connect_ex(('127.0.0.1',int(url.split(':')[-1])))!=0
    print('PASS display, mobile, target, merged mechanisms, errors, shutdown')
if __name__=='__main__':main()
