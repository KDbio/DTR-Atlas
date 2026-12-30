-- GRCh38 RAMPAGE IDR. Keep the source BED interval; never invent a summit.
CREATE TABLE IF NOT EXISTS tss_biosample(
 term_id text PRIMARY KEY, term_name text NOT NULL
);
CREATE TABLE IF NOT EXISTS tss_experiment(
 experiment text PRIMARY KEY CHECK(experiment ~ '^ENCSR[0-9]{3}[A-Z]{3}$'),
 term_id text NOT NULL REFERENCES tss_biosample, assay text NOT NULL CHECK(assay='RAMPAGE')
);
CREATE TABLE IF NOT EXISTS tss_track(
 snapshot_id bigint, file_label text, experiment text NOT NULL REFERENCES tss_experiment,
 assembly text NOT NULL CHECK(assembly='GRCh38'), genome_annotation text NOT NULL,
 md5sum text NOT NULL CHECK(md5sum ~ '^[a-f0-9]{32}$'),
 PRIMARY KEY(snapshot_id,file_label),
 FOREIGN KEY(snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);
CREATE TABLE IF NOT EXISTS tss_peak(
 snapshot_id bigint,file_label text, line_no integer CHECK(line_no>0),
 chrom text NOT NULL, start0 integer NOT NULL CHECK(start0>=0),
 end0 integer NOT NULL CHECK(end0>start0),strand smallint NOT NULL CHECK(strand IN(-1,1)),
 bed_score integer NOT NULL CHECK(bed_score BETWEEN 0 AND 1000),
 PRIMARY KEY(snapshot_id,file_label,line_no),
 FOREIGN KEY(snapshot_id,file_label) REFERENCES tss_track
);
CREATE INDEX IF NOT EXISTS tss_peak_interval ON tss_peak USING gist(int4range(start0,end0,'[)'));
CREATE INDEX IF NOT EXISTS map_transcript_search ON protein_transcript_map(snapshot_id,transcript_id);
CREATE INDEX IF NOT EXISTS isoform_accession ON isoform(snapshot_id,accession);
CREATE OR REPLACE VIEW v_transcript_start AS
 SELECT t.snapshot_id,t.gene_id,g.symbol,g.species,g.assembly,g.region,t.transcript_id,t.version,
 t.strand,CASE WHEN t.strand=1 THEN t.start_pos WHEN t.strand=-1 THEN t.end_pos END AS tss1,
 t.is_canonical,t.biotype,t.file_label
 FROM transcript t JOIN gene g USING(snapshot_id,gene_id);
