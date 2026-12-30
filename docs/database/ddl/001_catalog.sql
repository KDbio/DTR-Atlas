CREATE SCHEMA IF NOT EXISTS drugtarget;

CREATE TABLE IF NOT EXISTS drugtarget.dataset_snapshot (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_release text NOT NULL,
    manifest_sha256 text NOT NULL UNIQUE CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    scope text NOT NULL CHECK (scope IN ('pilot', 'catalog')),
    imported_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS drugtarget.source_file (
    source_file_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL REFERENCES drugtarget.dataset_snapshot,
    file_label text NOT NULL,
    url text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    retrieved_at timestamptz NOT NULL,
    UNIQUE (snapshot_id, file_label),
    UNIQUE (snapshot_id, source_file_id)
);

CREATE TABLE IF NOT EXISTS drugtarget.target (
    snapshot_id bigint NOT NULL REFERENCES drugtarget.dataset_snapshot,
    chembl_id text NOT NULL CHECK (chembl_id ~ '^CHEMBL[0-9]+$'),
    name text,
    target_type text NOT NULL CHECK (btrim(target_type) <> ''),
    organism text,
    taxon_id integer CHECK (taxon_id > 0),
    source_file_id bigint NOT NULL,
    PRIMARY KEY (snapshot_id, chembl_id),
    FOREIGN KEY (snapshot_id, source_file_id) REFERENCES drugtarget.source_file
        (snapshot_id, source_file_id)
);

CREATE TABLE IF NOT EXISTS drugtarget.component (
    snapshot_id bigint NOT NULL REFERENCES drugtarget.dataset_snapshot,
    chembl_component_id bigint NOT NULL CHECK (chembl_component_id > 0),
    component_type text,
    accession text,
    description text,
    PRIMARY KEY (snapshot_id, chembl_component_id)
);

CREATE TABLE IF NOT EXISTS drugtarget.target_component (
    snapshot_id bigint NOT NULL,
    chembl_id text NOT NULL,
    chembl_component_id bigint NOT NULL,
    relationship text,
    PRIMARY KEY (snapshot_id, chembl_id, chembl_component_id),
    FOREIGN KEY (snapshot_id, chembl_id) REFERENCES drugtarget.target,
    FOREIGN KEY (snapshot_id, chembl_component_id) REFERENCES drugtarget.component
);

CREATE INDEX IF NOT EXISTS target_by_type_and_taxon
    ON drugtarget.target (snapshot_id, target_type, taxon_id);
