-- Exact AA identity is shared across snapshots. Source component IDs remain distinct.
CREATE TABLE IF NOT EXISTS aa_sequence (
 aa_sha256 text PRIMARY KEY CHECK (aa_sha256 ~ '^[0-9a-f]{64}$'),
 residues text NOT NULL CHECK (residues ~ '^[ACDEFGHIKLMNPQRSTVWYBXUZO]+$'),
 CHECK(aa_sha256=encode(sha256(convert_to(residues,'UTF8')),'hex'))
);
CREATE TABLE IF NOT EXISTS component_sequence (
 snapshot_id bigint, chembl_component_id bigint,
 aa_sha256 text NOT NULL REFERENCES aa_sequence,
 file_label text NOT NULL,
 PRIMARY KEY(snapshot_id,chembl_component_id),
 FOREIGN KEY(snapshot_id,chembl_component_id) REFERENCES component,
 FOREIGN KEY(snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);
CREATE INDEX IF NOT EXISTS component_sequence_hash ON component_sequence(aa_sha256);
CREATE TABLE IF NOT EXISTS esm_model (
 model_key text PRIMARY KEY,
 weights_sha256 text NOT NULL CHECK(weights_sha256 ~ '^[a-f0-9]{64}$'),
 model_url text NOT NULL,
 model_layer integer NOT NULL CHECK(model_layer>0),
 embedding_dim integer NOT NULL CHECK(embedding_dim>0),
 window_aa integer NOT NULL CHECK(window_aa>0),
 vocabulary jsonb NOT NULL CHECK(jsonb_typeof(vocabulary)='array'),
 encoding_method text NOT NULL
);
CREATE TABLE IF NOT EXISTS esm_feature (
 aa_sha256 text REFERENCES aa_sequence,
 model_key text REFERENCES esm_model,
 token_ids bytea NOT NULL,
 residue_f16 bytea NOT NULL,
 mean_f32 bytea NOT NULL,
 PRIMARY KEY(aa_sha256,model_key)
);
ALTER TABLE esm_feature ALTER COLUMN residue_f16 SET STORAGE EXTERNAL;
CREATE OR REPLACE FUNCTION check_feature_shape() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,drugtarget AS $$
DECLARE n int; width int;
BEGIN
 SELECT length(residues) INTO STRICT n FROM aa_sequence WHERE aa_sha256=NEW.aa_sha256;
 SELECT embedding_dim INTO STRICT width FROM esm_model WHERE model_key=NEW.model_key;
 IF octet_length(NEW.token_ids)<>n OR octet_length(NEW.residue_f16)<>2*n*width
     OR octet_length(NEW.mean_f32)<>4*width THEN
   RAISE EXCEPTION 'ESM feature shape mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER validate_feature_shape BEFORE INSERT OR UPDATE ON esm_feature
FOR EACH ROW EXECUTE FUNCTION check_feature_shape();
