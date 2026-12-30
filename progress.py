"""D 盘任务状态。默认只读。--resume 在中断后恢复下载及待处理作业，不启动网页。"""
import argparse,subprocess,os,sys,time
from pathlib import Path
from archives import RAW,CHEM,SP,GTF,urls
from bulk_common import DISK,db,snapshot,state
import local_db

def alive(name):
    pid=DISK/(name+'.pid')
    if not pid.exists():return False
    try:
        return (name+'.py').encode() in (Path('/proc')/pid.read_text().strip()/'cmdline').read_bytes().split(b'\0')
    except OSError:return False

def launch(name,*args):
    if alive(name):return
    with (DISK/(name+'.log')).open('ab') as out:
        p=subprocess.Popen([sys.executable,'-u',name+'.py',*args],cwd=local_db.ROOT,
            env={**os.environ,'TMPDIR':str(local_db.VOLUME),'SQLITE_TMPDIR':str(local_db.VOLUME)},
            stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
        (DISK/(name+'.pid')).write_text(str(p.pid))
        print('启动',name,p.pid)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    if args.resume:local_db.start()
    for name,(_,size) in urls.items():
        path=RAW/name
        ready=path.is_file() and (RAW/(name+'.sha256')).is_file()
        part=RAW/(name+'.part')
        count=size if ready else (part.stat().st_size if part.exists() else 0)+sum(
            p.stat().st_size for p in (RAW/(name+'.ranges')).glob('*') if p.name.isdigit())
        print(name,f'{count/1e6:.1f} / {size/1e6:.1f} MB · {100*count/size:.2f}%', '已校验' if ready else '分块')
    with db() as c:
        sid=snapshot(c)
        print('快照',sid,'PostgreSQL',c.execute('SHOW data_directory').fetchone()[0])
        for job,n,done in c.execute('SELECT job,n,complete FROM bulk_checkpoint WHERE snapshot_id=%s ORDER BY updated_at',(sid,)):
            print(job,n,'完成' if done else '处理中')
        rejects=c.execute('SELECT count(*) FROM import_reject WHERE snapshot_id=%s',(sid,)).fetchone()[0]
        print('归档拒绝行',rejects)
        if args.resume:
            if not all((RAW/(x+'.sha256')).exists() for x in urls):launch('archives')
            if not all(state(c,sid,x)[2] for x in [*GTF,SP]):launch('bulk_rna','--watch')
            elif not state(c,sid,'more_proteins')[2]:launch('extra_proteins')
            if not state(c,sid,'activity')[2]:launch('bulk_chembl')
        for name in ['archives','bulk_rna','extra_proteins','bulk_chembl']:
            log=DISK/(name+'.log')
            print(name,'运行中' if alive(name) else '已退出',log.read_text()[-220:].splitlines()[-1:] if log.exists() else '')

if __name__=='__main__':main()
