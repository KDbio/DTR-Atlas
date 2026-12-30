-- Fixed input convention v1: RDKit 2025.09.5 Morgan r=2, chirality, 2048 bits.
-- Keys identify exact UTF-8 source text, fingerprint bytes and frozen PCA weights.
CREATE TABLE IF NOT EXISTS molecule_model (
 model_key bytea PRIMARY KEY,
 weights bytea NOT NULL CHECK(octet_length(weights)=65*2048*4),
 CHECK(model_key=sha256(weights))
);
CREATE TABLE IF NOT EXISTS fingerprint_dictionary (
 fp_key bytea PRIMARY KEY,
 fingerprint bytea NOT NULL CHECK(octet_length(fingerprint)=256),
 CHECK(fp_key=sha256(fingerprint))
);
CREATE TABLE IF NOT EXISTS molecule_fingerprint (
 smiles_sha bytea PRIMARY KEY CHECK(octet_length(smiles_sha)=32),
 fp_key bytea NOT NULL REFERENCES fingerprint_dictionary
);
CREATE TABLE IF NOT EXISTS molecule_embedding (
 fp_key bytea REFERENCES fingerprint_dictionary,
 model_key bytea REFERENCES molecule_model,
 embedding bytea NOT NULL CHECK(octet_length(embedding)=64*4),
 PRIMARY KEY(fp_key,model_key)
);
CREATE OR REPLACE VIEW v_molecule_feature AS
 SELECT c.snapshot_id,c.compound_id,encode(s.smiles_sha,'hex') AS smiles_sha,
        encode(e.model_key,'hex') AS model_key,d.fingerprint,e.embedding
 FROM compound c
 JOIN molecule_fingerprint s ON s.smiles_sha=sha256(convert_to(c.canonical_smiles,'UTF8'))
 JOIN fingerprint_dictionary d USING(fp_key)
 JOIN molecule_embedding e USING(fp_key);
