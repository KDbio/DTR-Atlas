"""Compile the practice component in memory and test it in a browser without opening a port."""
from pathlib import Path
import subprocess
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
FRONT=ROOT/'frontend'
compiler=FRONT/'node_modules/@esbuild/linux-x64/bin/esbuild'
if not compiler.exists():
    raise SystemExit('请先在 frontend 目录执行 npm ci --ignore-scripts')
exercise=Path(__file__).with_name('react_download_todo.jsx').read_text()
harness="""
import {createRoot} from 'react-dom/client'
const root=createRoot(document.getElementById('app'))
window.trial=(preview)=>root.render(<DownloadPractice preview={preview} onDownload={url=>window.output=url}/>)
window.trial({total:85,limit:20000})
"""
js=subprocess.check_output([compiler,'--bundle','--loader=jsx','--define:process.env.NODE_ENV="production"'],
    cwd=FRONT,input=(exercise+harness).encode()).decode()
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    page=browser.new_page()
    page.set_content('<div id="app"></div>')
    page.add_script_tag(content=js)
    select=page.locator('select')
    button=page.locator('button')
    select.select_option('molecular_function')
    page.evaluate('()=>new Promise(requestAnimationFrame)')
    r1=select.input_value()=='molecular_function'
    r2=button.is_enabled()
    if r2:button.click()
    r3=page.evaluate('window.output')=='/api/v1/10/exports/gene/ENSG00000146648/go?aspect=molecular_function&format=csv'
    for sample in [None,{'total':0,'limit':20000},{'total':20001,'limit':20000},{'total':1,'limit':2,'overflow':True}]:
        page.evaluate('(sample)=>{window.trial(sample);return new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))}',sample)
        r2=r2 and button.is_disabled()
    for i,ok in enumerate([r1,r2,r3],1):
        print('R'+str(i),'通过' if ok else '待填写或检查')
    browser.close()
