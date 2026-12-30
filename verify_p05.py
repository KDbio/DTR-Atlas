"""Recreate the P05 evidence in docs/P05. Full catalog read-only, replay in a disposable DB."""
import csv,json,shutil
from pathlib import Path
import psycopg
from test_db import disposable
from build_db import sample,migrate
from local_db import DISK,connection_options
from queries import PARAMS,QUERIES,run_queries
from comparison_api import PAIR,DIST
from statistics import median

out=Path('docs/P05')
out.mkdir(parents=True,exist_ok=True)
def save(name,header,rows):
    with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header.split())
        w.writerows(rows)

def write(name,obj):
    (out/(name+'.json')).write_text(json.dumps(obj,default=str,ensure_ascii=False,indent=2))

def catalog():
    with psycopg.connect(**connection_options(),options='-c search_path=drugtarget,pg_catalog -c default_transaction_read_only=on') as c:
        check="""SELECT a.activity_id,a.compound_id,s.target_id,a.assay_id,a.published_type,a.published_relation,
        a.published_value,a.published_units,a.standard_type,a.standard_relation,a.standard_value,a.standard_units,
        to_nm(a.published_value,a.published_units),v.value_nm,a.document_id,s.document_id
        FROM activity a JOIN assay s USING(snapshot_id,assay_id)
        LEFT JOIN v_exact_eligible_activity v USING(snapshot_id,activity_id)
        WHERE a.snapshot_id=10 AND a.activity_id IN (32260,31863,2256993,108863,2896194) ORDER BY a.activity_id"""
        rows=c.execute(check).fetchall()
        assert len(rows)==5 and [r[12] for r in rows]==[100000,41,515,6300,390]
        assert all(r[12]==r[10] and r[11]=='nM' and r[5]==r[9] for r in rows)
        assert rows[0][13] is None and all(r[13]==r[10] for r in rows[1:])
        save('五条测定核对','测定ID 化合物 靶点 实验 原类型 原关系 原值 原单位 标准类型 标准关系 标准值 标准单位 原值折算nM 合格精确值nM 测定文献 实验文献 核对', [(*r,'一致') for r in rows])
        group="""SELECT a.standard_type,count(*),count(distinct a.assay_id),count(e.activity_id)
        FROM activity a JOIN assay s USING(snapshot_id,assay_id)
        LEFT JOIN v_exact_eligible_activity e USING(snapshot_id,activity_id)
        WHERE a.snapshot_id=10 AND a.compound_id='CHEMBL939' AND s.target_id='CHEMBL203'
        GROUP BY GROUPING SETS ((a.standard_type),()) ORDER BY 2 DESC"""
        groups=c.execute(group).fetchall()
        assert groups[0][1:3]==(463,440) and len(groups)==15
        save('同一分子的多实验统计','类型 实测行数 不同实验数 合格精确浓度数',[(k or '合计',*rest) for k,*rest in groups])
        exclusion="""SELECT count(*),count(v.value_nm),avg(v.value_nm)
          FROM activity a LEFT JOIN v_exact_eligible_activity v USING(snapshot_id,activity_id)
          WHERE a.snapshot_id=10 AND a.activity_id=31863"""
        assert c.execute(exclusion).fetchone()==(1,0,None)
        assert c.execute("SELECT to_nm(41,'nM')=to_nm(0.041,'µM') AND to_nm(1,'%') IS NULL").fetchone()[0]
        (out/'专项核对.sql').write_text('SET search_path=drugtarget,pg_catalog;\n'+';\n'.join((check,group,exclusion))+';\n')
        params=dict(sid=10,a='CHEMBL203',b='CHEMBL1824',measure='IC50',max=100,group='all',size=20,offset=0)
        plans={}
        for key,sql,opts in [('双靶点',PAIR,params),('实验内',DIST,dict(params,assay='CHEMBL674637',cid='',units='',min=None,max=None))]:
            runs=[c.execute('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) '+sql,opts).fetchone()[0][0] for i in range(3)]
            ms=[x['Execution Time'] for x in runs]
            plans[key]=dict(params=opts,times_ms=ms,median_ms=median(ms),last=runs[-1])
            print(key,ms)
        write('统计执行计划',plans)
        cp=c.execute("SELECT * FROM bulk_checkpoint WHERE snapshot_id=10 ORDER BY job")
        save('全库检查点',' '.join(col.name for col in cp.description),cp.fetchall())
        assert c.execute("select count(*) from v_rejection_counts").fetchone()[0]==0
        src=DISK/'快照10-测定类型与标准单位.csv'
        if not src.exists():src=out/'测定类型与标准单位.csv'
        with src.open(encoding='utf-8-sig') as f:
            items=list(csv.reader(f))[1:]
            print('dictionary',len(items),sum(int(r[2]) for r in items))
            assert sum(int(r[2]) for r in items)==24527044
        if src.parent!=out:shutil.copyfile(src,out/'测定类型与标准单位.csv')

