-- 按 accession 关联蛋白组件。一个基因可以有许多转录本。
CREATE TABLE IF NOT EXISTS protein (
    snapshot_id bigint NOT NULL, accession text NOT NULL, name text,
    taxon_id integer NOT NULL CHECK (taxon_id > 0), function_text text,
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, accession),
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS gene (
    snapshot_id bigint NOT NULL, gene_id text NOT NULL, version integer CHECK(version>0),
    symbol text, species text, assembly text, region text,
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, gene_id),
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS transcript (
    snapshot_id bigint NOT NULL, transcript_id text NOT NULL,
    version integer CHECK(version>0), gene_id text NOT NULL, biotype text NOT NULL,
    is_canonical boolean NOT NULL, start_pos bigint CHECK(start_pos>0),
    end_pos bigint CHECK(end_pos>=start_pos), strand smallint CHECK(strand IN (-1,1)),
    translation_id text, translation_version integer CHECK(translation_version>0),
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, transcript_id),
    FOREIGN KEY (snapshot_id, gene_id) REFERENCES gene,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);
CREATE INDEX IF NOT EXISTS transcript_gene ON transcript(snapshot_id,gene_id);

CREATE TABLE IF NOT EXISTS cdna (
    snapshot_id bigint NOT NULL, transcript_id text NOT NULL,
    sequence text NOT NULL CHECK(sequence ~ '^[ACGTRYSWKMBDHVN]+$'),
    file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, transcript_id),
    FOREIGN KEY (snapshot_id, transcript_id) REFERENCES transcript,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

-- 存 UniProt 的原始交叉引用，状态由视图对照 Ensembl 当前记录计算。
CREATE TABLE IF NOT EXISTS protein_transcript_map (
    snapshot_id bigint NOT NULL, accession text NOT NULL, transcript_id text NOT NULL,
    isoform_id text NOT NULL, ref_transcript_version integer,
    ref_gene_id text, ref_gene_version integer, ref_translation_id text,
    ref_translation_version integer, file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, accession, transcript_id, isoform_id),
    FOREIGN KEY (snapshot_id, accession) REFERENCES protein,
    FOREIGN KEY (snapshot_id, transcript_id) REFERENCES transcript,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

-- 按快照收录一个翻译产物版本。异构体归属与交叉引用证据分开。
CREATE TABLE IF NOT EXISTS translation (
    snapshot_id bigint REFERENCES dataset_snapshot, translation_id text,
    version integer CHECK(version>0), PRIMARY KEY(snapshot_id,translation_id)
);
CREATE TABLE IF NOT EXISTS isoform (
    snapshot_id bigint, isoform_id text, accession text NOT NULL,
    PRIMARY KEY(snapshot_id,isoform_id), FOREIGN KEY(snapshot_id,accession) REFERENCES protein
);
DO $$
BEGIN
 IF EXISTS(SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
           AND table_name='protein_transcript_map' AND column_name='accession') THEN
    DROP VIEW IF EXISTS v_target_transcript_summary;
    DROP VIEW IF EXISTS v_mapping;
    INSERT INTO isoform SELECT DISTINCT snapshot_id,isoform_id,accession FROM protein_transcript_map;
    ALTER TABLE protein_transcript_map DROP COLUMN accession,
        ADD PRIMARY KEY(snapshot_id,isoform_id,transcript_id),
        ADD FOREIGN KEY(snapshot_id,isoform_id) REFERENCES isoform;
    INSERT INTO translation SELECT DISTINCT snapshot_id,translation_id,translation_version
       FROM transcript WHERE translation_id IS NOT NULL;
    ALTER TABLE transcript DROP COLUMN translation_version,
       ADD FOREIGN KEY(snapshot_id,translation_id) REFERENCES translation;
 END IF;
END $$;

