-- 首页只读取按快照和核对结果分组的小表。明细仍以 v_mapping 为准。
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_mapping_counts AS
SELECT snapshot_id, mapping_status, count(*) AS n
FROM v_mapping
GROUP BY snapshot_id, mapping_status;

CREATE UNIQUE INDEX IF NOT EXISTS mv_mapping_counts_key
 ON mv_mapping_counts(snapshot_id,mapping_status);
