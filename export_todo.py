"""第五课。保留 TODO，用 VS Code 的 WSL 终端执行 .venv/bin/python export_todo.py。"""
import csv,io
from server import app
import local_db

def start1(left,right,strand):
    # TODO 1 从 GTF 的 1-based 闭区间推导注释起始点，注意负链。
    raise NotImplementedError

def overlaps(point1,start0,end0):
    # TODO 2 将 1-based 点转换成 0-based 后，判断它是否在 BED 左闭右开区间内。
    raise NotImplementedError

def read_go(data):
    # TODO 3 使用 utf-8-sig 和 csv.DictReader 解析文件，返回不重复的 annotation_id 集合。
    raise NotImplementedError

def verify():
    assert start1(100,150,1)==100 and start1(100,150,-1)==150
    assert overlaps(101,100,103) and overlaps(103,100,103)
    assert not overlaps(100,100,103) and not overlaps(104,100,103)
    local_db.start()
    with app.test_client() as client:
        path='/api/10/exports/gene/ENSG00000146648/go'
        preview=client.get(path).json
        data=client.get(path+'?format=csv').data
        assert len(preview['items'])==20
        assert len(read_go(data))==preview['total']==85
    print('全部通过')

if __name__=='__main__':
    try:verify()
    except NotImplementedError:print('先完成当前 TODO，再次运行。')
