"""Offline, empty-cluster rehearsal. No D: volume, permanent login, or TCP database."""
import os,sys,tempfile,secrets,signal,shutil,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main(check=None):
    if os.getuid()==0:raise SystemExit("请以普通 WSL 用户运行")
    if shutil.disk_usage('/dev/shm').free < 256*1024**2:raise SystemExit("教学重建需要 256 MiB 可用共享内存")
    with tempfile.TemporaryDirectory(prefix='dtr-pilot-',dir='/dev/shm') as tmp:
        os.environ['DTR_PILOT_TMP']=tmp
        import local_db as db
        assert db.VOLUME==Path(tmp) and db.STATE.parent==db.VOLUME
        from deploy import run
        from psycopg import connect
        db.STATE.mkdir(mode=0o700)
        db.PASSWORD.write_text(secrets.token_urlsafe(32)+'\n')
        db.PASSWORD.chmod(0o600)
        db.command('initdb','-D',db.DATA,'-U',db.ROLE,'--encoding=UTF8','--locale=C',
                   '--auth=scram-sha-256','--pwfile',db.PASSWORD,stdout=subprocess.DEVNULL)
        def interrupt(*_):
            raise KeyboardInterrupt
        for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,interrupt)
        try:
            if check:
                return check()
            from server import setup
            setup()
            with connect(**db.connection_options()) as c:
                c.execute("REFRESH MATERIALIZED VIEW drugtarget.mv_mapping_counts")
                counts=c.execute("SELECT (SELECT count(*) FROM drugtarget.target), (SELECT count(*) FROM drugtarget.activity)").fetchone()
                assert counts==(12,25),counts
                assert c.execute("show listen_addresses").fetchone()==('',)
            print('教学库已从空实例重建 · 12 个靶点，25 条测定 · 退出后清理本次数据',flush=True)
            run.main()
        finally:
            if (db.DATA/'postmaster.pid').exists():
                db.command("pg_ctl","-D",db.DATA,"-m","fast","-w","stop")
if __name__=="__main__":main()
