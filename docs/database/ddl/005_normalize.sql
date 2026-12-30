-- Run inside migrate() after the v1 bootstrap. The catalog also supports standalone initialization.
DO $$
BEGIN
 IF EXISTS(SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
           AND table_name='candidate_member' AND column_name='snapshot_id') THEN
   -- 先证明每条旧证据都能由集合和测定无损还原，再去掉冗余。
   IF EXISTS (SELECT 1 FROM candidate_member_evidence e
       LEFT JOIN activity a USING(snapshot_id,activity_id)
       WHERE e.compound_id IS DISTINCT FROM a.compound_id) THEN
       RAISE EXCEPTION 'Evidence and activity disagree';
   END IF;
   ALTER TABLE candidate_member_evidence DROP COLUMN compound_id, DROP COLUMN snapshot_id;
   ALTER TABLE candidate_member DROP COLUMN snapshot_id;
   ALTER TABLE candidate_set DROP CONSTRAINT candidate_set_pkey;
   ALTER TABLE candidate_set ADD PRIMARY KEY(owner_name,request_key);
   ALTER TABLE candidate_member ADD PRIMARY KEY(owner_name,request_key,compound_id),
     ADD FOREIGN KEY(owner_name,request_key) REFERENCES candidate_set(owner_name,request_key);
   ALTER TABLE candidate_member_evidence ADD PRIMARY KEY(owner_name,request_key,activity_id),
     ADD FOREIGN KEY(owner_name,request_key) REFERENCES candidate_set(owner_name,request_key);
 END IF;
END $$;

CREATE TABLE IF NOT EXISTS batch_manifest (
    batch_key text PRIMARY KEY CHECK(batch_key ~ '^[a-f0-9]{64}$'),
    uniprot_release text, ensembl_release integer
);
DO $$
BEGIN
 IF EXISTS(SELECT FROM information_schema.columns WHERE table_schema='drugtarget'
           AND table_name='import_batch' AND column_name='uniprot_release') THEN
    INSERT INTO batch_manifest SELECT DISTINCT batch_key,uniprot_release,ensembl_release FROM import_batch;
    ALTER TABLE import_batch DROP COLUMN uniprot_release, DROP COLUMN ensembl_release,
        ADD FOREIGN KEY(batch_key) REFERENCES batch_manifest;
 END IF;
END $$;

-- No reference to the compound is stored on an evidence row.
CREATE OR REPLACE VIEW v_member_evidence AS
SELECT s.snapshot_id,e.owner_name,e.request_key,a.compound_id,a.activity_id
FROM candidate_member_evidence e JOIN candidate_set s USING(owner_name,request_key)
JOIN activity a USING(snapshot_id,activity_id);

CREATE OR REPLACE FUNCTION validate_candidate() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,drugtarget AS $$
DECLARE sid bigint; cid text;
BEGIN
 SELECT snapshot_id INTO STRICT sid FROM candidate_set
 WHERE owner_name=NEW.owner_name AND request_key=NEW.request_key FOR SHARE;
 IF TG_TABLE_NAME='candidate_member' THEN
    PERFORM FROM compound WHERE snapshot_id=sid AND compound_id=NEW.compound_id FOR KEY SHARE;
 ELSE
    SELECT compound_id INTO cid FROM activity
      WHERE snapshot_id=sid AND activity_id=NEW.activity_id FOR SHARE;
    PERFORM FROM candidate_member WHERE owner_name=NEW.owner_name AND request_key=NEW.request_key
                                      AND compound_id=cid FOR KEY SHARE;
 END IF;
 IF NOT FOUND THEN
    RAISE EXCEPTION 'Member or supporting activity outside the set snapshot' USING ERRCODE='23503';
 END IF;
 RETURN NEW;
END $$;

-- Immutable identifiers for imported records and memberships. Retire sets via archived_at.
CREATE OR REPLACE FUNCTION immutable_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Immutable identity in %, archive the set or create a new snapshot', TG_TABLE_NAME
   USING ERRCODE='23503';
END $$;
CREATE OR REPLACE TRIGGER validate_member BEFORE INSERT ON candidate_member
FOR EACH ROW EXECUTE FUNCTION validate_candidate();
CREATE OR REPLACE TRIGGER validate_evidence BEFORE INSERT OR UPDATE ON candidate_member_evidence
FOR EACH ROW EXECUTE FUNCTION validate_candidate();
CREATE OR REPLACE TRIGGER freeze_member BEFORE DELETE OR UPDATE OF owner_name,request_key,compound_id
ON candidate_member FOR EACH ROW EXECUTE FUNCTION immutable_identity();
CREATE OR REPLACE TRIGGER freeze_set BEFORE UPDATE OF snapshot_id,owner_name,request_key,rule_name
ON candidate_set FOR EACH ROW EXECUTE FUNCTION immutable_identity();
CREATE OR REPLACE TRIGGER freeze_compound BEFORE DELETE OR UPDATE OF snapshot_id,compound_id
ON compound FOR EACH ROW EXECUTE FUNCTION immutable_identity();
CREATE OR REPLACE TRIGGER freeze_activity BEFORE DELETE OR UPDATE OF snapshot_id,activity_id,compound_id
ON activity FOR EACH ROW EXECUTE FUNCTION immutable_identity();
CREATE OR REPLACE TRIGGER freeze_rule BEFORE UPDATE ON selection_rule
FOR EACH ROW EXECUTE FUNCTION immutable_identity();

CREATE TABLE IF NOT EXISTS credential (
    username text PRIMARY KEY REFERENCES app_user,
    password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS web_session (
    token_hash text PRIMARY KEY, username text NOT NULL REFERENCES app_user,
    expires_at timestamptz NOT NULL
);
