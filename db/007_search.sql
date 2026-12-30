-- 全量目录的查询索引。拒绝明细不授予网页用户。
CREATE OR REPLACE VIEW v_rejection_counts AS
SELECT snapshot_id, split_part(record_key, ':', 1) AS origin, count(*) AS rejected
FROM import_reject GROUP BY 1,2;

CREATE INDEX IF NOT EXISTS gene_symbol_search ON gene(snapshot_id,upper(symbol));
CREATE INDEX IF NOT EXISTS transcript_translation ON transcript(snapshot_id,translation_id)
 WHERE translation_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS compound_has_name ON compound(snapshot_id,compound_id) INCLUDE(name)
 WHERE name IS NOT NULL;
CREATE INDEX IF NOT EXISTS activity_by_assay_id ON activity(snapshot_id,assay_id,activity_id);
CREATE INDEX IF NOT EXISTS activity_exact_nm ON activity(snapshot_id,assay_id,standard_type,to_nm(standard_value,standard_units))
 INCLUDE(activity_id,compound_id)
 WHERE standard_relation='=' AND potential_duplicate IS FALSE AND data_validity_comment IS NULL
 AND to_nm(standard_value,standard_units)>0 AND standard_value<'Infinity'::numeric;
