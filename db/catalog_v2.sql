CREATE TABLE IF NOT EXISTS drugtarget.taxon (
    snapshot_id bigint REFERENCES drugtarget.dataset_snapshot,
    taxon_id integer CHECK(taxon_id>0), organism text,
    PRIMARY KEY(snapshot_id,taxon_id)
);
DO $$
BEGIN
 IF EXISTS(SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
           AND table_name='target' AND column_name='source_file_id') THEN
    ALTER TABLE drugtarget.target ADD COLUMN file_label text;
    UPDATE drugtarget.target t SET file_label=f.file_label FROM drugtarget.source_file f
      WHERE t.source_file_id=f.source_file_id;
    ALTER TABLE drugtarget.target ALTER COLUMN file_label SET NOT NULL,
      ADD FOREIGN KEY(snapshot_id,file_label) REFERENCES drugtarget.source_file(snapshot_id,file_label),
      DROP COLUMN source_file_id;
    INSERT INTO drugtarget.taxon SELECT snapshot_id,taxon_id,max(organism) FROM drugtarget.target
       WHERE taxon_id IS NOT NULL GROUP BY snapshot_id,taxon_id;
    IF EXISTS(SELECT 1 FROM drugtarget.target WHERE taxon_id IS NOT NULL GROUP BY snapshot_id,taxon_id
              HAVING count(DISTINCT organism)>1) THEN
       RAISE EXCEPTION 'Taxon names conflict in the same snapshot';
    END IF;
    ALTER TABLE drugtarget.target ADD FOREIGN KEY(snapshot_id,taxon_id) REFERENCES drugtarget.taxon;
    ALTER TABLE drugtarget.target RENAME COLUMN organism TO unclassified_name;
    UPDATE drugtarget.target SET unclassified_name=NULL WHERE taxon_id IS NOT NULL;
    ALTER TABLE drugtarget.target ADD CHECK(taxon_id IS NULL OR unclassified_name IS NULL);
 END IF;
END $$;
ALTER TABLE drugtarget.taxon ALTER COLUMN organism DROP NOT NULL;
DO $$
BEGIN
 IF NOT EXISTS(SELECT FROM pg_constraint WHERE conrelid='drugtarget.target'::regclass
               AND confrelid='drugtarget.taxon'::regclass) THEN
    INSERT INTO drugtarget.taxon SELECT DISTINCT snapshot_id,taxon_id,NULL::text FROM drugtarget.target
    WHERE taxon_id IS NOT NULL ON CONFLICT DO NOTHING;
    ALTER TABLE drugtarget.target ADD FOREIGN KEY(snapshot_id,taxon_id) REFERENCES drugtarget.taxon;
 END IF;
END $$;
CREATE OR REPLACE VIEW drugtarget.v_target AS
 SELECT t.snapshot_id,t.chembl_id,t.name,t.target_type,coalesce(x.organism,t.unclassified_name) AS organism,
        t.taxon_id,t.file_label FROM drugtarget.target t LEFT JOIN drugtarget.taxon x USING(snapshot_id,taxon_id);
