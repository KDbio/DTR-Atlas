\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path TO drugtarget, public;
\ir 001_catalog.sql
\ir catalog_v2.sql
\ir 002_evidence.sql
\ir 003_annotation.sql
\ir 004_sets.sql
\ir 005_normalize.sql
\ir 006_bulk.sql
\ir 007_search.sql
\ir 008_home.sql
\ir 009_tss.sql
\ir 010_protein_sequence.sql
\ir 011_molecular_features.sql
\ir 012_normalize_features.sql
\ir 013_goa_rna.sql
COMMIT;
