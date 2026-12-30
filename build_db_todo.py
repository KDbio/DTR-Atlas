"""第二课。每题独立运行，参考库不接收练习 SQL。"""
import argparse
import re
from decimal import Decimal

from psycopg import errors, Error
from build_db import ROOT, migrate, sample, counts
from load_data import read_bundle
from test_db import disposable


def split_id(raw):
    """例如 ENST00000275493.7 应返回 ('ENST00000275493', 7)。"""
    # TODO P1：没有版本返回 (原ID, None)，缺失 ID 返回 (None, None)。
    raise NotImplementedError("P1 试试 str.partition 和 int")


def parse_activity(row):
    """返回 (activity_id, molecule_chembl_id, standard_relation, standard_value, standard_units)。"""
    # TODO P2：数值用 Decimal，None 仍为 None。保留关系符，不要直接筛掉大于号。
    raise NotImplementedError("P2 请先看 row 的五个原始字段")


def build(conn):
    """连接由外层传入，函数返回 (快照编号, 各表行数的字典)。"""
    # TODO P3：依次调用 migrate、sample、counts。不要自行提交或关闭连接。
    raise NotImplementedError("P3 先建表再导入，最后对指定快照计数")


def save_pair(conn, sid, rows):
    """rows 每行是 (activity_id, compound_id)，写入下面测试创建的 my_pair 表。"""
    # TODO P4：用 with conn.transaction() 和参数化 INSERT 一次写入整批。
    # 列顺序为 snapshot_id、activity_id、compound_id。让数据库错误向外传播。
    raise NotImplementedError("P4 用数据库事务包住整个循环")


def check(actual, expected):
    if actual != expected:
        raise AssertionError(f"实际 {actual!r}，期望 {expected!r}")


def expect_db_error(conn, error, statement, args):
    try:
        with conn.transaction(force_rollback=True):
            conn.execute(statement, args)
    except error:
        return
    raise AssertionError(f"数据库应拒绝该记录，缺少 {error.__name__} 对应的约束")


def sql_exercise(conn, sid, task):
    path = ROOT / "learn" / "schema_todo.sql"
    groups = re.split(r"(?m)^-- \[([DQ]\d+)\]\s*$", path.read_text(encoding="utf8"))
    code = dict(zip(groups[1::2], groups[2::2]))[task]
    if "TODO " + task in code:
        raise NotImplementedError(f"请在 {path.name} 的 [{task}] 小节替换 TODO 行")
    # psycopg 也会统计 SQL 注释中的占位符，先跳过教学注释。
    code = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("--"))
    if task.startswith("D"):
        conn.execute(code)
        if task == "D1":
            stmt = "INSERT INTO my_assay VALUES (%s,%s,%s,%s)"
            row = (sid, "a", "CHEMBL203", 8)
            conn.execute(stmt, row)
            expect_db_error(conn, errors.UniqueViolation, stmt, row)
            expect_db_error(conn, errors.CheckViolation, stmt, (sid,"b","CHEMBL203",10))
            expect_db_error(conn, errors.CheckViolation, stmt, (sid,"c","CHEMBL203",-1))
            expect_db_error(conn, errors.ForeignKeyViolation, stmt, (sid,"d","CHEMBL0",8))
            conn.execute(stmt, (sid,"e","CHEMBL203",None))
        elif task == "D2":
            stmt = "INSERT INTO my_activity VALUES (%s,%s,%s,%s,'=',41,'nM')"
            row = (sid,32260,"CHEMBL68920","CHEMBL674637")
            conn.execute(stmt, row)
            conn.execute(stmt, (sid,999,*row[2:]))
            expect_db_error(conn, errors.UniqueViolation, stmt, (sid,32260,"CHEMBL69960",row[3]))
            expect_db_error(conn, errors.ForeignKeyViolation, stmt, (sid,123,"CHEMBL0",row[3]))
            expect_db_error(conn, errors.ForeignKeyViolation, stmt, (sid,124,row[2],"CHEMBL0"))
        else:
            stmt = "INSERT INTO my_mapping VALUES (%s,%s,%s,%s)"
            row = (sid,"P00533","ENST00000275493","P00533-1")
            conn.execute(stmt, row)
            conn.execute(stmt, (*row[:3],"other"))
            expect_db_error(conn, errors.UniqueViolation, stmt, row)
            expect_db_error(conn, errors.ForeignKeyViolation, stmt, (sid,"missing",row[2],"other"))
            expect_db_error(conn, errors.ForeignKeyViolation, stmt, (sid,row[1],"missing","other"))
        key = conn.execute("""SELECT pg_get_constraintdef(oid) FROM pg_constraint
                WHERE conrelid=to_regclass(%s) AND contype='p'""",
                ({"D1":"my_assay","D2":"my_activity","D3":"my_mapping"}[task],)).fetchone()
        check(key, ("PRIMARY KEY ("+{
            "D1":"snapshot_id, assay_id", "D2":"snapshot_id, activity_id",
            "D3":"snapshot_id, accession, transcript_id, isoform_id"}[task]+")",))
    elif task == "Q1":
        for cutoff in (100,41,10_000_000):
            args = (sid,"CHEMBL203","IC50",cutoff)
            expected = conn.execute("""SELECT activity_id,value_nm FROM v_exact_eligible_activity
                WHERE snapshot_id=%s AND target_id=%s AND standard_type=%s AND value_nm<=%s
                ORDER BY value_nm,activity_id""", args).fetchall()
            check(conn.execute(code,args).fetchall(),expected)
    elif task == "Q2":
        check(conn.execute(code,(sid,"P00533")).fetchall(), [
            ("ENST00000275493","verified",True,9905),
            ("ENST00000342916","version_mismatch",True,None),
            ("ENST00000344576","version_mismatch",True,None),
            ("ENST00000420316","version_mismatch",True,None)])
    else:
        expected = conn.execute("""SELECT t.chembl_id,(SELECT count(*) FROM target_component c
            WHERE (c.snapshot_id,c.chembl_id)=(t.snapshot_id,t.chembl_id))
            FROM target t WHERE snapshot_id=%s ORDER BY t.chembl_id""",(sid,)).fetchall()
        check(conn.execute(code,(sid,)).fetchall(),expected)


