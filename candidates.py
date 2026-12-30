"""候选集合写入。调用方负责认证，数据库内再次检查角色。"""
import hashlib
import json


def save(conn, sid, owner, key, name, rule, members):
    """members 是 [(compound_id, 理由, [activity_id,...]), ...]。"""
    members = sorted((c, reason, sorted(ids)) for c, reason, ids in members)
    if not members or any(not ids for _, _, ids in members):
        raise ValueError("集合和证据都不能为空")
    raw = json.dumps([sid, name, rule, members], ensure_ascii=False, separators=(",", ":"))
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    with conn.transaction():
        row = conn.execute("""
            SELECT r.target_id,r.standard_type,r.max_nm FROM selection_rule r
            JOIN app_user u ON r.owner_name=u.username
            WHERE r.snapshot_id=%s AND r.owner_name=%s AND r.rule_name=%s AND u.role_name='curator'
            """, (sid, owner, rule)).fetchone()
        if row is None:
            raise PermissionError("规则不存在或无维护权限")
        created = conn.execute("""
            INSERT INTO candidate_set(snapshot_id,owner_name,request_key,rule_name,name,request_hash)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_name,request_key) DO NOTHING
            RETURNING version""", (sid, owner, key, rule, name, fingerprint)).fetchone()
        if not created:
            old, version = conn.execute("""
                SELECT request_hash,version FROM candidate_set WHERE owner_name=%s AND request_key=%s
                """, (owner, key)).fetchone()
            if old != fingerprint:
                raise ValueError("请求键已用于其他内容")
            return version
        for cid, reason, ids in members:
            conn.execute("""INSERT INTO candidate_member(owner_name,request_key,compound_id,reason)
                            VALUES (%s,%s,%s,%s)""", (owner, key, cid, reason))
            for aid in ids:
                valid = conn.execute("""
                    SELECT 1 FROM v_exact_eligible_activity WHERE snapshot_id=%s AND activity_id=%s
                      AND compound_id=%s AND target_id=%s AND standard_type=%s AND value_nm<=%s""",
                    (sid, aid, cid, *row)).fetchone()
                if not valid:
                    raise ValueError(f"证据与成员或筛选规则不符 {aid}")
                conn.execute("""INSERT INTO candidate_member_evidence
                                (owner_name,request_key,activity_id) VALUES (%s,%s,%s)""", (owner, key, aid))
        conn.execute("""INSERT INTO audit_log(actor,request_key,action,new_value)
                        VALUES (%s,%s,'create',%s)""", (owner, key, name))
        return created[0]


def revise(conn, owner, key, expected_version, cid, reason):
    with conn.transaction():
        result = conn.execute("""
            UPDATE candidate_set SET version=version+1 WHERE owner_name=%s AND request_key=%s
              AND version=%s AND archived_at IS NULL
              AND EXISTS (SELECT 1 FROM app_user WHERE username=%s AND role_name='curator')
            RETURNING version""", (owner, key, expected_version, owner)).fetchone()
        if not result:
            raise ValueError("版本冲突或无权修改")
        old = conn.execute("""SELECT reason FROM candidate_member
                  WHERE owner_name=%s AND request_key=%s AND compound_id=%s FOR UPDATE""",
                  (owner, key, cid)).fetchone()
        if old is None:
            raise ValueError("成员不存在")
        conn.execute("""UPDATE candidate_member SET reason=%s WHERE owner_name=%s
                        AND request_key=%s AND compound_id=%s""", (reason, owner, key, cid))
        conn.execute("""INSERT INTO audit_log(actor,request_key,action,old_value,new_value)
                        VALUES (%s,%s,%s,%s,%s)""", (owner, key, "revise " + cid, old[0], reason))
        return result[0]
