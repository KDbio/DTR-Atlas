"""Small synthetic SQLite source -> isolated PostgreSQL; ensure a restart cannot duplicate rows."""
from test_db import disposable
from build_db import migrate
from bulk_chembl import *
import unittest

class ImportTest(unittest.TestCase):
    def test_resume(self):
        src=sqlite3.connect(':memory:')
        src.executescript("""
        create table target_dictionary(tid,chembl_id);
        insert into target_dictionary values(1,'CHEMBL203');
        create table docs(doc_id,chembl_id,pubmed_id,doi,title,year,journal);
        insert into docs values(1,'CHEMBL2',123,null,'test',2000,'demo');
        create table molecule_dictionary(molregno,chembl_id,pref_name,max_phase);
        insert into molecule_dictionary values(1,'CHEMBL3','X',4),(2,'CHEMBL4',NULL,NULL);
        create table compound_structures(molregno,canonical_smiles);
        insert into compound_structures values(1,'C');
        create table variant_sequences(variant_id,mutation);
        create table assays(assay_id,chembl_id,tid,doc_id,assay_type,confidence_score,relationship_type,description,variant_id);
        insert into assays values(1,'CHEMBL5',1,1,'B',8,'H','example',NULL);
        create table activities(activity_id,molregno,assay_id,doc_id,type,relation,value,units,standard_type,standard_relation,standard_value,standard_units,potential_duplicate,data_validity_comment);
        insert into activities values(1,1,1,1,'IC50','=',1,'uM','IC50','=',1000,'nM',0,NULL),
            (2,2,1,1,'IC50','>',1,'uM','IC50','>',1000,'nM',0,NULL),
            (3,3,1,1,'Ki','=',1,'nM','Ki','=',1,'nM',0,NULL);
        """)
        with disposable() as c:
            migrate(c)
            c.execute('SET search_path=drugtarget,pg_catalog')
            s=c.execute("INSERT INTO dataset_snapshot(source_release,manifest_sha256,scope) VALUES('test',repeat('c',64),'pilot') RETURNING snapshot_id").fetchone()[0]
            c.execute("INSERT INTO source_file(snapshot_id,file_label,url,sha256,retrieved_at) VALUES(%s,%s,'local',%s,now())",(s,CHEM,EXPECTED))
            c.execute("INSERT INTO target(snapshot_id,chembl_id,target_type,file_label) VALUES(%s,'CHEMBL203','SINGLE PROTEIN',%s)",(s,CHEM))
            c.execute("INSERT INTO compound(snapshot_id,compound_id,file_label) VALUES(%s,'CHEMBL3',%s)",(s,CHEM))
            c.execute('INSERT INTO batch_manifest(batch_key) VALUES(%s)',(EXPECTED,))
            c.execute('INSERT INTO import_batch(snapshot_id,batch_key) VALUES(%s,%s)',(s,EXPECTED))
            import bulk_chembl as bc
            from unittest.mock import patch
            original=bc.copy
            def interrupted(conn,t,*args,**kw):
                if t=='activity' and state(conn,s,t)[1]==1:raise InterruptedError()
                return original(conn,t,*args,**kw)
            with patch.object(bc,'BATCH',1),patch.object(bc,'copy',interrupted):
                with self.assertRaises(InterruptedError):import_all(c,s,src)
            c.rollback()
            self.assertEqual(state(c,s,'activity'),(1,1,False))
            import_all(c,s,src)
            import_all(c,s,src)
            self.assertEqual(c.execute('SELECT count(*) FROM activity').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT count(*) FROM import_reject').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM v_exact_eligible_activity').fetchone()[0],1)
            self.assertEqual(state(c,s,'activity'),(3,3,True))

if __name__=='__main__':unittest.main()
