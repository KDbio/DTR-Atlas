"""Full-catalog browser check. The temporary web port closes even on failure."""
from pathlib import Path
import sys,os,socket,json,zipfile,csv,io
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deploy.run import stack
from playwright.sync_api import sync_playwright,expect
def run():
    out=Path(os.environ.get('DTR_CHECK_DIR',ROOT/'.local/related'))
    out.mkdir(exist_ok=True,parents=True)
    with stack() as (url,_),sync_playwright() as pw:
        b=pw.chromium.launch()
        p=b.new_page(viewport={'width':1440,'height':990})
        p.set_default_timeout(18000)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('response',lambda r:errors.append(str((r.url,r.status))) if r.status>=500 else None)
        def click(t):p.get_by_text(t,exact=True).first.click()
        def search(k,t):
            p.get_by_label('选择资源库').select_option(k)
            p.get_by_label('输入搜索词').fill(t)
            with p.expect_response(lambda r:'/find/'+k+'?' in r.url and 'q='+t in r.url):click('检索')
            p.locator('article.tablePanel tbody tr').first.wait_for()
        def ready():
            p.locator('.linked tbody tr').first.wait_for()
            expect(p.locator('.relationTabs button')).to_have_count(10)
            expect(p.locator('.relationTabs')).not_to_contain_text('…',timeout=22000)
            assert '!' not in p.locator('.relationTabs').inner_text()
        def group(t):
            p.locator('.relationTabs button').filter(has_text=t).first.click()
        try:
            p.goto(url)
            p.get_by_text("当前快照记录数").wait_for()
            search('genes','EGFR')
            expect(p.locator('article.tablePanel tbody tr')).to_have_count(3)
            p.locator('.relatedJump').first.click()
            ready()
            expect(p.locator('.linked')).to_contain_text('ENST00000275493')
            p.evaluate("window.scrollTo(0,0)")
            p.screenshot(path=out/'基因关联.png')
            p.locator('.linked').get_by_text('下一页',exact=True).click()
            expect(p.locator('.linked .pager')).to_contain_text('第 2 页')
            group('蛋白质')
            p.locator('.linked').get_by_text('P00533',exact=True).first.click()
            expect(p.locator('.linked h2')).to_contain_text('P00533')
            ready()
            group('化合物')
            p.locator('.linked tbody tr').first.wait_for()
            print('PASS gene → RNA page 2, protein → compounds')
            search('rna','ENST00000275493')
            expect(p.locator('.linked h2')).to_contain_text('ENST00000275493')
            ready()
            expect(p.locator('.linked')).to_contain_text('ENSG00000146648')
            search('drugs','CHEMBL939')
            expect(p.locator('.linked h2')).to_contain_text('CHEMBL939')
            ready()
            expect(p.locator('.linked tbody')).to_contain_text('CHEMBL203')
            p.get_by_label('选择 CHEMBL939',exact=True).check()
            search('drugs','CHEMBL68920')
            p.get_by_label('选择 CHEMBL68920',exact=True).check()
            click('批量下载 (2)')
            expect(p.get_by_label('批量编号')).to_have_value('CHEMBL939\nCHEMBL68920')
            p.screenshot(path=out/'批量下载.png')
            with p.expect_download() as dl:click('下载所选数据 ZIP')
            with zipfile.ZipFile(dl.value.path()) as z:
                assert z.testzip() is None
                manifest=json.loads(z.read('manifest.json'))
                assert len(manifest['objects'])==2
                items=[json.loads(line) for line in z.read('structures.jsonl').splitlines()]
                assert all(len(v['embedding'])==64 for v in items)
                assert {v['root_id'] for v in items}=={'CHEMBL939','CHEMBL68920'}
                assert any(r['target_id']=='CHEMBL203' for r in csv.DictReader(io.StringIO(z.read('targets.csv').decode('utf-8-sig'))))
            dl.value.save_as(out/'两种化合物示例.zip')
            print('PASS RNA → gene, compound → targets, cross-search selection and ZIP contents')
            p.get_by_label('批量对象类型').select_option('gene')
            p.get_by_label('批量编号').fill('ENSG00000146648')
            for name in ('基因','RNA 转录本','蛋白质','GO 注释'):
                p.locator('.fileGrid').get_by_text(name,exact=True).locator('input').uncheck()
            p.locator('.fileGrid').get_by_text('化合物',exact=True).locator('input').check()
            p.get_by_label('按份下载').check()
            p.get_by_label('份号').fill('19')
            for part,count in [(19,1000),(20,743)]:
                with p.expect_download() as dl:click('下载所选数据 ZIP')
                with zipfile.ZipFile(dl.value.path()) as z:
                    m=json.loads(z.read('manifest.json'))
                    assert (m['part'],m['more'],m['rows'])==(part,part==19,count)
                if part==19:click('选中下一份')
            expect(p.locator('.batch [role=status]')).to_contain_text('已到末尾')
            p.screenshot(path=out/'按份下载.png')
            print('PASS EGFR compound pairs part 19 and last part 20, ZIP sizes and end status')
            p.set_viewport_size({'width':390,'height':844})
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.goto(url+'/proteins')
            search('proteins','P00533')
            ready()
            p.locator('.linked').scroll_into_view_if_needed()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.screenshot(path=out/'关联移动端.png')
            assert not errors,errors
        except Exception:
            print('Errors',errors,p.locator('body').inner_text()[:750])
            p.screenshot(path=out/'诊断.png')
            raise
        b.close()
    with socket.socket() as s:
        assert s.connect_ex(('127.0.0.1',int(url.rsplit(':',1)[1])))!=0
    print('PASS mobile, no page errors, temporary web port closed')
if __name__=='__main__':run()
