"""全量导入学习版。每题独立，使用 D 盘真实小样本或临时 SQL 表，不修改业务表。"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from bulk_common import OUT, db, snapshot
from archives import CHEM

def checksum(path):
    """B1 返回 64 位小写 SHA-256 十六进制字符串。"""
    # TODO B1：以 rb 打开文件，每次读 1 MiB，更新 hashlib.sha256()，不要一次读入整个归档。
    raise NotImplementedError("B1：先对一个分页文件做流式校验")

def normalize_mechanism(row):
    """B2 返回 (机制编号, 分子编号, 靶点编号或 None, 作用类型)。"""
    # TODO B2：字段分别是 mec_id、molecule_chembl_id、target_chembl_id 和 action_type。
    # 缺少靶点时保留这条来源记录。
    raise NotImplementedError("B2：不要给缺失的靶点造一个编号")

def parse_version(raw):
    # TODO B3：ENST00000275493.7 -> ('ENST00000275493', 7)，无版本时第二项为 None。
    raise NotImplementedError("B3：分开保存稳定 ID 和版本号")

def compare_versions(ref_t,ref_p,local_t,local_p):
    # TODO B4：同一基因下，先看转录本、翻译产物的稳定 ID 和版本是否缺失或歧义。
    # ID 不同或缺失版本返回 ambiguous；版本冲突返回 version_mismatch；全部匹配返回 verified。
    raise NotImplementedError("B4：本题可以自行定义辅助函数，或调用已完成的 B3")

def next_batch(conn,cursor,limit):
    # TODO B5：从 training_source 表读取 row_id、compound_id。使用 WHERE row_id > %s、
    # ORDER BY row_id 和 LIMIT %s，返回元组列表，注意 row_id 并不连续。
    raise NotImplementedError("B5：用上次已提交的行号续传")

def save_batch(conn,rows):
    # TODO B6：使用 with conn.transaction() 同时写 training_result(row_id,compound_id)
    # 并 UPDATE training_progress SET cursor_id=最后一行编号。空批次不推进，异常向外抛出。
    raise NotImplementedError("B6：如果第三行违反约束，前两行和进度必须一并撤销")

def report(conn,sid):
    # TODO B7：按 snapshot_id 限定 v_mapping，GROUP BY mapping_status，返回 dict。
    # 每个值是映射行数，不能用全部转录本数代替。
    raise NotImplementedError("B7：注意每张表一行代表什么")

def check(got,want):
    if got!=want:raise AssertionError(f"实际 {got!r}，期望 {want!r}")

def run(k):
    f=OUT/'mechanism'/'manifest.json'
    p=f.parent/json.loads(f.read_text())['files'][0]['file']
    if k=='B1':
        check(checksum(p),json.loads(f.read_text())['files'][0]['sha256'])
    elif k=='B2':
        row=json.loads(p.read_bytes())['mechanisms'][0]
        want=(row['mec_id'],row['molecule_chembl_id'],row['target_chembl_id'],row['action_type'])
        check(normalize_mechanism(row),want)
        check(normalize_mechanism(dict(row,target_chembl_id=None)),(*want[:2],None,want[3]))
    elif k=='B3':
        for x,y in [('ENST00000275493.7',('ENST00000275493',7)),('ENSP1',('ENSP1',None))]:
            check(parse_version(x),y)
    elif k=='B4':
        for t,p,status in [('T.1','P.1','verified'),('T.2','P.1','version_mismatch'),
                           ('T.1','P.2','version_mismatch'),('X.1','P.1','ambiguous'),('T','P.1','ambiguous')]:
            check(compare_versions('T.1','P.1',t,p),status)
    else:
        with db() as conn,conn.transaction(force_rollback=True):
            conn.execute("""CREATE TEMP TABLE training_source(row_id int,compound_id text);
                INSERT INTO training_source VALUES (8,'C'),(1,'A'),(4,'B');
                CREATE TEMP TABLE training_result(row_id int PRIMARY KEY,compound_id text NOT NULL);
                CREATE TEMP TABLE training_progress(cursor_id int);
                INSERT INTO training_progress VALUES (0)""")
            if k=='B5':
                check(next_batch(conn,1,2),[(4,'B'),(8,'C')])
                check(next_batch(conn,8,1),[])
            elif k=='B6':
                from psycopg.errors import NotNullViolation
                save_batch(conn,[(1,'A')])
                try:save_batch(conn,[(4,'B'),(8,None)])
                except NotNullViolation:pass
                else:raise AssertionError('应当拒绝缺失的分子')
                check(conn.execute('SELECT * FROM training_result').fetchall(),[(1,'A')])
                check(conn.execute('SELECT * FROM training_progress').fetchone(),(1,))
            else:
                sid=snapshot(conn)
                expected={}
                for status, in conn.execute('SELECT mapping_status FROM v_mapping WHERE snapshot_id=%s',(sid,)):
                    expected[status]=expected.get(status,0)+1
                check(report(conn,sid),expected)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    ids=[f'B{i}' for i in range(1,8)]
    parser.add_argument('task',choices=ids+['all'])
    args=parser.parse_args()
    for k in ids if args.task=='all' else [args.task]:
        try:run(k)
        except (AssertionError,NotImplementedError) as exc:raise SystemExit(f'{k} 待完成｜{exc}')
        print(k,'通过')
