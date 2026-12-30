-- 每道题只替换对应小节中带 TODO 的那一行。保留 -- [编号] 标记。
-- D1 至 D3 是练习表，使用和正式库相同的复合键原则。

-- [D1]
CREATE TABLE my_assay (
    snapshot_id bigint NOT NULL,
    assay_id text NOT NULL,
    target_id text NOT NULL,
    confidence_score smallint,
    -- TODO D1：补主键、同快照的 target 外键、置信度 0 至 9 的 CHECK。约束间用逗号。
);

-- [D2]
CREATE TABLE my_activity (
    snapshot_id bigint NOT NULL,
    activity_id bigint NOT NULL,
    compound_id text NOT NULL,
    assay_id text NOT NULL,
    standard_relation text,
    standard_value numeric,
    standard_units text,
    -- TODO D2：主键区分一次测定，两个外键分别指向正式表 compound 和 assay。允许同一分子重复测定。
);

-- [D3]
-- 这是旧模式的简化练习。完成后与 db/003_annotation.sql 的 isoform 分解对照。
CREATE TABLE my_mapping (
    snapshot_id bigint NOT NULL,
    accession text NOT NULL,
    transcript_id text NOT NULL,
    isoform_id text NOT NULL,
    -- TODO D3：四列组成主键。补两个复合外键，关联 protein 和 transcript。
);

-- [Q1]
-- 返回两列 activity_id 和 value_nm。使用 to_nm(standard_value,standard_units)。
-- 参数依次为 snapshot_id、target_id、standard_type、阈值，每处使用 %s。
-- 联结 activity 与 assay。排除可疑重复、有质量备注、非等号、非正值。阈值含等号。
-- TODO Q1：按 value_nm 和 activity_id 升序返回。

-- [Q2]
-- 结果列依次为 transcript_id、mapping_status、gene_version_differs、length(sequence)。
-- 参数依次为 snapshot_id 和 accession。没有 cDNA 的映射也要留下。
-- TODO Q2：从 v_mapping 连接 cdna，按 transcript_id 升序。

-- [Q3]
-- 返回 chembl_id 和关联数，参数为 snapshot_id。包括零组件靶点。
-- TODO Q3：从 target 连接 target_component，按 chembl_id 升序。
