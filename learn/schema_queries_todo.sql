-- 仅在练习文件内填写，对照 docs/database/ddl 中的正式脚本。
-- 运行时放入只读事务，退出时回滚。
BEGIN READ ONLY;
SET LOCAL search_path=drugtarget,pg_catalog;
SET LOCAL statement_timeout='8s';

-- TODO S1 用 information_schema.columns 列出 activity 的 16 个字段、类型、空值规则。
-- TODO S2 查 pg_constraint，列出 activity 的 4 个外键和复合外键各自的列。
-- TODO S3 查快照 10 的 P00533。按 aspect 计算注释行数和不同术语数。
-- 验收：合计 85 条，molecular_function 18 条。
-- TODO S4 以相同样本、相同测定类型为统计范围，汇总实验 CHEMBL674637 的 IC50。
-- 验收：原始 25 条，合格 22 条。说明为什么不能把 >100 直接当 100。
-- TODO S5 在 v_transcript_start 中找 ENST00000269305 的注释点，验证负链应使用 end_pos。
-- 验收：快照 10 结果为 7687490。
ROLLBACK;
