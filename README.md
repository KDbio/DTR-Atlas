# DTR Atlas · 药物靶点与 RNA 注释库

[GOA 与 RNA 版本核对](docs/GOA与RNA版本核对.md) · [本轮验收](docs/database/验证/GOA-RNA回归.txt) · [重建及升级](docs/部署与验收.md)

快照 10 在 12,325 个蛋白编号中检得 649,278 条 QuickGO 证据，另有 1,634 条仅见于 UniProt 的摘要。24,467 条版本不一致的转录本已对照 Ensembl 115 和 116 的 cDNA 与蛋白序列。先在「RNA 转录本」查询 ENST00000420316.7，打开「RNA 与蛋白映射」核对版本，在批量下载中选择同名分组获取四个校验值。公开仓库提供代码、教学样例、核对清单与测试结果，全量数据保存在本地。

[关联检索与批量下载](docs/关联检索与批量下载.md) · [范式与迁移](docs/database/范式核对.md) · [20 项全量回归](docs/database/验证/全量回归.txt) · [浏览器验收](docs/database/验证/正式部署验收.txt)

查询化合物、基因、RNA、蛋白质或靶点，在结果下方切换关联数据。勾选多个同类对象下载 ZIP，单个对象的大结果可分份下载。已有 011 或 012 库先查阅[升级步骤](docs/部署与验收.md)。

[分子表征与下载](docs/分子表征.md) · [50 表范式核对](docs/database/范式核对.md) · [实库验收](docs/database/验证/分子表征验收.json)

从「GO 关联」打开 GO:1900087，选择 P00533 后查看 RNA 或关联化合物。打开「指纹与向量」可下载 JSON。目录快照 10 中有 2,897,802 个化合物编号具备 2,048 位 Morgan 指纹和 64 维 PCA 结构向量。

[P05 专项验收](docs/P05/README.md) · [21 项测试对照](docs/P05/测试矩阵.md) · [39 项自动测试和浏览器回归](docs/结项回归.txt)

统计比较页支持两靶点的覆盖比较和单实验同指标分布。候选集合按成员分页，CSV 按证据跨页导出。全量库可运行 .venv/bin/python verify_p05.py 复现核对。正式报告另附 QMD、图片与 PDF。

[蛋白序列与 ESM-2](docs/蛋白序列与去重.md) · [序列验证](docs/序列验收.txt) · [原 45 表回归](docs/序列回归.txt)

[React 前端导读](frontend/README.md) · [React 验收](docs/React验收.txt) · [JSX 练习](learn/react_download_todo.jsx)

[正式部署与验收](docs/部署与验收.md) · [OpenAPI](docs/API说明.md) · [数据库附件](docs/database/设计说明.md) · [TODO 学习版](learn/第六课-部署与接口.md)

现有全量库用 `bash start.sh`。独立源码包用 `.venv/bin/python deploy/pilot.py` 临时重建教学库。

[GO 和 TSS 下载接口](docs/API说明.md) · [原始样例与使用说明](samples/可行性验证/数据来源与使用说明.md)

打开「数据下载」可按基因、靶点或蛋白导出 GO 注释和 TSS 实验峰。使用 .venv/bin/python export_todo.py 练习。

[全量验收与检索练习](全量验收与检索练习.md) · [检索 TODO](search_todo.py) · [全量测试](test_full.py)

## 在 VS Code 的 WSL 窗口开始

```bash
cd ~/projects/drugtargetrna/drugtargetrna-backend
source .venv/bin/activate
bash start.sh
```

打开终端打印的本机地址。每次默认分配一个空闲端口，30 分钟自动停止，Ctrl+C 可提前结束。按需运行 `bash start.sh --minutes 10`。网页关闭不影响数据作业。首次初始化账号才需要 `python server.py --init`。普通浏览无需登录，管理员与 reader 的登录信息保存在权限为 600 的 `.local/web-accounts.txt`。在私人终端用 `cat .local/web-accounts.txt` 查看，不要提交到仓库。

## 重启后

Ubuntu 的临时挂载不会跨 WSL 关机保留。若提示未挂载，在上述目录执行以下命令。第一条只把已经存在的 D 盘镜像挂回当前 Linux 会话。用 sudo 时输入你的 Ubuntu 密码。

```bash
sudo bash mount_data.sh
python progress.py --resume
bash start.sh
```

`--resume` 检查现有进程、已完成分块和入库进度。没有待处理任务时不重做下载。下载过程中请保持 WSL 运行。不要在 PostgreSQL 运行期间移动 D 盘镜像、直接编辑数据库文件或卸载挂载点。需要主动退出时，等导入完成后用 `python local_db.py stop`，再用 `sudo umount /mnt/dtr-db`。

## 去哪里查

| 资源 | 可以输入 | 从结果继续 |
|---|---|---|
| 药物与化合物 | GEFITINIB、CHEMBL939 | 查看作用机制，点 CHEMBL203 进入靶点 |
| 靶点 | EGFR、P00533、CHEMBL203、物种名 | 查看关联分子、活性测定、RNA 和 GO |
| RNA 转录本 | ENST00000275493、EGFR、P00533 | 看物种、装配、坐标和翻译产物，选择“仅关联靶点蛋白” |
| 功能与 GO 注释 | GO:0007166、P00533、英文术语 | 查看证据、蛋白功能和所属靶点 |
| 活性测定 | 32260、CHEMBL203、分子或实验编号 | 点测定编号查看发表值、标准值、同实验分布与文献 |

右上角快照选择器可以切换 ChEMBL 37 目录与教学样例。快照 #10 已完成导入，共有 24,527,044 条测定。快照 #1 有 25 条真实测定供演示。普通用户可检索、查看和导出本页 CSV。管理员还可在有合格测定的靶点详情创建候选集合，编辑本人集合的理由并查看操作日志。网页限本机课程演示。

- [全量任务、数据说明和学习路线](全量导入学习手册.md)
- [七题 TODO](bulk_todo.py)
- [初始样例建库与范式分析](数据库构建与范式分析.md)
- [当前数据表扩展](db/006_bulk.sql)
- [React 主页](frontend/src/index.html) · [交互逻辑](frontend/src/main.jsx) · [样式](frontend/src/style.css) · [检索接口](resource_api.py)

运行 `python -m unittest test_db test_web test_bulk test_full test_exports` 验证数据库、两级权限和断点恢复。前三个模块使用独立随机库，后两个模块只读全量快照。
