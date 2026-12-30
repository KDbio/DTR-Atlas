SET search_path=drugtarget,pg_catalog;
SELECT a.activity_id,a.compound_id,s.target_id,a.assay_id,a.published_type,a.published_relation,
        a.published_value,a.published_units,a.standard_type,a.standard_relation,a.standard_value,a.standard_units,
        to_nm(a.published_value,a.published_units),v.value_nm,a.document_id,s.document_id
        FROM activity a JOIN assay s USING(snapshot_id,assay_id)
        LEFT JOIN v_exact_eligible_activity v USING(snapshot_id,activity_id)
        WHERE a.snapshot_id=10 AND a.activity_id IN (32260,31863,2256993,108863,2896194) ORDER BY a.activity_id;
SELECT a.standard_type,count(*),count(distinct a.assay_id),count(e.activity_id)
        FROM activity a JOIN assay s USING(snapshot_id,assay_id)
        LEFT JOIN v_exact_eligible_activity e USING(snapshot_id,activity_id)
        WHERE a.snapshot_id=10 AND a.compound_id='CHEMBL939' AND s.target_id='CHEMBL203'
        GROUP BY GROUPING SETS ((a.standard_type),()) ORDER BY 2 DESC;
SELECT count(*),count(v.value_nm),avg(v.value_nm)
          FROM activity a LEFT JOIN v_exact_eligible_activity v USING(snapshot_id,activity_id)
          WHERE a.snapshot_id=10 AND a.activity_id=31863;
