## 3　第三范式与 BCNF 的逐表检查

> 本文记录原教学快照和基础模式。当前 D 盘库已扩展到 37 张表。启动、续传与资源入口以 [最新 README](../README.md) 和 [第三课](../全量导入学习手册.md) 为准。

**结论**　在以下业务依赖下，最终 32 张基础表全部达到 3NF。按声明的函数依赖推导，每张表的非平凡依赖均由超键决定，因而在此模型下也符合 BCNF。这里分析的是执行全部迁移后的关系模式。视图、原始文件和未迁移的旧版 DDL 不计入基础表。不能仅凭 32 个主键或一次测试通过就证明范式。

**判定方法**　第一范式要求属性取单值，第二范式排除非主属性对候选键一部分的依赖。第三范式要求每个非平凡函数依赖 X → A 中，X 是超键或 A 为主属性。BCNF 进一步要求 X 一定是超键。下表的每一个候选键都决定本行其余属性。没有非键列的关联表也需检查键的子集是否决定其余键列。本模型允许多对多配对。4NF、5NF 还涉及多值依赖和连接依赖，本项目未逐表证明。

### 3.1　业务假设

- S 表示 snapshot_id，U 表示 owner_name，R 表示 request_key。ChEMBL、Ensembl、UniProt 与 GO 的属性按快照保留历史，同一外部编号允许跨快照变化。dataset_snapshot 的指纹在本系统中唯一标识一次目录内容，文件标签可跨快照复用。
- 活性的一行表示一次测定，发表字段和来源标准字段分别作为来源事实。单位转换是查询逻辑，不额外存 value_nm。实验文献和测定文献允许不同。分子和实验同一组合可重复测定。
- 同一快照内每个分类编号取一个物种显示名、每个异构体属于一个蛋白、每个翻译产物收一个版本。转录本方向按原始转录本记录，未规定由 gene_id 单独决定。原始比对字段属于一次异构体与转录本交叉引用，不能用当前版本覆盖，也不假定不同引用一律报告相同版本。
- 文件标签表示该条事实的来源，每个父实体的子记录可来自不同文件。注释限定表达式、原始变体描述、完整序列和功能文本均作为一个值，引用文献逐条拆分。GO 证据缩写和 ECO 编号保留来源配对，不设一一对应字典。若项目以后规定某一代码唯一确定另一代码，应单建字典。GO 注释 ID 作为不透明来源标识。
- 每个候选规则归属一个快照与用户，名称在该域内唯一。请求键只在所有者下唯一，各集合允许复用规则。同一集合可包含多个化合物和多个测定。审计记录是事件事实，不能用账号或请求号推断事件时间和修改内容。业务决定因素来自允许的所有合法状态，样例中偶然相等的字段不构成业务规则。

### 3.2　逐表候选键与决定的事实

表中括号内是一个完整的候选键。除另列的替代键外，当前模型没有其他非平凡依赖的最小决定因素。最后一列是依照这些规则推导出的结果。

| 表 | 候选键 | 决定的事实 | 范式 |
|---|---|---|---|
| dataset_snapshot | (S) 或 (manifest_sha256) | 目录来源版本、范围、导入时间和另一标识 | BCNF |
| source_file | (source_file_id) 或 (S, file_label) | 文件地址、哈希和获取时间 | BCNF |
| taxon | (S, taxon_id) | 物种名称 | BCNF |
| target | (S, chembl_id) | 名称、类型、分类 ID、无编号时的原始名、文件标签 | BCNF |
| component | (S, chembl_component_id) | 组件类型、登录号和描述 | BCNF |
| target_component | (S, chembl_id, chembl_component_id) | 该配对的关系 | BCNF |
| compound | (S, compound_id) | 分子名称、结构、阶段、来源 | BCNF |
| document | (S, document_id) | 标题、文献标识、期刊、年份、来源 | BCNF |
| assay | (S, assay_id) | 靶点、实验文献、类型、置信度、描述、来源 | BCNF |
| activity | (S, activity_id) | 分子、实验、测定文献、原始与标准数值、质量、来源 | BCNF |
| protein | (S, accession) | 名称、分类、功能、来源 | BCNF |
| gene | (S, gene_id) | 版本、符号、物种、装配、区域、来源 | BCNF |
| transcript | (S, transcript_id) | 父基因、转录本版本、类型、坐标、方向、翻译 ID、来源 | BCNF |
| translation | (S, translation_id) | 翻译产物版本 | BCNF |
| cdna | (S, transcript_id) | 序列与来源 | BCNF |
| isoform | (S, isoform_id) | 蛋白登录号 | BCNF |
| protein_transcript_map | (S, isoform_id, transcript_id) | 交叉引用报告的基因、转录本和产物版本等证据 | BCNF |
| go_term | (S, go_id) | 术语名称、类别、弃用标志、来源 | BCNF |
| annotation | (S, annotation_id) | 蛋白、术语、证据、限定关系、机构、日期、来源 | BCNF |
| annotation_reference | (S, annotation_id, reference_id) | 仅存引用配对 | BCNF |
| enrichment_record | (S, chembl_component_id, provider) | 指定来源的处理状态 | BCNF |
| batch_manifest | (batch_key) | 清单指定的 UniProt 和 Ensembl 版本 | BCNF |
| import_batch | (S, batch_key) | 该批次在本快照的入库时间 | BCNF |
| import_reject | (S, batch_key, file_label, record_key) | 本次拒绝原因 | BCNF |
| app_user | (username) | 业务角色 | BCNF |
| credential | (username) | 当前密码哈希 | BCNF |
| web_session | (token_hash) | 登录用户、到期时间 | BCNF |
| selection_rule | (S, U, rule_name) | 目标、测定类型、上限 | BCNF |
| candidate_set | (U, R) | 快照、规则名、集合名、请求摘要、版本和归档时间 | BCNF |
| candidate_member | (U, R, compound_id) | 理由和审核状态 | BCNF |
| candidate_member_evidence | (U, R, activity_id) | 仅存关联 | BCNF |
| audit_log | (event_id) | 操作人、对象、动作、时间、前后值 | BCNF |

