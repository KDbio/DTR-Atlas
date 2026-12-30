# DrugTargetRNA-DB 第一课

> 本文记录原教学快照和基础模式。当前 D 盘库已扩展到 37 张表。启动、续传与资源入口以 [最新 README](README.md) 和 [第三课](全量导入学习手册.md) 为准。

**当前版本**　[启动 React 与 Flask](README.md) · [新版范式与迁移](db/normal_forms.md)。下文保留早期实施安排和练习。

**第二课已完成**　直接打开[数据库构建与范式分析](数据库构建与范式分析.md)，可独立运行建库参考版和十道新练习。

今天的目标是自己创建一个 PostgreSQL 练习库，并把 ChEMBL 样例里的靶点和组件存进去。先完成[环境配置](../WSL迁移说明.md)，以下命令都在 VS Code 的 **WSL: Ubuntu-22.04** 窗口终端运行。

课程真实样例中，`CHEMBL612444` 是有四个组件的复合物，`CHEMBL614508` 是零组件细胞系靶点。两者都应正常入库。特别注意数据粒度，`target` 一行代表一个靶点，`component` 一行代表来源定义的一个组件，`target_component` 一行代表它们之间的一次关联。

## 练习一　建开发库

编辑 [local_db_todo.py](local_db_todo.py)。填完一个 TODO 后删掉该处的 `raise NotImplementedError`。

| 顺序 | 要填什么 | 如何检查 |
|---|---|---|
| DB01 | 拼出 psycopg 使用的连接参数，参数中的数据库名可变 | DB02 完成后做下面的参数自检 |
| DB02 | 从空目录初始化实例，启用 SCRAM 密码，在 UTF-8 下保存中文 | `python local_db_todo.py init` 输出已初始化，且 `cat .local/study/pgdata/PG_VERSION` 返回主版本号 |
| DB03 | 连到维护库 `postgres`，查询目标库是否存在，只在缺失时创建 | `python local_db_todo.py start` 和 `python local_db_todo.py check` 返回 `('drugtarget_study', 55433)`。再执行一次 start，结果应一致 |

DB01 参数自检在 DB02 之后执行。只打印数据库名和端口。

```bash
python -c 'from local_db_todo import connection_options; c=connection_options("postgres"); print(c["dbname"], c["port"])'
```

预期是 `postgres 55433`。如果卡在 DB03，先读一读已有的建库骨架，留意实例启动和数据库创建分别发生在什么时候。

**想一想**　`initdb`、`CREATE DATABASE`、`CREATE TABLE` 分别创建了什么？为什么要先连到一个已存在的数据库？

## 练习二　从真实 JSON 到关系表

编辑 [catalog_todo.py](catalog_todo.py)。先做 CAT01 和 CAT02，仅处理文件里的数据。

| 顺序 | 要填什么 | 如何检查 |
|---|---|---|
| CAT01 | 对原始文件字节计算 SHA-256 | 读 `read_targets()`，确认比对哈希发生在解析 JSON 之前 |
| CAT02 | 从一条嵌套 JSON 展开靶点行、组件行和关系行 | `python catalog_todo.py inspect-pilot` 显示 12 个靶点、14 个组件、14 条关联、四组件复合物及 2 个零组件靶点 |
| CAT03 | 将三组参数批量写入对应表 | 启动练习库后，执行下方导入和查询。第二次导入应显示同一快照已导入 |
| CAT04 | 请求官方 API，读取原始响应和解析后的字典 | `python catalog_todo.py download-one` 输出 manifest 路径。打开它查看发布号、源总数、下载条数和哈希 |

```bash
python local_db_todo.py start
python catalog_todo.py import-pilot
python catalog_todo.py show
python catalog_todo.py import-pilot
```

`show` 依次输出靶点类型、靶点数和组件关联数。细胞系和生物体各有一个靶点、零条关联。复合物应有一个靶点、四条关联。查看 [001_catalog.sql](db/001_catalog.sql) 中的主键、外键和关联表。再读 `show()`，试着解释这里为什么用 `LEFT JOIN`，以及 `COUNT(c.chembl_component_id)` 和 `COUNT(*)` 会有什么差别。

完成 CAT04 后可将下载结果导入练习库。

```bash
python catalog_todo.py import-download '把这里替换成 download-one 输出的 manifest.json 路径'
python catalog_todo.py show
```

此时 `show` 展示最新快照。接口超时时，先保留离线验收结果。结束练习用 `python local_db_todo.py stop`，数据库内容会留下供下次使用。

**想一想**　如果同一个蛋白出现在两个靶点里，`component` 和 `target_component` 各增加几行？如果第三条 INSERT 失败，前两条会怎样？

参考实现保存在 `local_db.py` 和 `catalog.py`。做完本节再对照相应函数即可。发生报错时，先记下 TODO 编号、运行命令、实际输出和你的推测。下一课再沿着 `target → assay → activity → compound／document` 学实验测定的数据粒度。
