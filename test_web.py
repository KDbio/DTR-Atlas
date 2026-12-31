"""在隔离库用实际 dtr_web 角色测试 API。先运行 python server.py --init。"""
import secrets
import unittest
from werkzeug.security import generate_password_hash
from server import app, options, grant_web, attempts
from build_db import migrate, sample
from test_db import disposable


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cm=disposable()
        conn=cm.__enter__()
        cls.addClassCleanup(cm.__exit__,None,None,None)
        cls.pw=secrets.token_urlsafe(20)
        migrate(conn)
        cls.sid=sample(conn)
        cls.conn=conn
        grant_web(conn)
        for user,role in [('alice','curator'),('bob','reader')]:
            conn.execute('INSERT INTO app_user VALUES (%s,%s)',(user,role))
            conn.execute('INSERT INTO credential VALUES (%s,%s)',(user,generate_password_hash(cls.pw)))
        conn.commit()
        app.config.update(TESTING=True,TEST_CONNECTION={**options(),'dbname':conn.info.dbname})
        cls.addClassCleanup(app.config.pop,'TEST_CONNECTION')
        cls.url=f'/api/admin/{cls.sid}/sets'
        cls.payload=dict(name='EGFR',key='demo-1234',target='CHEMBL203',kind='IC50',cap=100,reason='筛选')

    def setUp(self):
        attempts.clear()
        self.http=app.test_client()
        self.headers={'X-DTR':'1'}

    def post(self,path,obj):
        return self.http.post(path,json=obj,headers=self.headers)

    def login(self,user):
        self.assertEqual(self.post('/api/login',dict(username=user,password=self.pw)).status_code,200)

    def test_negative_go_kept_in_source_not_in_links(self):
        # Change a single fixture in this disposable database and restore its source relation.
        conn=self.conn
        sid=self.sid
        args=(sid,'GO:1900087')
        sql=" WHERE snapshot_id=%s AND go_id=%s AND accession='P00533'"
        rows=conn.execute('SELECT qualifier FROM drugtarget.annotation'+sql,args).fetchall()
        self.assertEqual(len(rows),1)
        conn.execute("UPDATE drugtarget.annotation SET qualifier='NOT|acts_upstream_of'"+sql,args)
        conn.commit()
        try:
            path=f'/api/v1/{sid}/go-context?go=GO:1900087'
            self.assertEqual(self.http.get(path).json['proteins'],[])
            self.assertEqual(self.http.get(path+'&protein=P00533').status_code,404)
            raw=self.http.get(f'/api/v1/{sid}/find/go?q=GO:1900087').json['items']
            self.assertEqual([r['qualifier'] for r in raw],['NOT|acts_upstream_of'])
            self.assertIn(b'NOT|acts_upstream_of',self.http.get(f'/api/v1/{sid}/exports/protein/P00533/go?format=csv').data)
        finally:
            conn.execute("UPDATE drugtarget.annotation SET qualifier=%s"+sql,(rows[0][0],*args))
            conn.commit()

    def test_multiple_references(self):
        import csv,io
        sid=self.sid
        conn=self.conn
        conn.execute("""INSERT INTO drugtarget.annotation_reference(snapshot_id,annotation_id,reference_id)
                     SELECT snapshot_id,annotation_id,'PMID:99999999' FROM drugtarget.annotation_reference
                     WHERE snapshot_id=%s ORDER BY annotation_id LIMIT 1""",(sid,))
        conn.commit()
        try:
            detail=self.http.get(f'/api/{sid}/targets/CHEMBL203').json['go']
            data=self.http.get(f'/api/{sid}/exports/target/CHEMBL203/go?format=csv').data
            exported=list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
            self.assertEqual(len(detail),5)
            self.assertEqual(len(exported),5)
            self.assertEqual(sum('|' in x['reference_id'] for x in detail),1)
            self.assertCountEqual([x['reference_id'] for x in detail],[x['refs'] for x in exported])
        finally:
            conn.execute("DELETE FROM drugtarget.annotation_reference WHERE snapshot_id=%s AND reference_id='PMID:99999999'",(sid,))
            conn.commit()

    def test_home_mapping_summary(self):
        stats=self.http.get(f'/api/{self.sid}/resources').json['stats']
        self.assertEqual(stats['mapping'],{'verified':1,'version_mismatch':3})
        self.assertEqual(stats['xref'],4)

    def test_home_timeout(self):
        from unittest.mock import patch
        from psycopg.errors import QueryCanceled
        with patch("server.rows",side_effect=QueryCanceled("timeout")):
            res=self.http.get(f'/api/{self.sid}/resources')
            self.assertEqual(res.status_code,503)
            self.assertIn("超时",res.json['error'])
        self.assertEqual(self.http.get(f'/api/{self.sid}/resources').status_code,200)

    def test_read(self):
        for path in ['snapshots',f'{self.sid}/overview',f'{self.sid}/targets/CHEMBL203',f'{self.sid}/sets']:
            self.assertEqual(self.http.get('/api/'+path).status_code,200)

    def test_forbidden(self):
        self.assertEqual(self.post(self.url,self.payload).status_code,403)
        self.login('bob')
        self.assertEqual(self.post(self.url,dict(self.payload,role_name='curator')).status_code,403)
        self.assertEqual(self.http.get('/api/admin/log').status_code,403)
        self.assertEqual(self.http.patch('/api/admin/sets/demo-1234',json={},headers=self.headers).status_code,403)

    def test_login(self):
        self.assertEqual(self.post('/api/login',dict(username='alice',password='bad')).status_code,401)
        self.login('alice')
        self.assertEqual(self.http.post(self.url,json=self.payload).status_code,403)
        self.assertEqual(self.http.post(self.url,json=self.payload,headers={'X-DTR':'1','Origin':'https://example.org'}).status_code,403)
        self.post('/api/logout',{})
        self.assertEqual(self.http.get('/api/admin/log').status_code,403)

    def test_invalid_pages(self):
        for arg in ['size=101','page=-1','size=0','size=abc','format=tsv','target=no']:
            self.assertEqual(self.http.get(f'/api/v1/{self.sid}/sets?'+arg).status_code,400)

    def test_admin(self):
        self.login('alice')
        for _ in range(2):
            self.assertEqual(self.post(self.url,self.payload).json,dict(version=1,count=4))
        self.assertEqual(self.post(self.url,dict(self.payload,cap=50)).status_code,409)
        members=self.http.get(f'/api/{self.sid}/sets').json['items']
        self.assertEqual(len(members),4)
        import csv,io
        base=f'/api/v1/{self.sid}/sets?target=CHEMBL203&measure=IC50&q=EGFR&size=2'
        first=self.http.get(base).json
        second=self.http.get(base+'&page=2').json
        self.assertEqual((first['total'],first['more'],second['more']),(4,True,False))
        self.assertEqual(first['items']+second['items'],members)
        self.assertEqual(self.http.get(base+'&page=3').json['items'],[])
        self.assertEqual(self.http.get(base+'&cid=CHEMBL68920').json['total'],1)
        self.assertEqual(self.http.get(base.replace('IC50','Ki')).json['total'],0)
        export=self.http.get(base+'&page=2&format=csv')
        records=list(csv.DictReader(io.StringIO(export.data.decode('utf-8-sig'))))
        self.assertEqual(sorted(int(r['activity_id']) for r in records),sorted(i for m in members for i in m['evidence']))
        for expected in [200,409]:
            r=self.http.patch('/api/admin/sets/demo-1234',json=dict(
                version=1,compound='CHEMBL68920',reason='核对原始文献'),headers=self.headers)
            self.assertEqual(r.status_code,expected)
        self.assertEqual(len(self.http.get('/api/admin/log').json),2)
        self.assertEqual(len(self.http.get('/api/admin/log?actor=alice&action=create').json),1)
        self.assertEqual(self.http.get('/api/admin/log?size=1&page=2').json[0]['action'],'create')


if __name__=='__main__':
    unittest.main(verbosity=2)
