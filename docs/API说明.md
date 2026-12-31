# DTR Atlas 接口手册

[OpenAPI 3.1 JSON](openapi.json) · [26 组示例](api-examples.json) · [集成测试](../deploy/verify.py) · [验收日志](结项回归.txt)

在当前 WSL 项目执行 `bash start.sh`。同一个网站的 `/openapi.json` 提供接口定义。相对服务地址为 `/api/v1`。v1 表示接口版本，sid 表示数据快照。当前本机教学数据为 1，目录数据为 10。其他实例先查询 snapshots，避免把快照号写死。业务 API 使用 JSON，显式请求 CSV、FASTA、NPZ 或 ZIP 时返回下载文件。

## 一分钟验收

在另一个 WSL 终端粘贴下面的命令。输入本次输出的完整地址，包含 http 和端口。最后一个命令读取响应并计数，在内存中校验下载，无需另存到系统盘。

```bash
read -rp '本次网站地址 ' URL
API="${URL%/}/api/v1"
curl -fsS "$API/health"
curl -fsS "$API/10/go-context?go=GO:1900087&protein=P00533&branch=compounds"
curl -fsS "$API/10/molecule-features/CHEMBL939"
curl -fsS "$API/snapshots"
curl -fsS "$API/10/find/targets?q=CHEMBL203&page=1"
curl -fsS "$API/10/export-objects?q=EGFR"
curl -fsS "$API/10/exports/target/CHEMBL203/go?aspect=molecular_function"
curl -fsS "$API/10/exports/gene/ENSG00000141510/tss?hits=1&format=csv" | python3 -c 'import sys,io,csv; print(sum(1 for row in csv.DictReader(io.TextIOWrapper(sys.stdin.buffer,encoding="utf-8-sig"))))'
```

## 操作索引

路径均省略上面的 API 前缀。未标注权限的查询开放给普通用户。示例文件按方法加完整路径检索，response 为响应体，request 为写入体。写入示例与日志示例采用演示内容，登录占位值无法用于认证。

|方法与路径|用途与关键参数|
|---|---|
|GET /{sid}/go-context|go 填 GO 编号，protein 可选，branch 为 rna 或 compounds，page 从 1 开始。每页 20 条，未指定蛋白时按登录号排序取首个关联蛋白。排除明确带 NOT 的注释。未提供限定词的记录保留，无法据此确认正向关系。|
|GET /{sid}/related/{kind}/{oid}|从稳定编号查询十组关联。group 选单组或 core、evidence，page 从 1 起。|
|POST /{sid}/batch|按同类编号列表导出 ZIP，可选 part 下载指定部分。|
|GET /{sid}/molecule-features/{cid}|按快照与分子编号取 SMILES、指纹置位列表和 64 维 PCA 向量。未编码时 features 为空，未知编号返回 404。|
|GET /{sid}/sequences|蛋白质序列目录，q 为 accession、符号或描述，mode 可为 all、long、shared，page 从 1 开始，每页 20 条|
|GET /{sid}/sequences/{accession}|默认 JSON，format=fasta 下载原始序列，format=npz 下载模型数据。示例 /api/v1/10/sequences/P00533?format=fasta|
|GET /health|检查应用及数据库连接|
|GET /session|当前身份，未登录按 reader 处理|
|POST /login|username 与 password，成功设置会话|
|POST /logout|发送空对象，撤销会话|
|GET /snapshots|发布号、范围、快照号|
|GET /{sid}/resources|资源数量、补充状态、拒绝统计|
|GET /{sid}/overview|兼容旧入口，教学与目录的结果结构不同|
|GET /{sid}/find/{kind}|targets、drugs、genes、proteins、activity、rna、go，支持 q、type、page。每页 20 行，按 more 翻页。页码为 1 到 5,000,000|
|GET /{sid}/targets/{tid}|靶点详情，测定列表每页 100 行，offset 从 0 起。max_nm 配合 measure 使用|
|GET /{sid}/activities/{aid}|单条测定、文献和可用时的同实验分布|
|GET /{sid}/compound/{cid}|化合物、作用机制|
|GET /{sid}/protein/{accession}|蛋白功能及靶点|
|GET /{sid}/sets|按 q、target、measure、cid、page、size 获取未归档成员及全部证据，读权限共享。响应改为含 items、total、page、size、more 的对象。format=csv 导出筛选后所有页，空结果 404，超过 20,000 条证据返回 413|
|GET /{sid}/compare|a、b、measure 必填。按 max_nm、group、page、size 比较两侧满足条件的分子覆盖|
|GET /{sid}/distribution|assay、measure 必填。cid、units、min_nm、max_nm 和分页可选。分箱及离散中位数基于所有匹配行|
|POST /admin/{sid}/sets|管理员按阈值创建集合，所有者和请求键共同标识，重复提交同一内容可重试|
|PATCH /admin/sets/{key}|管理员修改本人集合中指定分子的理由，须传当前 version|
|GET /admin/log|管理员按 actor、action、page、size 检索，按事件倒序，默认 20 条，上限 100 条|
|GET /{sid}/export-objects|q 为精确标识或符号，最多列出 50 个对象|
|GET /{sid}/exports/{kind}/{oid}/{mode}|gene、protein 或 target，模式 go 或 tss。默认每页 20 行，format=csv 下载全部匹配行，单次上限 20,000 行|

