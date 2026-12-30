-- Run as a read-only query with the drugtarget schema available.
-- Reconstruct the two constrained columns and compare bags, including duplicates.
WITH e_core AS (SELECT experiment,term_id FROM drugtarget.tss_experiment),
     t_core AS (SELECT snapshot_id,file_label,experiment,genome_annotation,md5sum FROM drugtarget.tss_track),
     e_restore AS (SELECT experiment,term_id,'RAMPAGE'::text AS assay FROM e_core),
     t_restore AS (SELECT snapshot_id,file_label,experiment,'GRCh38'::text AS assembly,genome_annotation,md5sum FROM t_core),
     ediff AS ((TABLE drugtarget.v_tss_experiment EXCEPT ALL TABLE e_restore)
               UNION ALL (TABLE e_restore EXCEPT ALL TABLE drugtarget.v_tss_experiment)),
     tdiff AS ((TABLE drugtarget.v_tss_track EXCEPT ALL TABLE t_restore)
               UNION ALL (TABLE t_restore EXCEPT ALL TABLE drugtarget.v_tss_track))
SELECT 'tss_experiment' AS relation,(SELECT count(*) FROM e_core) AS rows_checked,count(*) AS differences FROM ediff
UNION ALL SELECT 'tss_track',(SELECT count(*) FROM t_core),count(*) FROM tdiff;
