"""Browser regressions on the public, read-only paths. No login or persistent port."""
import csv,os,socket,sys,zipfile,io,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deploy.run import stack
from playwright.sync_api import sync_playwright,expect

def main():
    out=Path(os.getenv('DTR_CHECK_DIR','.local/boundaries'))
    out.mkdir(exist_ok=True,parents=True)
    with stack() as (url,_),sync_playwright() as pw:
        b=pw.chromium.launch()
        p=b.new_page(viewport={'width':1340,'height':820})
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('response',lambda r:errors.append(str((r.status,r.url))) if r.status>=500 else None)
        p.set_default_timeout(24000)
        def tab(text):p.locator('header nav').get_by_text(text,exact=True).click()
        def click(text):p.get_by_text(text,exact=True).first.click()
        def search(kind,q):
            p.get_by_label('选择资源库').select_option(kind)
            p.get_by_label('输入搜索词').fill(q)
            with p.expect_response(lambda r:'/find/'+kind+'?' in r.url and 'q='+q in r.url) as res:click('检索')
            assert res.value.ok
        def read_csv(dl):
            with dl.value.path().open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
        p.goto(url)
        cov=p.locator('.directory .coverage')
        expect(cov.locator('.status')).to_have_count(2,timeout=20000)
        for width in [320,375,390,540,680,768,820,821,900,1024,1100,1101,1280,1340,1440,1920]:
            p.set_viewport_size({'width':width,'height':820})
            cov.scroll_into_view_if_needed()
            dims=cov.evaluate("""e=>{const r=e.getBoundingClientRect();return [e.clientHeight,e.scrollHeight,
              document.documentElement.scrollWidth,innerWidth,
              [...e.querySelectorAll('button,strong,.status,.meter')].every(n=>{
                const b=n.getBoundingClientRect();return b.height>0 && b.top>=r.top-1 && b.bottom<=r.bottom+1 &&
                b.left>=r.left-1 && b.right<=r.right+1})]}""")
            print(width,dims)
            assert dims[0]>=dims[1]-1 and dims[2]<=dims[3] and dims[4],(width,dims)
            if width in (390,1340):
                cov.screenshot(path=out/f'mapping-{width}.png')
                p.screenshot(path=out/f'home-{width}.png')
        expect(cov).to_contain_text('已核对 24,467 条版本差异')
        click('浏览已关联 RNA →')
        table=p.locator('article.tablePanel tbody')
        expect(table.locator('tr')).to_have_count(20)
        with p.expect_download() as dl:click('导出本页')
        rna=read_csv(dl)
        assert len(rna)==20 and all(x['accessions'] for x in rna)
        print('PASS mapping block on 16 widths, linked RNA filter, page CSV')
        search('go','A2AJ88-1')
        expect(table).to_contain_text('A2AJ88-1')
        search('go','F8W4B7')
        expect(table).to_contain_text('F8W4B7')
        expect(table).to_contain_text('QuickGO')
        search('rna','ENST00000420316.7')
        expect(p.locator('.linked h2')).to_contain_text('ENST00000420316')
        p.locator('.relationTabs button').filter(has_text='RNA 与蛋白映射').first.click()
        expect(p.locator('.linked tbody')).to_contain_text('RNA 已变，蛋白一致')
        print('PASS isoform, extra component and version-checked RNA mapping')
        search('targets','EGFR')
        expect(table.locator('tr')).to_have_count(18)
        p.get_by_label('名称模糊检索').check()
        expect(table.locator('tr')).to_have_count(20)
        p.get_by_label('名称模糊检索').uncheck()
        expect(table.locator('tr')).to_have_count(18)
        search('rna','ENST00000275493.999')
        p.get_by_text('当前快照没有匹配的编号与版本',exact=False).wait_for()
        expect(p.locator('.linked')).to_have_count(0)
        expect(p.get_by_text('导出本页',exact=True)).to_be_disabled()
        search('rna','ENST00000275493.7')
        expect(table.locator('tr')).to_have_count(1)
        click('按对象下载')
        expect(p.get_by_label('批量编号')).to_have_value('ENST00000275493')
        with p.expect_download() as dl:click('下载所选数据 ZIP')
        with zipfile.ZipFile(dl.value.path()) as z:
            manifest=json.loads(z.read('manifest.json'))
            assert manifest['kind']=='rna' and manifest['objects']['ENST00000275493']['rna']==1
        print('PASS exact, broader search, version mismatch and direct RNA batch')
        # Simulate an interrupted archive job without waiting for a real timeout.
        downloads=[]
        p.on('download',lambda d:downloads.append(d.suggested_filename))
        expected=str((503,url+'/api/v1/10/batch'))
        p.route('**/api/v1/10/batch',lambda route:route.fulfill(status=503,json={'error':'打包耗时过长。'}),times=1)
        click('下载所选数据 ZIP')
        expect(p.locator('.batch [role="status"]')).to_contain_text('按份下载')
        assert expected in errors and not downloads,(errors,downloads)
        errors.remove(expected)
        print('PASS simulated timeout shows split option and no download')
        click('EGFR 靶点 · GO')
        p.get_by_text('969 行 · 每页预览',exact=False).wait_for()
        expect(p.locator('.exportHub tbody')).to_contain_text('ECO:')
        expect(p.locator('.exportHub tbody')).to_contain_text('QuickGO')
        p.screenshot(path=out/'GOA-preview.png')
        p.get_by_label('下载对象').fill('TP53')
        expect(p.get_by_text('下载全部匹配行 CSV',exact=True)).to_have_count(0)
        tab('活性测定')
        search('activity','32260')
        expect(table.locator('tr')).to_have_count(1)
        with p.expect_download() as dl:click('导出本页')
        a=read_csv(dl)
        assert len(a)==1 and a[0]['standard_relation']=='=' and a[0]['activity_id']=='32260'
        tab('蛋白序列')
        p.locator('.examples').get_by_text('P00533',exact=True).click()
        tr=table.locator('tr').filter(has_text='P00533').first
        tr.get_by_text('FASTA ↓',exact=True).wait_for()
        downloads.clear()
        p.route('**/api/v1/10/sequences/P00533?format=fasta',
                lambda route:route.fulfill(status=404,json={'error':'该序列已不可用'}),times=1)
        tr.get_by_text('FASTA ↓',exact=True).click()
        expect(tr.get_by_role('alert')).to_contain_text('该序列已不可用')
        assert not downloads
        with p.expect_download() as dl:tr.get_by_text('FASTA ↓',exact=True).click()
        assert dl.value.path().read_bytes().startswith(b'>P00533 ')
        tr.get_by_text('P00533',exact=True).click()
        downloads.clear()
        p.route('**/api/v1/10/sequences/P00533?format=npz',
                lambda route:route.fulfill(status=200,content_type='application/octet-stream',body='wrong'),times=1)
        click('下载 ESM-2 · NPZ')
        expect(p.locator('.seqPanel [role="alert"]')).to_contain_text('未收到对应的序列文件')
        assert not downloads
        print('PASS simulated missing FASTA, successful retry and invalid NPZ rejection')
        tab('统计比较')
        p.locator('.comparisonBar').wait_for()
        assert p.locator('.comparisonBar').evaluate("e=>e.clientHeight")==9
        tab('资源首页')
        p.get_by_label('选择数据快照').select_option('1')
        p.get_by_text('教学样例 · 25 条测定').wait_for()
        expect(cov).to_contain_text('版本一致 1')
        expect(cov).to_contain_text('版本差异 3')
        ids=['P00533']+[f'UNKNOWN{i:073}' for i in range(49)]
        def post(keys):
            return p.request.post(url+'/api/v1/10/batch',data={'kind':'protein','ids':keys,'groups':['fasta']},
                headers={'X-DTR':'1','Origin':url})
        rsp=post(ids)
        assert rsp.status==200,rsp.status
        assert rsp.headers['x-missing-ids'].split(',')==ids[1:]
        with zipfile.ZipFile(io.BytesIO(rsp.body())) as z:
            assert z.testzip() is None and json.loads(z.read('manifest.json'))['missing']==ids[1:]
        assert post(ids+['P04637']).status==400
        print('PASS nginx: 49 missing IDs of 80 characters, valid ZIP and 51-ID rejection')
        assert not errors,errors
        print('PASS stale preview cleared, CSV relation preserved, comparison bar and snapshot switch')
        b.close()
    with socket.socket() as s:assert s.connect_ex(('127.0.0.1',int(url.rsplit(':',1)[1])))!=0
    print('PASS temporary port closed')
if __name__=='__main__':main()
