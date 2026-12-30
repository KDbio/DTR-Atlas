CREATE TABLE IF NOT EXISTS import_batch (
    snapshot_id bigint REFERENCES dataset_snapshot, batch_key text CHECK(batch_key ~ '^[a-f0-9]{64}$'),
    imported_at timestamptz NOT NULL DEFAULT now(), uniprot_release text, ensembl_release integer,
    PRIMARY KEY (snapshot_id,batch_key)
);

CREATE TABLE IF NOT EXISTS import_reject (
    snapshot_id bigint, batch_key text, file_label text, record_key text, reason text NOT NULL,
    PRIMARY KEY (snapshot_id,batch_key,file_label,record_key),
    FOREIGN KEY (snapshot_id,batch_key) REFERENCES import_batch,
    FOREIGN KEY (snapshot_id,file_label) REFERENCES source_file(snapshot_id,file_label)
);

CREATE TABLE IF NOT EXISTS app_user (
    username text PRIMARY KEY CHECK(btrim(username)<>''),
    role_name text NOT NULL CHECK(role_name IN ('reader','curator'))
);

CREATE TABLE IF NOT EXISTS selection_rule (
    snapshot_id bigint REFERENCES dataset_snapshot, owner_name text REFERENCES app_user,
    rule_name text, target_id text NOT NULL, standard_type text NOT NULL,
    max_nm numeric NOT NULL CHECK(max_nm>0 AND max_nm<'Infinity'::numeric),
    PRIMARY KEY (snapshot_id,owner_name,rule_name),
    FOREIGN KEY (snapshot_id,target_id) REFERENCES target
);

CREATE TABLE IF NOT EXISTS candidate_set (
    snapshot_id bigint, owner_name text, request_key text, rule_name text NOT NULL,
    name text NOT NULL CHECK(btrim(name)<>''), request_hash text NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
    version integer NOT NULL DEFAULT 1 CHECK(version>0), archived_at timestamptz,
    PRIMARY KEY (snapshot_id,owner_name,request_key),
    UNIQUE(owner_name,request_key),
    FOREIGN KEY (snapshot_id,owner_name,rule_name) REFERENCES selection_rule
);

CREATE TABLE IF NOT EXISTS candidate_member (
    snapshot_id bigint, owner_name text, request_key text, compound_id text,
    reason text NOT NULL CHECK(btrim(reason)<>''), review_status text NOT NULL DEFAULT 'pending'
       CHECK(review_status IN ('pending','accepted','rejected')),
    PRIMARY KEY (snapshot_id,owner_name,request_key,compound_id),
    FOREIGN KEY (snapshot_id,owner_name,request_key) REFERENCES candidate_set,
    FOREIGN KEY (snapshot_id,compound_id) REFERENCES compound
);

-- 证据冗余保留 compound_id，以两条外键保证证据和集合成员是一种化合物。
CREATE UNIQUE INDEX IF NOT EXISTS activity_member_key ON activity(snapshot_id,activity_id,compound_id);
CREATE TABLE IF NOT EXISTS candidate_member_evidence (
    snapshot_id bigint, owner_name text, request_key text, compound_id text NOT NULL, activity_id bigint,
    PRIMARY KEY (snapshot_id,owner_name,request_key,activity_id),
    FOREIGN KEY (snapshot_id,owner_name,request_key,compound_id) REFERENCES candidate_member,
    FOREIGN KEY (snapshot_id,activity_id,compound_id) REFERENCES activity(snapshot_id,activity_id,compound_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor text NOT NULL REFERENCES app_user,
    request_key text NOT NULL, action text NOT NULL, logged_at timestamptz NOT NULL DEFAULT now(),
    old_value text, new_value text,
    FOREIGN KEY(actor,request_key) REFERENCES candidate_set(owner_name,request_key)
);
