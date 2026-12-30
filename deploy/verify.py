"""End-to-end smoke test of the actual nginx entry, Gunicorn, React and DB. Writes use a disposable DB."""
import csv,io,secrets,socket,json,time,contextlib,urllib.request,urllib.error,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from deploy.run import stack
from playwright.sync_api import sync_playwright
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate
from test_db import disposable
from build_db import migrate,sample
from server import grant_web
from werkzeug.security import generate_password_hash
spec=json.loads((ROOT/'docs/openapi.json').read_text())
def check(url,path,code=200,method='get'):
    d=spec['paths'][path][method]['responses'][str(code)]['content']['application/json']['schema']
    try:r=urllib.request.urlopen(url,timeout=15)
    except urllib.error.HTTPError as e:r=e
    assert r.status==code and 'application/json' in r.headers['Content-Type'],(url,r.status)
    data=json.load(r)
    Draft202012Validator({**d,'components':spec['components']}).validate(data)
    return data

def closed(url):
    with socket.socket() as s:
        assert s.connect_ex(('127.0.0.1',int(url.rsplit(':',1)[1])))!=0
def main():
    validate(spec)
    with stack() as (url,procs):
        assert json.load(urllib.request.urlopen(url+'/openapi.json'))==spec
        base=url+'/api/v1'
        for suffix,pattern in [('health','health'),('session','session'),('snapshots','snapshots'),('10/resources','{sid}/resources'),('1/overview','{sid}/overview'),('10/overview','{sid}/overview'),
             ('10/activities/32260','{sid}/activities/{aid}'),('10/targets/CHEMBL203','{sid}/targets/{tid}'),
             ('10/targets/CHEMBL203?only=activities&exact=1&measure=IC50','{sid}/targets/{tid}'),
             ('10/protein/P00533','{sid}/protein/{accession}'),('10/compound/CHEMBL939','{sid}/compound/{cid}'),
             ('10/related/gene/ENSG00000146648','{sid}/related/{kind}/{oid}'),
             ('10/related/compound/CHEMBL939','{sid}/related/{kind}/{oid}'),
             ('10/export-objects?q=EGFR','{sid}/export-objects'),
             ('10/go-context?go=GO:1900087&protein=P00533&branch=compounds','{sid}/go-context'),
             ('10/molecule-features/CHEMBL939','{sid}/molecule-features/{cid}'),
             ('10/exports/gene/ENSG00000141510/tss?hits=1','{sid}/exports/{kind}/{oid}/{mode}'),
             ('10/exports/target/CHEMBL203/go','{sid}/exports/{kind}/{oid}/{mode}')]:
            check(base+'/'+suffix,'/'+pattern)
        for k in ['targets','activity','go','rna','drugs','genes','proteins']:check(base+'/10/find/'+k,'/{sid}/find/{kind}')
        check(base+'/admin/log','/admin/log',403)
        check(base+'/10/activities/0','/{sid}/activities/{aid}',404)
        check(base+'/10/exports/gene/ENSG00000141510/tss?hits=2','/{sid}/exports/{kind}/{oid}/{mode}',400)
        with sync_playwright() as pw:
            b=pw.chromium.launch()
            p=b.new_page();p.set_default_timeout(12000)
            errors=[];p.on('pageerror',lambda exc:errors.append(str(exc)))
            p.goto(url+'/exports');p.reload()
            p.get_by_text('人 TP53 · TSS',exact=True).click()
            p.locator('.exportHub input[type=checkbox]').check()
            p.get_by_text('383 行',exact=False).first.wait_for()
            with p.expect_download() as info:p.get_by_text('下载全部匹配行 CSV').click()
            assert len(list(csv.DictReader(info.value.path().open(encoding='utf-8-sig'))))==383
            assert not errors,errors
            b.close()
        print('PASS full catalog + OpenAPI, SPA refresh, TSS CSV 383 rows, 400/403/404')
    closed(url)
    with disposable() as c:
        migrate(c);sid=sample(c);grant_web(c)
        pwtext=secrets.token_urlsafe(22)
        for role in ('curator','reader'):
            c.execute("INSERT INTO app_user VALUES (%s,%s)",(role,role))
            c.execute("INSERT INTO credential VALUES (%s,%s)",(role,generate_password_hash(pwtext)))
        c.commit()
        with stack(c.info.dbname) as (url,processes):
            with sync_playwright() as pw:
                b=pw.chromium.launch()
                p=b.new_page();p.set_default_timeout(9000)
                p.goto(url+'/targets')
                p.locator('tbody tr').first.wait_for()
                def login(name):
                    p.locator('.profile button').click()
                    p.locator('dialog input').first.fill(name)
                    p.locator('dialog input').last.fill(pwtext)
                    p.locator('dialog .primary').click()
                    p.locator('dialog').wait_for(state='hidden')
                def response_schema(r,path,method,code=200):
                    assert r.status==code,(path,r.status)
                    data=spec['paths'][path][method]['responses'][str(code)]['content']['application/json']['schema']
                    Draft202012Validator({**data,'components':spec['components']}).validate(r.json())
                hdr={'X-DTR':'1','Origin':url}
                endpoint=url+f'/api/v1/admin/{sid}/sets'
                login('reader')
                response_schema(p.request.post(endpoint,data={},headers=hdr),'/admin/{sid}/sets','post',403)
                p.locator('.profile button').click()
                p.get_by_text('已退出登录',exact=False).first.wait_for()
                login('curator')
                p.locator('tbody tr').filter(has_text='CHEMBL203').first.locator('button').first.click()
                p.get_by_text('新建候选集合',exact=True).first.click()
                p.locator('dialog input').first.fill('课堂核对')
                p.locator('dialog select').select_option('IC50')
                p.locator('dialog input').last.fill('检查来源')
                with p.expect_response(endpoint) as created:p.locator('dialog .primary').click()
                response_schema(created.value,'/admin/{sid}/sets','post')
                p.get_by_text('编辑理由',exact=True).first.click()
                p.locator('dialog input').first.fill('重新检查证据')
                with p.expect_response(lambda r:r.request.method=='PATCH') as edited:p.locator('dialog .primary').click()
                response_schema(edited.value,'/admin/sets/{key}','patch')
                p.get_by_text('重新检查证据',exact=True).first.wait_for()
                r=p.request.get(url+f'/api/v1/{sid}/sets')
                response_schema(r,'/{sid}/sets','get')
                assert len(r.json()["items"])==4
                stale=dict(version=1,compound=r.json()['items'][0]['compound_id'],reason='冲突')
                response_schema(p.request.patch(edited.value.url,data=stale,headers=hdr),'/admin/sets/{key}','patch',409)
                p.get_by_label('每页条数').select_option('2')
                p.locator('tbody tr').nth(1).wait_for()
                p.get_by_text('下一页',exact=True).click()
                p.get_by_text('第 2 页',exact=False).wait_for()
                assert p.locator('tbody tr').count()==2
                report=ROOT/'report/images'
                report.mkdir(parents=True,exist_ok=True)
                p.locator('.evidence').screenshot(path=report/'members.png')
                with p.expect_download() as csvfile:p.get_by_text('导出候选证据',exact=True).click()
                members=list(csv.DictReader(csvfile.value.path().open(encoding='utf-8-sig')))
                assert len({x['compound_id'] for x in members})==4
                out=ROOT/'docs/P05'
                out.mkdir(exist_ok=True)
                for row in members:row['request_key']='demo-key'
                with (out/'候选证据示例.csv').open('w',encoding='utf-8-sig',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=members[0].keys());w.writeheader();w.writerows(members)
                print('PASS page 2: 2 members, CSV: 4 compounds and',len(members),'activities')
                assert any(x['activity_id']=='32260' for x in members)
                response_schema(p.request.get(url+'/api/v1/admin/log'),'/admin/log','get')
                assert c.execute("select count(*) from drugtarget.audit_log").fetchone()[0]==2
                print('PASS reader 403, curator create/edit, stale 409, audit 2, candidate CSV')
                b.close()
        closed(url)
    print('PASS temporary ports closed')
if __name__=='__main__':main()
