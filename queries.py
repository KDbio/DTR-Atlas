"""Q1 至 Q10。SQL 在 drugtarget 搜索路径中执行，所有 ID 均为来源 ID。"""
PARAMS = dict(target="CHEMBL203", other="CHEMBL1824", compound="CHEMBL68920",
              kind="IC50", cutoff=100, accession="P00533", assay="CHEMBL674637")
QUERIES = [
    # Q1 阈值内的精确值，保留每一次测定
    """SELECT activity_id,compound_id,assay_id,value_nm FROM v_exact_eligible_activity
       WHERE snapshot_id=%(sid)s AND target_id=%(target)s AND standard_type=%(kind)s
         AND value_nm<=%(cutoff)s ORDER BY value_nm,activity_id LIMIT 50""",
    # Q2 化合物到测定、实验和文献。优先返回测定本身的文档
    """SELECT a.compound_id,a.activity_id,s.assay_id,s.target_id,s.confidence_score,
              a.standard_relation,a.standard_value,a.standard_units,d.pubmed_id,d.doi
       FROM activity a JOIN assay s USING(snapshot_id,assay_id)
       LEFT JOIN document d ON (d.snapshot_id,d.document_id)=
                               (a.snapshot_id,coalesce(a.document_id,s.document_id))
       WHERE a.snapshot_id=%(sid)s AND a.compound_id=%(compound)s ORDER BY a.activity_id""",
    # Q3 显式蛋白映射，区分转录本与基因两个层次的版本
    """SELECT c.accession,m.transcript_id,m.ref_transcript_version,m.transcript_version,
              m.translation_id,m.mapping_status,m.gene_version_differs,length(d.sequence)
       FROM target_component tc JOIN component c USING(snapshot_id,chembl_component_id)
       JOIN v_mapping m USING(snapshot_id,accession) LEFT JOIN cdna d USING(snapshot_id,transcript_id)
       WHERE tc.snapshot_id=%(sid)s AND tc.chembl_id=%(target)s AND c.component_type='PROTEIN'
       ORDER BY c.accession,m.transcript_id,m.isoform_id""",
    # Q4 同基因编码转录本
    """WITH genes AS (
          SELECT DISTINCT m.snapshot_id,m.gene_id FROM target_component tc
          JOIN component c USING(snapshot_id,chembl_component_id)
          JOIN v_mapping m USING(snapshot_id,accession)
          WHERE tc.snapshot_id=%(sid)s AND tc.chembl_id=%(target)s
            AND c.component_type='PROTEIN' AND m.mapping_status='verified')
       SELECT t.gene_id,t.transcript_id,t.version,t.is_canonical FROM genes
       JOIN transcript t USING(snapshot_id,gene_id) WHERE t.biotype='protein_coding'
       ORDER BY t.is_canonical DESC,t.transcript_id""",
    # Q5 目录与测定计数
    """SELECT chembl_id,standard_type,measurements,compounds FROM v_target_evidence_summary
       WHERE snapshot_id=%(sid)s ORDER BY measurements DESC,chembl_id,standard_type""",
    # Q6 所有靶点的注释覆盖
    """SELECT chembl_id,proteins,verified,mismatches,status FROM v_target_transcript_summary
       WHERE snapshot_id=%(sid)s ORDER BY verified DESC,chembl_id""",
    # Q7 交集
    """SELECT compound_id FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s
       AND target_id=%(target)s AND standard_type=%(kind)s
       INTERSECT SELECT compound_id FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s
       AND target_id=%(other)s AND standard_type=%(kind)s ORDER BY compound_id""",
    # Q8 差集
    """SELECT compound_id FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s
       AND target_id=%(target)s AND standard_type=%(kind)s
       EXCEPT SELECT compound_id FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s
       AND target_id=%(other)s AND standard_type=%(kind)s ORDER BY compound_id""",
    # Q9 GO 断言与不同术语分别计数
    """SELECT g.aspect,a.evidence,count(*) AS assertions,count(DISTINCT a.go_id) AS terms,
              count(*) FILTER(WHERE 'NOT'=ANY(string_to_array(a.qualifier,'|'))) AS negated
       FROM v_annotation a JOIN go_term g USING(snapshot_id,go_id)
       WHERE a.snapshot_id=%(sid)s AND a.accession=%(accession)s
       GROUP BY g.aspect,a.evidence ORDER BY g.aspect,a.evidence""",
    # Q10 同一实验、同一测定类型的分布
    """SELECT count(*),min(value_nm),percentile_cont(0.5) WITHIN GROUP (ORDER BY value_nm),max(value_nm)
       FROM v_exact_eligible_activity WHERE snapshot_id=%(sid)s AND assay_id=%(assay)s
         AND standard_type=%(kind)s""",
]


def run_queries(conn, sid, **options):
    params = {**PARAMS, **options, "sid": sid}
    return [conn.execute(query, params).fetchall() for query in QUERIES]
