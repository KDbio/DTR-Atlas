"""Run two read-only EXPLAIN analyses and record server and query conditions."""
import json,platform,os,statistics
from pathlib import Path
from bulk_common import db,DISK
from export_api import dataset
from server import app
def main():
    tasks=[('人 EGFR 的 GO 证据',dataset('gene','go'),dict(kind='gene',s=10,id='ENSG00000146648',aspect='')),
        ('人 TP53 与 ENCODE 峰的同链重叠',dataset('gene','tss'),dict(kind='gene',s=10,id='ENSG00000141510',hits=True))]
    print([str(r) for r in app.url_map.iter_rules()])
    result=['# 下载查询的 PostgreSQL 实测','',platform.platform(),Path('/proc/cpuinfo').read_text().split('model name')[1].splitlines()[0].strip(' :\t'),str(os.cpu_count())+' 个逻辑 CPU，'+Path('/proc/meminfo').read_text().splitlines()[0],
        '','WSL 下使用 D 盘 ext4，保持 PostgreSQL 默认规划器设置。每项连续执行三次，未清空操作系统缓存。记录服务器执行时间，未包含 CSV 序列化与传输。']
    with db() as c:
        c.execute("SET LOCAL statement_timeout=\u002730s\u0027")
        result.append(c.execute("select version()").fetchone()[0])
        for label,q,args in tasks:
            times=[]
            for i in range(3):
                plan=c.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) "+q,args).fetchone()[0][0]
                times.append(plan['Execution Time'])
            body=json.dumps(plan,indent=2)
            out=DISK/('执行计划-'+('GO' if 'GO' in label else 'TSS')+'.json')
            out.write_text(body)
            def nodes(p):
                yield p
                for child in p.get('Plans',[]):yield from nodes(child)
            result+=['','## '+label,'','参数 '+str(args),'','三次耗时（毫秒） '+str(times)+'，中位数 '+str(statistics.median(times))+'。末次输出 '+str(plan['Plan']['Actual Rows'])+' 行。','','|节点|索引或表|每次输出行|循环次数|命中块|读取块|','|---|---|---:|---:|---:|---:|']
            for n in nodes(plan['Plan']):
                result.append('|'+ '|'.join(str(x) for x in [n['Node Type'],n.get('Index Name',n.get('Relation Name','')),n['Actual Rows'],n['Actual Loops'],n['Shared Hit Blocks'],n['Shared Read Blocks']])+'|')
            result+=['','[末次执行计划]('+out.name+')','','```sql',q,'```']
            print(label,times,plan['Plan']['Actual Rows'],[x.get('Index Name',x.get('Relation Name')) for x in nodes(plan['Plan']) if x.get('Relation Name')])
    result+=['','## 解读','','快照 #10 含 1,224,005 个转录本、233,376 条蛋白 GO 注释与 472,827 条实验峰。GO 查询按基因找转录本，先把相关蛋白去重，再查注释，避免异构体造成重复计数。最终按蛋白、分类、GO 编号和注释编号排序。TSS 先限制基因，再逐个起点查覆盖该点的区间，复核染色体、链方向与组装。按主转录本优先、转录本、样本和来源文件行号排序。一个峰可覆盖多个转录本。','','节点耗时和缓冲区统计可能包含子节点，不应逐行相加。GiST 索引需要额外空间与写入维护。这是两个固定查询的执行记录，未做移除索引的对照，不能归因出加速倍数。']
    (DISK/'下载查询性能实测.md').write_text('\n'.join(result)+'\n')
if __name__=='__main__':main()
