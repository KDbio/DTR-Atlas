-- Run under drugtarget search_path. For an existing v11 instance use upgrade_012.py.
-- Do not discard a non-empty cache until the migration has verified it row by row.
DO $$
BEGIN
 IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
      AND table_name='esm_feature' AND column_name='mean_f32') THEN
    IF EXISTS(SELECT FROM esm_feature) AND
       current_setting('dtr.mean_checked',true) IS DISTINCT FROM 'yes' THEN
        RAISE EXCEPTION 'Run upgrade_012.py for a populated v11 database';
    END IF;
    ALTER TABLE esm_feature DROP COLUMN mean_f32;
 END IF;
 IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
      AND table_name='tss_experiment' AND column_name='assay') THEN
    IF EXISTS(SELECT FROM tss_experiment WHERE assay IS DISTINCT FROM 'RAMPAGE') THEN
       RAISE EXCEPTION 'Unexpected TSS assay';
    END IF;
    ALTER TABLE tss_experiment DROP COLUMN assay;
 END IF;
 IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
      AND table_name='tss_track' AND column_name='assembly') THEN
    IF EXISTS(SELECT FROM tss_track WHERE assembly IS DISTINCT FROM 'GRCh38') THEN
       RAISE EXCEPTION 'Unexpected TSS assembly';
    END IF;
    ALTER TABLE tss_track DROP COLUMN assembly;
 END IF;
END $$;
CREATE OR REPLACE FUNCTION check_feature_shape() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,drugtarget AS $$
DECLARE n int; width int;
BEGIN
 SELECT length(residues) INTO STRICT n FROM aa_sequence WHERE aa_sha256=NEW.aa_sha256;
 SELECT embedding_dim INTO STRICT width FROM esm_model WHERE model_key=NEW.model_key;
 IF octet_length(NEW.token_ids)<>n OR octet_length(NEW.residue_f16)<>2*n*width THEN
   RAISE EXCEPTION 'ESM feature shape mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE VIEW v_tss_experiment AS
 SELECT experiment,term_id,'RAMPAGE'::text AS assay FROM tss_experiment;
CREATE OR REPLACE VIEW v_tss_track AS
 SELECT snapshot_id,file_label,experiment,'GRCh38'::text AS assembly,genome_annotation,md5sum FROM tss_track;
