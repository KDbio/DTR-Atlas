"""每次在同一个 WSL 实例创建唯一的临时数据库，仅清理本轮创建的库。"""
from contextlib import contextmanager
from uuid import uuid4
from copy import deepcopy
from decimal import Decimal
import unittest

from psycopg import connect, sql, errors
import local_db
import candidates
from build_db import migrate, sample, counts, read_bundle
from queries import run_queries


@contextmanager
def disposable():
    local_db.check_data_location()
    local_db.start()
    name = "dtr_test_" + uuid4().hex
    ident = sql.Identifier(name)
    with connect(**local_db.connection_options("postgres"), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(ident))
        try:
            with connect(**local_db.connection_options(name)) as conn:
                yield conn
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(ident))


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cm = disposable()
        cls.conn = cm.__enter__()
        cls.addClassCleanup(cm.__exit__, None, None, None)
        with cls.conn.transaction():
            migrate(cls.conn)
            # 破坏内存副本中的序列版本，验证连目录也一并回滚。
            bundle = deepcopy(read_bundle())
            bundle[2]["egfr_cdna"]["version"] += 1
            try:
                with cls.conn.transaction():
                    sample(cls.conn, bundle)
            except ValueError as exc:
                if "cDNA" not in str(exc):
                    raise
            else:
                raise AssertionError("错误版本未拒绝")
            if cls.conn.execute("SELECT count(*) FROM target").fetchone()[0]:
                raise AssertionError("导入未回滚")
            cls.sid = sample(cls.conn)
        cls.conn.execute("SET search_path TO drugtarget, public")
        cls.results = run_queries(cls.conn, cls.sid)

    def setUp(self):
        tx = self.conn.transaction(force_rollback=True)
        tx.__enter__()
        self.addCleanup(tx.__exit__, None, None, None)

    def test_repeat(self):
        before = counts(self.conn, self.sid)
        migrate(self.conn)
        self.assertEqual(sample(self.conn), self.sid)
        self.assertEqual(counts(self.conn, self.sid), before)

    def test_catalog(self):
        self.assertEqual(len(self.results[5]), 12)
        self.assertEqual(sum(r[1]==0 for r in self.results[5]), 2)
        self.assertEqual(max(r[1] for r in self.results[5]), 4)

    def test_exact(self):
        self.assertEqual([r[0] for r in self.results[0]], [34669,32260,2567849,2567850])

    def test_trace(self):
        self.assertEqual(self.results[1][0][1:5], (32260,'CHEMBL674637','CHEMBL203',8))
        self.assertEqual(self.results[1][0][-2], '12127526')

    def test_explicit_mappings(self):
        self.assertEqual([r[5] for r in self.results[2]], ['verified']+['version_mismatch']*3)
        self.assertTrue(all(r[6] for r in self.results[2]))
        self.assertEqual(self.results[2][0][-1], 9905)

    def test_related(self):
        self.assertEqual(len(self.results[3]), 16)
        self.assertEqual(self.results[3][0][1], 'ENST00000275493')

    def test_summary(self):
        self.assertEqual(self.results[4][0], ('CHEMBL203','IC50',25,25))
        self.assertEqual(len(self.results[4]), 12)

    def test_sets(self):
        self.assertEqual((len(self.results[6]),len(self.results[7])), (0,15))
        same = run_queries(self.conn, self.sid, other='CHEMBL203')
        self.assertEqual((len(same[6]),len(same[7])), (15,0))

    def test_go(self):
        self.assertEqual([r[2:4] for r in self.results[8]], [(4,3),(1,1)])

    def test_stats(self):
        self.assertEqual(self.results[9][0], (4,Decimal('0.45'),105.5,5310))

    def test_units(self):
        self.assertEqual(self.conn.execute("""SELECT to_nm(published_value,published_units)
            FROM activity ORDER BY activity_id LIMIT 5""").fetchall(),
            [(41,), (170,), (9300,), (500000,), (3000000,)])
        self.assertEqual(self.conn.execute("SELECT to_nm(1,'mg'),to_nm(1,'pM'),to_nm(1,'µM')").fetchone(),
                         (None, Decimal('0.001'), 1000))

    def test_bounds_and_duplicate(self):
        self.assertEqual(self.conn.execute("SELECT count(*) FROM activity WHERE standard_relation='>'").fetchone()[0],2)
        self.assertEqual(self.conn.execute("""SELECT count(*) FROM v_exact_eligible_activity
            WHERE activity_id IN (34045,34047,2228674,32770)""").fetchone()[0],0)

    def test_cross_snapshot(self):
        other = self.conn.execute("""INSERT INTO dataset_snapshot(source_release,manifest_sha256,scope)
                            VALUES ('test',repeat('a',64),'pilot') RETURNING snapshot_id""").fetchone()[0]
        # 复制同名靶点到新快照，只让组件留在原快照。
        fid = self.conn.execute("""INSERT INTO source_file(snapshot_id,file_label,url,sha256,retrieved_at)
              VALUES (%s,'fixture','local',repeat('b',64),now()) RETURNING file_label""", (other,)).fetchone()[0]
        self.conn.execute("""INSERT INTO target(snapshot_id,chembl_id,target_type,file_label)
              VALUES (%s,'CHEMBL203','SINGLE PROTEIN',%s)""", (other,fid))
        component = self.conn.execute("""SELECT chembl_component_id FROM target_component
              WHERE snapshot_id=%s AND chembl_id='CHEMBL203'""", (self.sid,)).fetchone()[0]
        with self.assertRaises(errors.ForeignKeyViolation), self.conn.transaction():
            self.conn.execute("INSERT INTO target_component VALUES (%s,'CHEMBL203',%s,NULL)", (other,component))

    def test_confidence(self):
        with self.assertRaises(errors.CheckViolation), self.conn.transaction():
            self.conn.execute("UPDATE assay SET confidence_score=11")

    def prepare(self):
        self.conn.execute("INSERT INTO app_user VALUES ('demo','curator')")
        self.conn.execute("INSERT INTO selection_rule VALUES (%s,'demo','r','CHEMBL203','IC50',100)", (self.sid,))
        return (self.conn,self.sid,'demo','request1','test','r',[('CHEMBL68920','first',[32260])])

    def test_transaction(self):
        args = self.prepare()
        args[-1].append(('CHEMBL69960','too high',[32267]))
        with self.assertRaises(ValueError):
            candidates.save(*args)
        for table in ('candidate_set','candidate_member','candidate_member_evidence','audit_log'):
            self.assertEqual(self.conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()[0],0)

    def test_retry_and_conflict(self):
        args = self.prepare()
        self.assertEqual(candidates.save(*args), 1)
        self.assertEqual(candidates.save(*args), 1)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM audit_log").fetchone()[0], 1)
        with self.assertRaises(ValueError):
            candidates.save(*args[:-1],[('CHEMBL68920','changed',[32260])])

    def test_version(self):
        candidates.save(*self.prepare())
        args = (self.conn,'demo','request1',1,'CHEMBL68920','changed')
        self.assertEqual(candidates.revise(*args),2)
        with self.assertRaises(ValueError):
            candidates.revise(*args)

    def test_reader(self):
        args = self.prepare()
        self.conn.execute("UPDATE app_user SET role_name='reader'")
        with self.assertRaises(PermissionError):
            candidates.save(*args)

    def test_wrong_evidence(self):
        candidates.save(*self.prepare())
        with self.assertRaises(errors.ForeignKeyViolation), self.conn.transaction():
            self.conn.execute("""INSERT INTO candidate_member_evidence
                (owner_name,request_key,activity_id) VALUES ('demo','request1',32267)""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
