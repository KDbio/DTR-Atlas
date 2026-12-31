# DTR Atlas 的 GOA 数据与 RNA 版本核对

**快照 10** 已逐一检索蛋白目录的 12,325 个编号。12,106 个编号有 QuickGO 注释，219 个在本次返回中没有命中。全部 24,467 条转录本版本差异均已查明。在 Ensembl 115 和 116 两版归档中，它们的 cDNA 序列有变化，所对应的翻译产物氨基酸序列相同。

[来源校验值与实库计数](database/验证/GOA-RNA.json) · [测试结果](database/验证/GOA-RNA回归.txt) · [数据库设计](database/设计说明.md) · [专项测试](../test_goa.py)

## 如何查一条记录

1. 在「功能与 GO 注释」搜索 **P00533**，打开蛋白的 GO 证据。在「数据下载」按该蛋白导出 GO CSV，共 969 行。仅选择分子功能后为 659 行。一个术语可以有多个实验依据，术语计数应按 go_id 去重。
2. 在「RNA 转录本」搜索 **ENST00000420316.7**，查看「RNA 与蛋白映射」。旧引用指向 .6，本地 Ensembl 116 收录 .7，二者都对应 P00533-2。以 .6 精确搜索时不会返回 .7。需要检索当前版本时，可用无版本号的稳定编号。
3. 批量下载选择「RNA 与蛋白映射」，打开 ZIP 内的 mappings.csv。对照旧版和新版的 old_cdna_sha256、new_cdna_sha256、old_peptide_sha256、new_peptide_sha256。在本例中前两列不同，后两列相同。该结论限定于两个发布版本的对应序列，不能据此推断 RNA 调控或表达水平没有变化。

## GO 证据如何入库

来源为 [EBI QuickGO](https://www.ebi.ac.uk/QuickGO/api/) 的 annotation/search、downloadSearch 和 about 接口，服务返回注释时间戳 2026-07-28 10:08。[GO Basic](https://current.geneontology.org/ontology/go-basic.obo) 文件的版本为 2026-07-26。

|核对项|快照 10 实测|
|---|---:|
|原有蛋白记录及额外 ChEMBL 蛋白组件编号|12,110 + 215|
|额外组件中查得的蛋白与证据|27 个、268 条|
|最终 TSV 文件数|117|
|返回行数及完全重复行数|649,451 行、173 行|
|入库的 GOA 证据及参考关系|各 649,278 条|
|仅有 UniProt DR 摘要的记录|1,634 条|
|网页与下载的注释总数|650,912 条|
|不同的蛋白主编号与 GO 术语组合|273,292 组|
|不同 GO 术语|17,025 个|

按登录号分批请求，每批独立对照 numberOfHits 与 TSV 行数。预估超过 9,500 行的批次拆为两批，子批总行数必须等于父批。下载前后校验服务版本。逐行复核蛋白、物种、GO 类别和术语有效状态。按完整 14 列原文计算 SHA-256，只折叠完全重复的行。注释编号、文件名、源行号和文件校验值可追溯到下载文件。

原来的 233,376 条 UniProt DR 摘要保存在 annotation 中。网页、下载和课程查询 Q9 使用 v_annotation。同一快照的蛋白主编号与 GO 术语已有 QuickGO 明细时，隐藏对应摘要，避免两次计数。1,634 条未匹配的摘要保留来源标签，不补造日期、限定词或引用。5 条 QuickGO 记录缺少短证据码，保留其 ECO 编号。

保留 893 条明确否定的记录，GO 正向关联查询排除标有 NOT 的证据。保留 1,032 条带产物后缀的记录，可按 A2AJ88-1 等完整产物编号检索。关联页按蛋白主编号展示 RNA 候选，不把某个异构体的专属证据推广到全部转录本。一个编号没有命中 QuickGO 也不能解释为否定证据。

## 哪些版本差异已解决

|映射类别|条数|处理方式|
|---|---:|---|
|引用与本地版本一致|13,645|保留原来核对结果，本次未重复比较序列|
|人 GRCh38 版本不同|22,872|cDNA 不同，翻译产物一致|
|小鼠 GRCm39 版本不同|1,595|cDNA 不同，翻译产物一致|
|合计|38,112|版本不同且未能判定的记录为 0|

对照 [Ensembl 115](https://ftp.ensembl.org/pub/release-115/fasta/) 和 [116](https://ftp.ensembl.org/pub/release-116/fasta/) 的 8 个 FASTA 归档。先按官方 CHECKSUMS 校验文件，再核对物种、基因、转录本与翻译产物的编号和版本，最后按记录串接序列行计算 SHA-256。结果为 97,868 条序列摘要。若归档缺记录、编号冲突或版本不匹配，导入器停止提交。

[稳定编号与版本](https://www.ensembl.org/info/genome/stable_ids/index.html)分列保存。原始 mapping_status 保留 version_mismatch，单独由 v_checked_mapping 给出 sequence_check。已核对的差异显示为「RNA 已变，蛋白一致」。新版序列仍按 .7 等真实编号检索。项目没有将旧版和新版强行合并，也没有判定变异所在的具体区间或生物学效应。

## 在 WSL 中复核与重建

在项目后端目录，确认 D 盘数据卷已挂载，数据库为完成 ChEMBL、UniProt、Ensembl 与转录本映射的目录库。教学快照 1 只用于课程示例。数据文件写入项目配置的 D 盘数据目录下的 GOA-RNA/raw，本次约 1.3 GiB。数据库结构见 [013 迁移](../db/013_goa_rna.sql)，普通网站用户只有读取视图的权限。

```bash
# 仅首次下载 QuickGO 和 GO Basic。已有 manifest.json 时跳过这条命令
.venv/bin/python fetch_goa.py

# 首次运行会获取 Ensembl 归档。默认检查后回滚
.venv/bin/python import_goa.py

# 在新的全量库中落库。对同一份文件重复运行会核对并复用已有记录
.venv/bin/python import_goa.py --apply

# 以下验收以本课程快照 1 和 10 为基准
.venv/bin/python -m unittest discover -v
.venv/bin/python backend/make_openapi.py
.venv/bin/python deploy/verify.py
.venv/bin/python deploy/verify_boundaries.py
.venv/bin/python deploy/verify_related.py
.venv/bin/python deploy/check_download_volume.py
```

原始文件、批次清单和账号仅存本地。公开验收附件记录 117 个批次的校验值与行数，以及 8 个 Ensembl 文件的 URL 和校验值。QuickGO 与 GO Basic 在线版本会更新，未来重新下载的结果可能不同。精确复现本次快照需要保留原始归档及 manifest.json，使用新发布版本时应建新快照并分别保存来源目录。
