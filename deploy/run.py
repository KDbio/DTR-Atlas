"""Launch only the project services. No privileged port, no global configuration or daemon."""
import argparse,contextlib,os,signal,socket,subprocess,sys,tempfile,time,urllib.request,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import local_db
from frontend.build import build

def pick_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]

def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill();proc.wait()

def wait_until(check,processes):
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        if any(p.poll() is not None for p in processes):break
        try:
            if check():return
        except (OSError,ValueError):pass
        time.sleep(.1)
    raise RuntimeError('服务未就绪。请检查 .local/deploy-logs 下的日志。')

def start(**kwargs):
    # The launcher is single threaded. Linux also closes the service if this parent disappears.
    import ctypes
    libc=ctypes.CDLL(None,use_errno=True)
    parent=os.getpid()
    def die_with_launcher():
        if libc.prctl(1,signal.SIGTERM,0,0,0)!=0 or os.getppid()!=parent:os._exit(1)
    return subprocess.Popen(cwd=ROOT,start_new_session=True,preexec_fn=die_with_launcher,**kwargs)

@contextlib.contextmanager
def stack(isolated=None,api_only=False):
    local_db.check_data_location()
    local_db.start()
    if not api_only:build()
    nginx=shutil.which('nginx') or '/usr/sbin/nginx'
    base=ROOT/'.local'/'deploy-logs'
    base.parent.mkdir(mode=0o700,exist_ok=True)
    base.mkdir(mode=0o700,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='dtr-',dir='/tmp') as tmp,contextlib.ExitStack() as cleanup:
        run=Path(tmp)
        for f in ['access.log','nginx-error.log','gunicorn.log']:
            (run/f).symlink_to(base/f)
        env=os.environ.copy()
        env.pop("DTR_ISOLATED_TEST_DATABASE",None)
        if isolated:env['DTR_ISOLATED_TEST_DATABASE']=isolated
        sock=run/'api.sock'
        gun=start(args=[sys.executable,'-m','gunicorn','--no-control-socket','--workers','1','--threads','4','--timeout','45',
                  '--bind','unix:'+str(sock),'--umask','0077','--error-logfile',str(run/'gunicorn.log'),
                  'backend.wsgi:application'],env=env)
        cleanup.callback(stop,gun)
        wait_until(sock.exists,[gun])
        if api_only:
            from http.client import HTTPResponse
            def api_ready():
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(1)
                    client.connect(str(sock))
                    client.sendall(b"GET /api/v1/health HTTP/1.0\r\nHost: localhost\r\n\r\n")
                    with HTTPResponse(client) as response:
                        response.begin()
                        return response.status==200 and json.load(response).get("status")=="ok"
            wait_until(api_ready,[gun])
            yield str(sock),[gun]
            return
        port=pick_port()
        config=(ROOT/'deploy/nginx.conf.in').read_text()
        for name,value in dict(RUN=run,DIST=ROOT/'frontend/dist',PORT=port,SPEC=ROOT/'docs/openapi.json').items():
            config=config.replace('@'+name+'@',str(value))
        (run/'nginx.conf').write_text(config)
        command=[nginx,'-e',str(run/'nginx-error.log'),'-p',str(run)+'/', '-c',str(run/'nginx.conf')]
        subprocess.run(command+['-t'],check=True)
        web=start(args=command)
        cleanup.callback(stop,web)
        origin='http://127.0.0.1:'+str(port)
        http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def healthy():
            with http.open(origin+'/api/v1/health',timeout=1) as r:
                return json.load(r).get('status')=='ok'
        wait_until(healthy,[web,gun])
        yield origin,[web,gun]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--minutes',default=30,type=int,choices=range(1,121),metavar='1-120')
    ap.add_argument('--api-only',action='store_true')
    args=ap.parse_args()
    done=False
    def finish(*_):
        nonlocal done
        done=True
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,finish)
    with stack(api_only=args.api_only) as (address,processes):
        print(f'{address} · {args.minutes} 分钟后自动结束，Ctrl+C 提前关闭',flush=True)
        until=time.monotonic()+args.minutes*60
        while not done and time.monotonic()<until:
            if any(p.poll() is not None for p in processes):raise RuntimeError('服务异常退出')
            time.sleep(.25)
    print('本次网页与 API 服务已关闭。')
if __name__=='__main__':main()
