CREATE TABLE IF NOT EXISTS taxon_alias (
 snapshot_id bigint, taxon_id integer, source_name text,
 PRIMARY KEY(snapshot_id,taxon_id,source_name),
 FOREIGN KEY(snapshot_id,taxon_id) REFERENCES taxon
);
CREATE TABLE IF NOT EXISTS mechanism (
 snapshot_id bigint, mechanism_id bigint, compound_id text NOT NULL, target_id text,
 action_type text, description text, file_label text NOT NULL,
 PRIMARY KEY(snapshot_id,mechanism_id),
 FOREIGN KEY(snapshot_id,compound_id) REFERENCES compound,
 FOREIGN KEY(snapshot_id,target_id) REFERENCES target,
 FOREIGN KEY(snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);
CREATE INDEX IF NOT EXISTS mechanism_compound ON mechanism(snapshot_id,compound_id);
CREATE INDEX IF NOT EXISTS mechanism_target ON mechanism(snapshot_id,target_id);
CREATE INDEX IF NOT EXISTS component_accession ON component(snapshot_id,accession);
CREATE INDEX IF NOT EXISTS component_targets ON target_component(snapshot_id,chembl_component_id);
CREATE INDEX IF NOT EXISTS annotation_protein ON annotation(snapshot_id,accession);
CREATE INDEX IF NOT EXISTS annotation_term ON annotation(snapshot_id,go_id);
CREATE TABLE IF NOT EXISTS protein_symbol (
 snapshot_id bigint,accession text,symbol text NOT NULL,
 PRIMARY KEY(snapshot_id,accession), FOREIGN KEY(snapshot_id,accession) REFERENCES protein
);
CREATE TABLE IF NOT EXISTS rna_xref (
 snapshot_id bigint,accession text,transcript_id text,isoform_label text,
 ref_version integer,ref_gene text,ref_translation text,file_label text NOT NULL,
 PRIMARY KEY(snapshot_id,accession,transcript_id,isoform_label),
 FOREIGN KEY(snapshot_id,accession) REFERENCES protein,
 FOREIGN KEY(snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);
CREATE INDEX IF NOT EXISTS rna_xref_t ON rna_xref(snapshot_id,transcript_id);
CREATE TABLE IF NOT EXISTS bulk_checkpoint(
 snapshot_id bigint REFERENCES dataset_snapshot, job text, cursor_id bigint NOT NULL,
 n bigint NOT NULL, complete boolean NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(snapshot_id,job)
);
CREATE INDEX IF NOT EXISTS compound_named ON compound(snapshot_id,compound_id) WHERE max_phase>=0.5;
CREATE INDEX IF NOT EXISTS activity_doc ON activity(snapshot_id,document_id);
