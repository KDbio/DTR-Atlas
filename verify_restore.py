"""仅在两个临时数据库内完成建库、备份和恢复。只导出公开教学样例。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os,subprocess,hashlib,datetime
from psycopg import sql
from local_db import program,connection_options,DISK,VOLUME
from test_db import disposable
from build_db import migrate,sample
from queries import run_queries
def inspect(c):
    c.execute("SET search_path=drugtarget,pg_catalog")
    tables=c.execute("SELECT tablename FROM pg_tables WHERE schemaname='drugtarget' ORDER BY 1").fetchall()
    counts={x:c.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(x))).fetchone()[0] for x, in tables}
    sid=c.execute("SELECT snapshot_id FROM dataset_snapshot WHERE scope='pilot'").fetchone()[0]
    results=run_queries(c,sid)
    return counts, [sorted(map(repr,r)) for r in results]

def main():
    with TemporaryDirectory(dir=VOLUME) as tmp,disposable() as original,disposable() as restored:
        migrate(original)
        sample(original)
        original.commit()
        before=inspect(original)
        original.commit()
        cfg=connection_options()
        args=['-h',cfg['host'],'-p',str(cfg['port']),'-U',cfg['user'],'--no-owner','--no-privileges']
        dump=Path(tmp)/'sample.dump'
        env={**os.environ,'PGPASSWORD':cfg['password']}
        subprocess.run([program('pg_dump'),*args,'-Fc','-f',dump,original.info.dbname],env=env,check=True)
        subprocess.run([program('pg_restore'),*args,'--exit-on-error','--single-transaction','-d',restored.info.dbname,dump],env=env,check=True)
        after=inspect(restored)
        assert before==after
        assert len(before[1])==10 and before[0]['activity']==25
        report=['# 教学样例空库重建与备份恢复记录','',datetime.datetime.now(datetime.timezone.utc).isoformat(),
          '',original.execute("select version()").fetchone()[0],
          '','在 VS Code 的 WSL 后端目录执行 `.venv/bin/python verify_restore.py`。仅使用现有 D 盘 PostgreSQL 集群内两个独立的临时空库。先 migrate 与 sample，提交后 pg_dump -Fc，再向另一空库 pg_restore --single-transaction --exit-on-error。忽略所有者和授权，网页账号另用 server.py --init 初始化。脚本退出时清理本次两个临时库和临时备份。',
          '','本次核对所有基础表行数和十项原生查询的完整结果多重集，全部相同。教学快照不含 ENCODE 文件，未对全量库、全新操作系统或角色口令做灾难恢复演练。',
          '', '临时文件 SHA-256　'+hashlib.sha256(dump.read_bytes()).hexdigest(),'',
          '|对象|前|后|','|---|---:|---:|']
        report.extend(f'|{k}|{v}|{after[0][k]}|' for k,v in before[0].items())
        report.extend(f'|Q{i+1} 行数|{len(r)}|{len(after[1][i])}|' for i,r in enumerate(before[1]))
        (DISK/'教学库恢复验证.md').write_text('\n'.join(report)+'\n')
        print('tables',len(before[0]),'queries',[len(x) for x in before[1]])
if __name__=='__main__':main()
