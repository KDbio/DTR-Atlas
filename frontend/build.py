"""Build the React client locally or verify and use the packaged offline bundle."""
from pathlib import Path
import argparse,hashlib,json,subprocess,tempfile

HERE=Path(__file__).resolve().parent
SRC=HERE/'src'
OUT=HERE/'dist'
RELEASE=HERE/'release'
COMPILER=HERE/'node_modules/@esbuild/linux-x64/bin/esbuild'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def inputs():
    return {p.name:digest(p.read_bytes()) for p in sorted(SRC.iterdir()) if p.suffix in ('.js','.jsx','.mjs')} | {
        'package-lock.json':digest((HERE/'package-lock.json').read_bytes())}

def atomic(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)

def build(compile_js=False):
    hashes=inputs()
    if compile_js or COMPILER.is_file():
        if not COMPILER.is_file():
            raise SystemExit("请在 frontend 目录执行 npm ci --ignore-scripts")
        bundle=subprocess.check_output([COMPILER,'src/main.jsx','--bundle','--minify','--target=es2020',
            '--legal-comments=inline','--define:process.env.NODE_ENV="production"'],cwd=HERE)
        if compile_js:
            atomic(RELEASE/'app.js',bundle)
            atomic(RELEASE/'checksums.json',json.dumps(dict(inputs=hashes,output=digest(bundle)),indent=2).encode())
            notices=[]
            for package in ['react','react-dom','scheduler']:
                notices.append(package+'\n'+(HERE/'node_modules'/package/'LICENSE').read_text())
            atomic(RELEASE/'LICENSES.txt','\n'.join(notices).encode())
    else:
        expected=json.loads((RELEASE/'checksums.json').read_text())
        bundle=(RELEASE/'app.js').read_bytes()
        if expected!=dict(inputs=hashes,output=digest(bundle)):
            raise SystemExit('React 源码与离线包不同。请在 frontend 目录执行 npm ci --ignore-scripts 和 npm run build。')
    files={'app.js':bundle,'style.css':(SRC/'style.css').read_bytes() + b'\n' + (SRC/'compare.css').read_bytes()}
    html=(SRC/'index.html').read_text()
    for name,contents in files.items():
        url='/web/'+name
        html=html.replace(url+'"',url+'?v='+digest(contents)[:12]+'"')
    files['index.html']=html.encode()
    for name,data in files.items():
        atomic(OUT/name,data)
    atomic(OUT/'manifest.json',json.dumps({name:digest(data) for name,data in files.items()},indent=2).encode())

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--compile',action='store_true')
    build(parser.parse_args().compile)