CREATE OR REPLACE VIEW v_mapping AS
SELECT m.*, i.accession, t.version AS transcript_version, t.translation_id, p.version AS translation_version,
       t.gene_id, g.version AS gene_version,
       CASE WHEN m.ref_gene_id IS DISTINCT FROM g.gene_id
              OR m.ref_translation_id IS DISTINCT FROM t.translation_id
              OR m.ref_translation_id IS NULL OR m.ref_transcript_version IS NULL
              OR m.ref_translation_version IS NULL OR t.version IS NULL
              OR p.version IS NULL THEN 'ambiguous'
            WHEN m.ref_transcript_version <> t.version
              OR m.ref_translation_version <> p.version THEN 'version_mismatch'
            ELSE 'verified' END AS mapping_status,
       (m.ref_gene_version <> g.version) AS gene_version_differs
FROM protein_transcript_map m JOIN isoform i USING(snapshot_id,isoform_id)
JOIN transcript t USING(snapshot_id,transcript_id) JOIN gene g USING(snapshot_id,gene_id)
LEFT JOIN translation p USING(snapshot_id,translation_id);

CREATE TABLE IF NOT EXISTS go_term (
    snapshot_id bigint NOT NULL, go_id text NOT NULL CHECK(go_id ~ '^GO:[0-9]{7}$'),
    name text, aspect text, is_obsolete boolean, file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, go_id),
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS annotation (
    snapshot_id bigint NOT NULL, annotation_id text NOT NULL, accession text NOT NULL,
    go_id text NOT NULL, qualifier text, evidence text, eco text,
    assigned_by text, annotated_on date, file_label text NOT NULL,
    PRIMARY KEY (snapshot_id, annotation_id),
    FOREIGN KEY (snapshot_id, accession) REFERENCES protein,
    FOREIGN KEY (snapshot_id, go_id) REFERENCES go_term,
    FOREIGN KEY (snapshot_id, file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS annotation_reference (
    snapshot_id bigint NOT NULL, annotation_id text NOT NULL, reference_id text NOT NULL,
    PRIMARY KEY (snapshot_id, annotation_id, reference_id),
    FOREIGN KEY (snapshot_id, annotation_id) REFERENCES annotation
);

CREATE TABLE IF NOT EXISTS enrichment_record (
    snapshot_id bigint NOT NULL, chembl_component_id bigint NOT NULL, provider text NOT NULL,
    status text NOT NULL CHECK(status IN ('pending','mapped','unmapped','unsupported_species','not_applicable')),
    PRIMARY KEY (snapshot_id,chembl_component_id,provider),
    FOREIGN KEY (snapshot_id,chembl_component_id) REFERENCES component
);

CREATE OR REPLACE VIEW v_target_transcript_summary AS
WITH coverage AS (
    SELECT t.snapshot_id, t.chembl_id,
      count(DISTINCT c.chembl_component_id) AS proteins,
      count(DISTINCT c.chembl_component_id) FILTER(WHERE coalesce(e.status,'pending')='pending') AS pending,
      count(DISTINCT (m.accession,m.transcript_id,m.isoform_id))
         FILTER(WHERE m.mapping_status='verified') AS verified,
      count(DISTINCT (m.accession,m.transcript_id,m.isoform_id))
         FILTER(WHERE m.mapping_status='version_mismatch') AS mismatches,
      count(m.transcript_id) FILTER(WHERE m.mapping_status='ambiguous') AS ambiguous
    FROM target t LEFT JOIN target_component tc USING(snapshot_id,chembl_id)
    LEFT JOIN component c ON (c.snapshot_id,c.chembl_component_id)=(tc.snapshot_id,tc.chembl_component_id)
                          AND c.component_type='PROTEIN'
    LEFT JOIN enrichment_record e ON (e.snapshot_id,e.chembl_component_id)=(c.snapshot_id,c.chembl_component_id)
                                   AND e.provider='Ensembl'
    LEFT JOIN v_mapping m ON (m.snapshot_id,m.accession)=(c.snapshot_id,c.accession)
    GROUP BY t.snapshot_id,t.chembl_id
)
SELECT *, CASE WHEN proteins=0 THEN 'not_applicable' WHEN verified>0 THEN 'verified'
               WHEN mismatches>0 THEN 'version_mismatch' WHEN ambiguous>0 THEN 'ambiguous'
               WHEN pending>0 THEN 'pending' ELSE 'unmapped' END AS status
FROM coverage;