def pilot():
    raw=[a for p in Path('samples/可行性验证/raw').glob('egfr*activit*.json') for a in json.loads(p.read_text())['activities']]
    ids={int(r['activity_id']) for r in raw}
    with disposable() as c:
        migrate(c)
        batches=[]
        for step in ('首次','同源重放'):
            c.execute('SET search_path=drugtarget,pg_catalog')
            before=dict(c.execute('select activity_id,to_jsonb(a) from activity a').fetchall())
            sid=sample(c)
            c.execute('SET search_path=drugtarget,pg_catalog')
            after=dict(c.execute('select activity_id,to_jsonb(a) from activity a').fetchall())
            assert set(after)==ids
            new=len(after.keys()-before.keys())
            updated=sum(before[i]!=after[i] for i in before)
            assert updated==0
            batches.append((step,len(raw),new,len(raw)-new-updated,0,updated,len(after)))
        print(batches)
        save('导入重放','测定批次 输入 新增 未新增的重复输入 拒绝 更新 累计',batches)
        expected=[4,1,4,16,12,12,0,15,2,1]
        results=run_queries(c,sid)
        actual=list(map(len,results))
        assert actual==expected
        questions=['阈值内精确测定','测定到文献','显式映射','同基因编码转录本','靶点与类型','核对覆盖和缺失','交集无阈值','差集无阈值','GO分类与证据','单实验分布']
        save('十项查询对照','查询 目标 预期行数 实测行数 结果',[(f'Q{i}',q,a,b,'通过') for i,(q,a,b) in enumerate(zip(questions,expected,actual),1)])
        write('十项查询明细',dict(params=dict(PARAMS,sid=sid),queries=[dict(sql=q,rows=r) for q,r in zip(QUERIES,results)]))
        # Deliberately simulate stale data in an uncommitted, isolated transaction.
        c.commit()
        c.execute("SET search_path=drugtarget,pg_catalog")
        def counts():
            return [c.execute(sql).fetchone()[0] for sql in ['SELECT count(*) FROM v_mapping','SELECT coalesce(sum(n),0)::int FROM mv_mapping_counts']]
        before=counts()
        c.execute("DELETE FROM protein_transcript_map WHERE ctid=(SELECT ctid FROM protein_transcript_map LIMIT 1)")
        stale=counts()
        c.execute('REFRESH MATERIALIZED VIEW mv_mapping_counts')
        refreshed=counts()
        c.rollback()
        print(before,stale,refreshed)
        assert stale[0]!=stale[1] and refreshed[0]==refreshed[1] and before==counts()
        save('物化结果失效演练','隔离库阶段 视图映射 物化合计',[(s,*r) for s,r in zip(['初始','模拟少一条映射','刷新后','回滚后'],[before,stale,refreshed,counts()])])
if __name__=='__main__':
    catalog()
    pilot()