### 3.3　按课程要求展开两张表

**assay** 的函数依赖为 (S, assay_id) → target_id, document_id, assay_type, confidence_score, relationship_type, description, variant_description, file_label。S 内有多个实验，单独的实验编号不能确定跨版本属性，因此非主属性完整依赖复合候选键。靶点名称与文献标题分别由 target 和 document 维护。如果复制标题到 assay，就会有 (S, document_id) → title，且同一文献可有多个实验，因而违反 3NF。当前表中不存在这条依赖，列出的所有决定因素均是超键。

**transcript** 的函数依赖为 (S, transcript_id) → version, gene_id, biotype, is_canonical, start_pos, end_pos, strand, translation_id, file_label。仅凭 S 或仅凭 transcript_id 均无法决定快照中的记录。当前翻译版本放在 translation 中，因此 (S, translation_id) → version 只在该表中成立，决定因素是该表候选键。基因符号、装配另存 gene。上述设计排除了部分依赖和所列的传递依赖。若一项新的数据标准要求方向完全由基因决定，应将 strand 移入 gene 后重新评估。

### 3.4　如何修复旧版反例

1. **来源与物种**　target 改用 (S, file_label) 复合外键，不再复制全局文件编号，消除了 source_file_id → S。分类名称移到 taxon，无分类编号的原始名称用检查约束保证仅在 taxon_id 为空时记录。v_target 负责还原展示。
2. **映射**　异构体归属由 isoform 管理。这样 (S, isoform_id) → accession 不会出现在以三列为键的映射表中。v_mapping 通过连接重建蛋白与转录本版本核对结果。Ensembl 当前翻译版本单独由 translation 管理。
3. **批次**　batch_key 是清单哈希，清单决定其发布版本，不依赖导入到哪一个 S。把版本列移到 batch_manifest 后，import_batch 只记录具体入库事件。
4. **候选集合**　旧版 (U, R) → S 在成员和证据表中造成部分依赖。新版本仅在 candidate_set 保留 S。由 (S, activity_id) → compound_id 得到证据对应分子，因此证据表也无需保留 compound_id。用候选集合和测定表连接即可在 v_member_evidence 中精确恢复。触发器在插入时查验成员与测定归属，禁止改变相关身份或物理删除相应父记录。允许修订理由。今后若需移除成员，应设计专用事务重新验证相关证据。
5. **权限**　会话只存令牌摘要、用户名和到期时间。每次请求都连接 app_user 检查当前角色，避免从会话中的角色副本取得过期权限。

### 3.5　用 SQL 对照实际模式

在 drugtarget 搜索路径下运行下列查询。第一条核对主键与唯一约束，第二条返回无法还原或缺少集合成员的证据，预期为零行。检查约束、旧库迁移和回归用例能发现实现错误，无法代替上述业务依赖分析。

```sql
SELECT conrelid::regclass AS relation_name, pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE connamespace = 'drugtarget'::regnamespace AND contype IN ('p','u')
ORDER BY 1;

SELECT e.* FROM candidate_member_evidence e
LEFT JOIN v_member_evidence v USING(owner_name,request_key,activity_id)
LEFT JOIN candidate_member m USING(owner_name,request_key,compound_id)
WHERE m.compound_id IS NULL;
```
