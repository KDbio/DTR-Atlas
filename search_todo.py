"""第四课。只读练习，从 S1 开始，执行 .venv/bin/python search_todo.py S1。"""
from decimal import Decimal
import sys
from server import app
import local_db

def read(path):
    with app.test_client() as client:
        response=client.get('/api/10/'+path)
        if response.status_code!=200:
            raise ValueError(response.json)
        return response.json

def S1():
    """从 resources 读取当前数据库的五类数据量。别把已导入行数相加。"""
    stats=read('resources')['stats']
    print('可用字段',list(stats))
    # TODO 按药物与化合物、靶点、转录本、GO 注释、测定的顺序，返回五个整数的元组。
    raise NotImplementedError

def S2():
    """沿着机制证据走到蛋白，再查本地核实的 RNA。"""
    drug=read('compound/CHEMBL939')
    print('第一条机制',drug['links'][0])
    # TODO 取出 target_id，访问 targets/编号。遍历 maps，仅保留 mapping_status 为 verified 的记录。
    # 返回由 transcript_id 组成的集合。不要使用同一基因的全部转录本。
    raise NotImplementedError

def S3():
    """为什么大于某浓度的记录不能视为精确值？"""
    exact=read('activities/32260')
    bound=read('activities/31863')
    print('发表单位',exact['published_units'],'另一条关系符',bound['standard_relation'])
    # TODO 以 Decimal 将第一条发表值从 uM 换算为 nM。第二条只有界限，检查并返回其 value_nm。
    # 返回二元组。思考两条记录能否直接求平均。
    raise NotImplementedError

def S4():
    """把筛选条件交给数据库，而非在网页的一页记录内查找。"""
    path='targets/CHEMBL203?only=activities&measure=IC50'
    # TODO 添加 cid、units、max_nm 限定 CHEMBL68920、nM、41。取 activities 中每条 activity_id，返回列表。
    raise NotImplementedError

def S5():
    """阅读分布，确定统计分母。"""
    d=read('activities/32260')['distribution']
    print('同实验分箱',d['bins'])
    # TODO 返回二元组，分别为各箱之和、该实验中同类型但未进入统计的记录数。
    raise NotImplementedError

if __name__=='__main__':
    cases={'S1':(2921148,18552,1224005,233376,24527044),'S2':{'ENST00000275493'},
           'S3':(Decimal('41'),None),'S4':[32260],'S5':(22,3)}
    task=sys.argv[1] if len(sys.argv)>1 else 'S1'
    if task not in cases and task!='all':raise SystemExit('请选择 S1 至 S5 或 all')
    local_db.start()
    for key,expected in cases.items():
        if task not in (key,'all'):continue
        try:actual=globals()[key]()
        except NotImplementedError:raise SystemExit('请先完成 '+key+' 的 TODO，再执行自检。')
        assert actual==expected,(key,actual,expected)
        print(key,'通过')