def exercise(task):
    if task == "P1":
        for raw, expected in [("ENST00000275493.7",("ENST00000275493",7)),
                              ("ENSG00000146648.23",("ENSG00000146648",23)),
                              ("ENSP1",("ENSP1",None)), (None,(None,None))]:
            check(split_id(raw),expected)
        return
    if task == "P2":
        rows = read_bundle()[2]["egfr_activities"]["activities"]
        for row in (rows[0],rows[9],dict(rows[1],standard_value=None)):
            val = row["standard_value"]
            check(parse_activity(row), (row["activity_id"],row["molecule_chembl_id"],
                row["standard_relation"],None if val is None else Decimal(str(val)),row["standard_units"]))
        return
    with disposable() as conn:
        if task == "P3":
            sid, totals = build(conn)
            check((totals["target"],totals["activity"],totals["transcript"]),(12,25,23))
            check(build(conn),(sid,totals))
            return
        migrate(conn)
        sid = sample(conn)
        if task == "P4":
            conn.execute("""CREATE TABLE my_pair(snapshot_id bigint,activity_id bigint,compound_id text,
                PRIMARY KEY(snapshot_id,activity_id),
                FOREIGN KEY(snapshot_id,activity_id,compound_id)
                REFERENCES activity(snapshot_id,activity_id,compound_id))""")
            save_pair(conn,sid,[(32260,"CHEMBL68920")])
            try:
                save_pair(conn,sid,[(32267,"CHEMBL69960"),(32680,"CHEMBL0")])
            except errors.ForeignKeyViolation:
                check(conn.execute("SELECT activity_id FROM my_pair").fetchall(),[(32260,)])
            else:
                raise AssertionError("第二批证据错误，应触发外键异常")
        else:
            sql_exercise(conn, sid, task)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = "P1 P2 D1 D2 D3 P3 Q1 Q2 Q3 P4".split()
    parser.add_argument("task", choices=tasks+["all"])
    args = parser.parse_args()
    for task in tasks if args.task=="all" else [args.task]:
        try:
            exercise(task)
        except (NotImplementedError, AssertionError, Error, TypeError, ValueError, KeyError) as exc:
            raise SystemExit(f"{task} 未通过｜{exc}") from None
        print(f"{task} 通过")
