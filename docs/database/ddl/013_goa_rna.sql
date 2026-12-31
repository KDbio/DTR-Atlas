-- Additive migration. Original UniProt cross-references and GO summaries stay intact.
ALTER TABLE annotation ADD COLUMN IF NOT EXISTS form_suffix text,
 ADD COLUMN IF NOT EXISTS with_from text, ADD COLUMN IF NOT EXISTS extension text,
 ADD COLUMN IF NOT EXISTS source_line integer CHECK (source_line>=2);
CREATE INDEX IF NOT EXISTS goa_pair ON annotation(snapshot_id,accession,go_id)
 WHERE annotation_id LIKE 'QG:%';
CREATE INDEX IF NOT EXISTS goa_by_term ON annotation(snapshot_id,go_id,annotation_id);
CREATE INDEX IF NOT EXISTS goa_by_protein ON annotation(snapshot_id,accession,annotation_id);
-- A GOA assertion replaces the summary for a pair, even when explicitly negated.
CREATE OR REPLACE VIEW v_annotation AS
 SELECT a.*, CASE WHEN a.annotation_id LIKE 'QG:%' THEN 'QuickGO'
                   WHEN a.annotation_id LIKE 'SP:%' OR a.annotation_id LIKE 'UP:%' THEN 'UniProt DR'
                   ELSE 'pilot' END AS evidence_source,
        a.accession||coalesce(a.form_suffix,'') AS gene_product_id
 FROM annotation a WHERE NOT EXISTS (
   SELECT 1 FROM annotation b WHERE b.snapshot_id=a.snapshot_id AND b.accession=a.accession
     AND b.go_id=a.go_id AND b.annotation_id LIKE 'QG:%'
     AND (a.annotation_id LIKE 'SP:%' OR a.annotation_id LIKE 'UP:%'));
CREATE TABLE IF NOT EXISTS rna_release_digest (
 snapshot_id bigint NOT NULL,transcript_id text NOT NULL,file_label text NOT NULL,
 transcript_version integer NOT NULL CHECK (transcript_version>0),
 sequence_sha256 text NOT NULL CHECK (sequence_sha256 ~ '^[0-9a-f]{64}$'),
 PRIMARY KEY(snapshot_id,transcript_id,file_label),
 FOREIGN KEY(snapshot_id,transcript_id) REFERENCES transcript,
 FOREIGN KEY(snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);
-- Digest rows are only loaded after checking the transcript, gene and peptide IDs and versions.
CREATE OR REPLACE VIEW v_rna_comparison AS
 SELECT r.*,
   CASE WHEN old_peptide_sha256<>new_peptide_sha256 THEN 'protein_changed'
        WHEN old_cdna_sha256=new_cdna_sha256 THEN 'identical'
        ELSE 'rna_changed_same_protein' END AS sequence_check
 FROM (
    SELECT snapshot_id,transcript_id,
      min(transcript_version) FILTER(WHERE file_label LIKE '%.115.%') AS ref_transcript_version,
      min(transcript_version) FILTER(WHERE file_label LIKE '%.116.%') AS transcript_version,
      max(sequence_sha256) FILTER(WHERE file_label LIKE '%.115.cdna.all.fa.gz') AS old_cdna_sha256,
      max(sequence_sha256) FILTER(WHERE file_label LIKE '%.116.cdna.all.fa.gz') AS new_cdna_sha256,
      max(sequence_sha256) FILTER(WHERE file_label LIKE '%.115.pep.all.fa.gz') AS old_peptide_sha256,
      max(sequence_sha256) FILTER(WHERE file_label LIKE '%.116.pep.all.fa.gz') AS new_peptide_sha256
    FROM rna_release_digest GROUP BY 1,2
    HAVING count(*)=4
       AND min(transcript_version) FILTER(WHERE file_label LIKE '%.115.%')=max(transcript_version) FILTER(WHERE file_label LIKE '%.115.%')
       AND min(transcript_version) FILTER(WHERE file_label LIKE '%.116.%')=max(transcript_version) FILTER(WHERE file_label LIKE '%.116.%')
 ) r WHERE old_cdna_sha256 IS NOT NULL AND new_cdna_sha256 IS NOT NULL
   AND old_peptide_sha256 IS NOT NULL AND new_peptide_sha256 IS NOT NULL;
-- Limit each comparison to the four digest rows of its transcript, even with a deep page.
CREATE OR REPLACE VIEW v_checked_mapping AS
 SELECT m.*,r.sequence_check,r.old_cdna_sha256,r.new_cdna_sha256,r.old_peptide_sha256,r.new_peptide_sha256
 FROM v_mapping m LEFT JOIN LATERAL (
   SELECT * FROM v_rna_comparison d WHERE d.snapshot_id=m.snapshot_id AND d.transcript_id=m.transcript_id
     AND m.mapping_status='version_mismatch' AND m.ref_translation_id=m.translation_id
     AND m.ref_translation_version=m.translation_version AND m.ref_gene_id=m.gene_id
   OFFSET 0
 ) r ON (m.ref_transcript_version,m.transcript_version)=(r.ref_transcript_version,r.transcript_version);
