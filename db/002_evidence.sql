-- 一个 snapshot_id 下，每个 assay 只指向一个 target。来源文档允许缺失。
CREATE TABLE IF NOT EXISTS compound (
    snapshot_id bigint NOT NULL, compound_id text NOT NULL CHECK (compound_id ~ '^CHEMBL[0-9]+$'),
    name text, canonical_smiles text, max_phase numeric,
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, compound_id),
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS document (
    snapshot_id bigint NOT NULL, document_id text NOT NULL CHECK (document_id ~ '^CHEMBL[0-9]+$'),
    pubmed_id text, doi text, title text, pub_year integer, journal text,
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, document_id),
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS assay (
    snapshot_id bigint NOT NULL, assay_id text NOT NULL CHECK (assay_id ~ '^CHEMBL[0-9]+$'),
    target_id text NOT NULL, document_id text, assay_type text,
    confidence_score smallint CHECK (confidence_score BETWEEN 0 AND 9),
    relationship_type text, description text, variant_description text,
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, assay_id),
    FOREIGN KEY (snapshot_id, target_id) REFERENCES target,
    FOREIGN KEY (snapshot_id, document_id) REFERENCES document,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

-- 一行一次测定。单独保留发表值与 ChEMBL 标准值，按需换算。
CREATE TABLE IF NOT EXISTS activity (
    snapshot_id bigint NOT NULL, activity_id bigint NOT NULL CHECK (activity_id > 0),
    compound_id text NOT NULL, assay_id text NOT NULL, document_id text,
    published_type text, published_relation text, published_value numeric, published_units text,
    standard_type text, standard_relation text, standard_value numeric, standard_units text,
    potential_duplicate boolean, data_validity_comment text, file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, activity_id),
    FOREIGN KEY (snapshot_id, compound_id) REFERENCES compound,
    FOREIGN KEY (snapshot_id, assay_id) REFERENCES assay,
    FOREIGN KEY (snapshot_id, document_id) REFERENCES document,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE INDEX IF NOT EXISTS assay_target ON assay(snapshot_id, target_id, assay_id);
CREATE INDEX IF NOT EXISTS activity_compound ON activity(snapshot_id, compound_id);
CREATE INDEX IF NOT EXISTS activity_assay_type ON activity(snapshot_id, assay_id, standard_type);

CREATE OR REPLACE FUNCTION to_nm(v numeric, u text)
RETURNS numeric LANGUAGE SQL IMMUTABLE STRICT AS $$
    SELECT v * CASE u WHEN 'M' THEN 1000000000 WHEN 'mM' THEN 1000000
        WHEN 'uM' THEN 1000 WHEN 'µM' THEN 1000 WHEN 'μM' THEN 1000
        WHEN 'nM' THEN 1 WHEN 'pM' THEN 0.001 END
$$;

CREATE OR REPLACE VIEW v_exact_eligible_activity AS
SELECT a.snapshot_id, a.activity_id, a.compound_id, a.assay_id, s.target_id,
       a.standard_type, to_nm(a.standard_value, a.standard_units) AS value_nm
FROM activity a JOIN assay s USING(snapshot_id, assay_id)
WHERE a.standard_relation = '=' AND a.potential_duplicate IS FALSE
  AND a.data_validity_comment IS NULL
  AND to_nm(a.standard_value, a.standard_units) > 0
  AND a.standard_value < 'Infinity'::numeric;

CREATE OR REPLACE VIEW v_target_evidence_summary AS
WITH stats AS (
    SELECT s.snapshot_id, s.target_id, a.standard_type,
           count(*) AS measurements, count(DISTINCT a.compound_id) AS compounds
    FROM assay s JOIN activity a USING(snapshot_id, assay_id)
    GROUP BY s.snapshot_id, s.target_id, a.standard_type
)
SELECT t.snapshot_id, t.chembl_id, stats.standard_type,
       coalesce(measurements,0) AS measurements, coalesce(compounds,0) AS compounds
FROM target t LEFT JOIN stats ON (t.snapshot_id,t.chembl_id)=(stats.snapshot_id,stats.target_id);
