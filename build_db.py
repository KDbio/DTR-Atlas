"""在 WSL 建立完整关系模式，按清单导入样例，并打印可核对的数据量。"""
import argparse
from psycopg import connect, sql

import catalog
import local_db
from load_data import read_bundle, enrich

ROOT = local_db.ROOT
SCRIPTS = ("001_catalog", "catalog_v2", "002_evidence", "003_annotation", "004_sets", "005_normalize", "006_bulk", "007_search", "008_home", "009_tss", "010_protein_sequence", "011_molecular_features", "012_normalize_features", "013_goa_rna")


def migrate(conn):
    conn.execute("SET LOCAL search_path TO drugtarget, public")
    for name in SCRIPTS:
        conn.execute((ROOT / "db" / (name + ".sql")).read_text(encoding="utf8"))


def sample(conn, bundle=None):
    bundle = bundle or read_bundle()
    release, scope, files, count = catalog.pilot_files()
    if release != bundle[2]["chembl_status"]["chembl_db_version"]:
        raise ValueError("发布号不符")
    for entry in files:
        if catalog.digest(entry["path"].read_bytes()) != entry["sha256"]:
            raise ValueError(f"文件校验失败 {entry['label']}")
    sid = catalog.run_import(release, scope, files, count, connection=conn)
    changed = enrich(conn, sid, bundle)
    from import_sequence import sample_sequences
    sample_sequences(conn,sid)
    from import_molecules import sample_features
    sample_features(conn,sid)
    print(f"样例快照 {sid} / {release} / " + ("导入完成" if changed else "同批次已核验，跳过写入"))
    return sid


def counts(conn, sid):
    tables = ("target", "component", "target_component", "compound", "document", "assay",
              "activity", "v_exact_eligible_activity", "gene", "transcript", "protein",
              "protein_transcript_map", "cdna", "go_term", "annotation", "annotation_reference",
              "source_file", "import_reject")
    return {name: conn.execute(sql.SQL("SELECT count(*) FROM {} WHERE snapshot_id=%s")
                              .format(sql.Identifier(name)), (sid,)).fetchone()[0] for name in tables}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["schema", "demo", "show", "queries"], nargs="?", default="demo")
    args = parser.parse_args()
    local_db.check_data_location()
    local_db.start()
    with connect(**local_db.connection_options()) as conn:
        if args.action in ("schema", "demo"):
            migrate(conn)
            if args.action == "schema":
                print("数据库结构已就绪")
                return
            sid = sample(conn)
        else:
            conn.execute("SET LOCAL search_path TO drugtarget, public")
            row = conn.execute("SELECT snapshot_id FROM import_batch ORDER BY snapshot_id DESC LIMIT 1").fetchone()
            if not row:
                raise SystemExit("请先运行 python build_db.py demo")
            sid = row[0]
        if args.action == "queries":
            from queries import run_queries
            for i, rows in enumerate(run_queries(conn, sid), 1):
                print(f"Q{i}  共 {len(rows)} 行")
                for item in rows[:4]:
                    print(*item, sep=" | ")
        else:
            for name, value in counts(conn, sid).items():
                print(f"{name:28} {value}")
            print(conn.execute("""SELECT chembl_id,verified,mismatches,status
                FROM v_target_transcript_summary WHERE snapshot_id=%s AND chembl_id='CHEMBL203'""",
                (sid,)).fetchone())


if __name__ == "__main__":
    main()