带版本的 Ensembl 基因、转录本和翻译产物编号按快照内版本核对。未匹配的检索返回空列表，单对象接口返回 404，批量接口记录缺失编号。靶点、蛋白、GO、序列在 match=auto 下优先按蛋白登录号或基因符号匹配，match=text 可查名称。标准单位区分大小写，KD 和 Kd 按来源拼写分别查询。页码越界时返回空页，未知或重复的筛选参数返回 400。查询及 ZIP 在一个请求内按只读一致性快照执行。

GO 用 aspect 区分 biological_process、molecular_function 和 cellular_component。TSS 用 hits=1 只保留同链峰重叠。CSV 使用带 BOM 的 UTF-8。点位和峰区间的坐标制见[数据库说明](database/设计说明.md)。网页列表的本页下载与数据下载页的全部匹配下载范围不同。

## 登录、更新与错误

网页使用同源请求。所有 POST 和 PATCH 请求发送 JSON 对象、Content-Type 为 application/json、请求头 X-DTR 为 1。浏览器发送的 Origin 必须和入口一致。登录后自动携带 HttpOnly、SameSite=Strict 的 dtr_local Cookie，最长 4 小时。端口变化不会隔离同一主机上的 Cookie，演示完先点退出登录，再关闭服务。测试脚本会建立临时库及一次性凭证，不用把真实密码写进命令、文档或截图。

例如创建集合时提交 `{"key":"study-2026","name":"课堂核对","target":"CHEMBL203","kind":"IC50","cap":100,"reason":"查看文献"}`，cap 单位为 nM。修改示例为 `{"version":1,"compound":"CHEMBL68920","reason":"核对来源"}`。先从实际成员列表取 compound 与 version。遇到版本冲突先重读集合并核对他人修改。

业务错误的 JSON 结构为 `{"error":"错误说明"}`。400 表示参数或请求体错误，401 为登录失败，403 为权限或请求来源等校验失败，404 为资源不存在或无可导出的 CSV，409 为键或版本冲突，413 为请求体或导出量超限，429 为登录过于频繁，503 为查询超时或暂不可用。Nginx 的请求体上限为 32 KiB。进程退出后的连接失败没有 HTTP 状态码。

## 同步接口

从项目根目录运行 `.venv/bin/python backend/make_openapi.py`。生成器在本机读取已导入的快照 1 和 10，将方法与 Flask 注册路由逐项比对，校验规范及样例后更新 JSON。运行 `.venv/bin/python deploy/verify.py` 复查实际 Nginx 入口、权限、响应结构及浏览器下载。单独的教学库只用于学习和小规模重建，不包含快照 10。

作用机制按分子、靶点、作用类型和描述合并展示，source_ids 保存各来源编号。详见[序列与去重](蛋白序列与去重.md)。

## 关联检索与下载

使用 find/genes 或 find/proteins 按关键词检索基因和蛋白。相关对象使用 compound、target、gene、protein、rna 五种 kind。related 每组每页 10 条，按组读取 more。POST batch 需同源 JSON 及 X-DTR 请求头，值为 1。参数 kind、ids、groups 必填。单编号且单分组时可加整数 part，从 1 开始，每份最多 1,000 条。响应头 X-Row-Count 给出条数，X-Missing-Ids 给出未匹配编号，X-Empty-Ids 给出存在但所选分组为空的编号，分份时 X-Has-More 指示是否还有数据。[下载示例和分组含义](关联检索与批量下载.md)。

## GO 证据与 RNA 比对

GO 预览、CSV 和 ZIP 使用同一筛选规则。gene_product_id 保留异构体或加工产物后缀，evidence_source 区分 QuickGO 与 UniProt DR。qualifier 中的 NOT 表示否定，原始证据可下载，正向关联页面会排除该条记录。证据代码缺失时以 ECO 编号和原始参考为准。

在 RNA 转录本查找 ENST00000420316.7，打开「RNA 与蛋白映射」。批量下载时选择 mappings，解压后查看 mappings.csv。ref_transcript_version 和 transcript_version 分别为 6 和 7。mapping_status 保留 version_mismatch，sequence_check 为 rna_changed_same_protein。old_cdna_sha256 和 new_cdna_sha256 不同，old_peptide_sha256 和 new_peptide_sha256 相同。未参与两版核对的记录保留空值。[核验依据与数据范围](GOA与RNA版本核对.md)。
