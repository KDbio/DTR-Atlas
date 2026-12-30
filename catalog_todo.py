"""练习二。用 ChEMBL 数据练习校验、展开和批量写入。"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
from urllib.error import URLError
from urllib.request import Request, urlopen

from psycopg import connect

from catalog import API, downloaded_files, pilot_files
from local_db import check_data_location
from local_db_todo import ROOT, STATE, connection_options


def sha256(raw):
    # TODO CAT01：用 hashlib 对原始 bytes 求 SHA-256，返回十六进制字符串。
    raise NotImplementedError("CAT01：请计算文件哈希")


def map_target(record):
    """返回 (target_row, component_rows, link_rows)，此时还没有 snapshot_id。"""
    target_id = record["target_chembl_id"]
    target_row = (
        target_id, record.get("pref_name"), record["target_type"],
        record.get("organism"), record.get("tax_id"),
    )
    # TODO CAT02：遍历来源 target_components，生成下面两种行。
    # component_row: (component_id, component_type, accession, component_description)
    # link_row: (target_id, component_id, relationship)
    # 一条输入靶点恰有一条 target_row；零组件时返回两个空列表。
    # 想一想：多个靶点可能共享同一个组件，哪组字段能确定一条关系？
    raise NotImplementedError("CAT02：请展开组件和连接关系")


def read_targets(source):
    raw = source["path"].read_bytes()
    if sha256(raw) != source["sha256"]:
        raise ValueError(f"文件校验失败：{source['path'].name}")
    payload = json.loads(raw)
    if "targets" in payload:
        return payload["targets"]
    return [payload]


def add_unique(rows, key, value):
    if key in rows and rows[key] != value:
        raise ValueError(f"相同的来源键具有冲突字段：{key}")
    rows[key] = value


def collect_rows(files):
    targets = {}
    components = {}
    links = {}
    for source in files:
        for record in read_targets(source):
            target, members, relations = map_target(record)
            target_id = target[0]
            if target_id in targets and targets[target_id][0] != target:
                raise ValueError(f"同一靶点具有冲突字段：{target_id}")
            targets.setdefault(target_id, (target, source["label"]))
            for component in members:
                add_unique(components, component[0], component)
            for relation in relations:
                add_unique(links, relation[:2], relation)
    return targets, components, links


def inspect_pilot():
    _, _, files, _ = pilot_files()
    targets, components, links = collect_rows(files)
    print(f"靶点 {len(targets)}｜组件 {len(components)}｜关联 {len(links)}")
    print(f"四组件复合物 CHEMBL612444：{sum(key[0] == 'CHEMBL612444' for key in links)} 条关联")
    print(f"零组件靶点：{len(set(targets) - {key[0] for key in links})} 个")


def insert_rows(conn, snapshot_id, targets, components, links, file_ids):
    """父表先插入。三个参数列表分别和下方表字段一一对应。"""
    taxa = {(snapshot_id, row[4], row[3]) for row, _ in targets.values()
            if row[4] is not None}
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO drugtarget.taxon VALUES (%s,%s,%s)", sorted(taxa))
    target_params = [
        (snapshot_id, *row[:3], row[3] if row[4] is None else None, row[4], file_ids[label]) for row, label in targets.values()
    ]
    component_params = [(snapshot_id, *row) for row in components.values()]
    link_params = [(snapshot_id, *row) for row in links.values()]
    # TODO CAT03：在一个 cursor 中调用三次 executemany。
    # 按 db/catalog_v2.sql 迁移后的列名显式写 INSERT，末三列为 unclassified_name、taxon_id、file_label。顺序为 target、component、target_component。
    # 将 %s 占位符交给驱动绑定。连接和提交由调用者管理。
    raise NotImplementedError("CAT03：请填写三条批量 INSERT")


def run_import(release, scope, files, expected_count):
    targets, components, links = collect_rows(files)
    if not targets or (expected_count is not None and len(targets) != expected_count):
        raise ValueError("读取到的靶点数量与清单不符。")
    metadata = sorted((f["label"], f["sha256"], f["url"]) for f in files)
    key = sha256(json.dumps([release, scope, metadata]).encode("utf-8"))
    ddl = (ROOT / "db" / "001_catalog.sql").read_text(encoding="utf-8")
    with connect(**connection_options()) as conn:
        conn.execute(ddl)
        conn.execute((ROOT / "db/catalog_v2.sql").read_text())
        inserted = conn.execute(
            """INSERT INTO drugtarget.dataset_snapshot (source_release, manifest_sha256, scope)
               VALUES (%s, %s, %s) ON CONFLICT (manifest_sha256) DO NOTHING
               RETURNING snapshot_id""",
            (release, key, scope),
        ).fetchone()
        if inserted is None:
            print("同一快照已导入。")
            return
        snapshot_id = inserted[0]
        file_ids = {}
        for f in files:
            (file_ids[f["label"]],) = conn.execute(
                """INSERT INTO drugtarget.source_file
                   (snapshot_id, file_label, url, sha256, retrieved_at)
                   VALUES (%s, %s, %s, %s, %s) RETURNING file_label""",
                (snapshot_id, f["label"], f["url"], f["sha256"], f["retrieved_at"]),
            ).fetchone()
        insert_rows(conn, snapshot_id, targets, components, links, file_ids)
    print(f"已导入快照 {snapshot_id}：{len(targets)} 个靶点。")


def show():
    with connect(**connection_options()) as conn:
        rows = conn.execute(
            """SELECT t.target_type, count(DISTINCT t.chembl_id), count(c.chembl_component_id)
               FROM drugtarget.target t LEFT JOIN drugtarget.target_component c
                   USING (snapshot_id, chembl_id)
               WHERE snapshot_id = (SELECT max(snapshot_id) FROM drugtarget.dataset_snapshot)
               GROUP BY t.target_type ORDER BY t.target_type"""
        )
        for row in rows:
            print(*row, sep=" / ")


def fetch_json(url):
    # TODO CAT04：用 Request 添加 Accept: application/json。
    # 用 urlopen 设置超时，在 with 内读取 bytes，返回 (raw, json.loads(raw))。
    # 教学下载只使用下面的两个固定官方地址。
    raise NotImplementedError("CAT04：请填写 HTTP 请求")


def download_one():
    folder = STATE / "download" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    status_url = API + "status.json"
    url = API + "target.json?limit=5&order_by=target_chembl_id"
    raw_status, status = fetch_json(status_url)
    raw, data = fetch_json(url)
    _, end_status = fetch_json(status_url)
    release = status["chembl_db_version"]
    if end_status["chembl_db_version"] != release:
        raise ValueError("下载期间来源版本发生变化，请重试。")
    folder.mkdir(parents=True)
    name = "targets-0001.json"
    (folder / "status.json").write_bytes(raw_status)
    (folder / name).write_bytes(raw)
    manifest = {
        "release": release, "scope": "pilot",
        "source_total": data["page_meta"]["total_count"],
        "downloaded_targets": len(data["targets"]),
        "files": [{
            "file": name, "url": url, "sha256": sha256(raw),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }],
    }
    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("inspect-pilot", "import-pilot", "show", "download-one"):
        sub.add_parser(action)
    sub.add_parser("import-download").add_argument("manifest", type=Path)
    args = parser.parse_args()
    check_data_location()
    try:
        if args.action == "inspect-pilot":
            inspect_pilot()
        elif args.action == "import-pilot":
            run_import(*pilot_files())
        elif args.action == "import-download":
            run_import(*downloaded_files(args.manifest))
        elif args.action == "show":
            show()
        else:
            download_one()
    except (NotImplementedError, URLError, TimeoutError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
