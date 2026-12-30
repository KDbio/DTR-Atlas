"""DTR 第六课 · 在副本中做题。此文件不启动服务，不连接业务库。"""
import csv,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def bind_address(port):
    """D1 只接受 1024 至 65535 的整数，返回只能从本机访问的 (host,port)。"""
    # TODO 1 为什么不能填 0.0.0.0？布尔值也不能当端口。
    raise NotImplementedError

def translate(path):
    """D2 把 /api/v1/ 后的操作交给 Flask 原路由，保留路径里的快照号。"""
    # TODO 2 只处理开头的固定前缀，不要把任意位置的 v1 替换掉。
    raise NotImplementedError

def requirements(spec):
    """D3 从 OpenAPI 中读出创建候选集需要的 header 名与会话方案名。"""
    # TODO 3 返回 (头名, 方案名)。从 paths 和 security 中取，不要写死。
    raise NotImplementedError

def go_params(spec):
    """D4 从下载操作读取 GO 分类的 enum，返回集合。"""
    # TODO 4 找到 aspect 对应的参数，查看其 schema。
    raise NotImplementedError

def parents(rows,table):
    """D5 找出关系模式.csv 中某一张表引用的全部父表，返回集合。"""
    # TODO 5 区分外键和逻辑关联。不要把空字符串当作父表。
    raise NotImplementedError

def eligible(record):
    """D6 判断标准值已经是 nM 的一行是否为合格精确值。"""
    # TODO 6 关系符要为 =，明确非重复，质量备注为 None，单位为 nM，有限且大于 0。
    # 真实后端还支持其他可换算单位。可使用 Decimal 和 is_finite。
    raise NotImplementedError

def run(task):
    spec=json.loads((ROOT/'docs/openapi.json').read_text())
    with (ROOT/'docs/database/关系模式.csv').open(encoding='utf-8-sig') as f:tables=list(csv.DictReader(f))
    if task=='D1':
        assert bind_address(23001)==('127.0.0.1',23001)
        for bad in [80,65536,False,'8080']:
            try:bind_address(bad)
            except ValueError:continue
            raise AssertionError('非法端口应抛 ValueError')
    elif task=='D2':
        assert translate('/api/v1/10/resources')=='/api/10/resources'
        assert translate('/api/v1/admin/log')=='/api/admin/log'
        assert translate('/web/api/v1/file')=='/web/api/v1/file'
    elif task=='D3':assert requirements(spec)==('X-DTR','localSession')
    elif task=='D4':assert go_params(spec)=={'biological_process','cellular_component','molecular_function'}
    elif task=='D5':
        assert parents(tables,'activity')=={'assay','source_file','compound','document'}
        assert parents(tables,'dataset_snapshot')==set()
    elif task=='D6':
        row=dict(standard_units='nM',standard_value='41',standard_relation='=',potential_duplicate=False,data_validity_comment=None)
        assert eligible(row)
        for bad in [dict(standard_units='uM'),dict(standard_relation='>'),dict(standard_value='Infinity'),dict(standard_value='0'),dict(potential_duplicate=None),dict(data_validity_comment='warning')]:
            assert not eligible({**row,**bad})
    else:raise SystemExit('题号 D1 至 D6，或 all')
    print(task,'通过')
if __name__=='__main__':
    arg=sys.argv[1] if len(sys.argv)>1 else 'D1'
    for task in (['D'+str(i) for i in range(1,7)] if arg=='all' else [arg]):
        try:run(task)
        except NotImplementedError:print(task,'待填写')
