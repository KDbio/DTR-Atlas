"""Download a ChEMBL target catalog or import the checked-in pilot samples."""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.error import URLError
from urllib.request import Request, urlopen

from psycopg import connect

from local_db import DISK, ROOT, STATE, check_data_location, connection_options


API = "https://www.ebi.ac.uk/chembl/api/data/"
DOWNLOADS = DISK / "catalog-downloads"
PILOT = DISK / "samples" / "可行性验证"
GENERAL = DISK / "samples" / "项目计划书" / "通用导入验证"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def download_json(url):
    parsed = urlsplit(url)
    if (parsed.scheme, parsed.netloc) != ("https", "www.ebi.ac.uk"):
        raise ValueError(f"意外的 ChEMBL URL：{url}")
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=25) as response:
        raw = response.read()
    return raw, json.loads(raw)


def download(max_pages):
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = DOWNLOADS / stamp
    folder.mkdir()
    status_raw, status = download_json(API + "status.json")
    (folder / "status-start.json").write_bytes(status_raw)
    release = status["chembl_db_version"]
    url = API + "target.json?limit=100&order_by=target_chembl_id"
    files = []
    seen_ids = set()
    seen_urls = set()
    total = None
    while url and (max_pages is None or len(files) < max_pages):
        if url in seen_urls:
            raise ValueError("ChEMBL 返回了重复的分页 URL。")
        seen_urls.add(url)
        raw, page = download_json(url)
        meta = page["page_meta"]
        if total is None:
            total = meta["total_count"]
        if meta["total_count"] != total:
            raise ValueError("下载中目录总数发生变化。")
        label = f"targets-{len(files) + 1:04d}.json"
        (folder / label).write_bytes(raw)
        files.append({
            "file": label, "url": url, "sha256": digest(raw),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        })
        for target in page["targets"]:
            key = target["target_chembl_id"]
            if key in seen_ids:
                raise ValueError(f"目录分页中出现重复靶点：{key}")
            seen_ids.add(key)
        url = urljoin(url, meta["next"]) if meta["next"] else None
    end_raw, end_status = download_json(API + "status.json")
    (folder / "status-end.json").write_bytes(end_raw)
    if end_status["chembl_db_version"] != release:
        raise ValueError("下载中 ChEMBL 发布版本发生变化。")
    if not url and len(seen_ids) != total:
        raise ValueError(f"目录计数不符：取得 {len(seen_ids)} 条，接口报告 {total} 条。")
    manifest = {
        "release": release, "scope": "pilot" if url else "catalog",
        "source_total": total, "downloaded_targets": len(seen_ids), "files": files,
    }
    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"{release}：取得 {len(seen_ids)}/{total} 条靶点，清单位于 {path}")


def pilot_files():
    files = []
    for prefix, folder, names in (
        ("pilot", PILOT, {"targets"}),
        ("general", GENERAL, {
            "acetylcholinesterase", "cell_line", "dopamine_receptor",
            "organism", "protein_complex", "protein_family", "single_protein",
        }),
    ):
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        selected = [entry for entry in manifest if entry["name"] in names and entry["ok"]]
        if {entry["name"] for entry in selected} != names:
            raise ValueError(f"{folder} 的样例清单不完整。")
        for entry in selected:
            name = entry["name"]
            path = folder / entry.get("file", f"{name}.json")
            files.append({
                "path": path, "label": f"{prefix}/{name}.json",
                "url": entry["url"], "sha256": entry["sha256"],
                "retrieved_at": entry.get("retrieved_at_utc") or entry["retrieved_at"],
            })
    status = json.loads((PILOT / "raw" / "chembl_status.json").read_text(encoding="utf-8"))
    return status["chembl_db_version"], "pilot", files, None


def downloaded_files(path):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    scope = manifest["scope"]
    count = manifest["downloaded_targets"]
    if not count or (scope == "catalog" and count != manifest["source_total"]):
        raise ValueError("目录清单中的靶点数不符合导入范围。")
    files = []
    for entry in manifest["files"]:
        name = entry["file"]
        if Path(name).name != name:
            raise ValueError(f"清单文件名需位于清单同级目录：{name}")
        files.append({**entry, "path": path.parent / name, "label": name})
    return manifest["release"], scope, files, count


def run_import(release, scope, files, expected_count, *, connection=None):
    metadata = sorted((f["label"], f["sha256"], f["url"]) for f in files)
    manifest_key = digest(json.dumps([release, scope, metadata]).encode("utf-8"))
    schema = (ROOT / "db" / "001_catalog.sql").read_text(encoding="utf-8")
    with (nullcontext(connection) if connection is not None else connect(**connection_options())) as conn:
        conn.execute(schema)
        conn.execute((ROOT / "db/catalog_v2.sql").read_text())
        result = conn.execute(
            """INSERT INTO drugtarget.dataset_snapshot (source_release, manifest_sha256, scope)
               VALUES (%s, %s, %s) ON CONFLICT (manifest_sha256) DO NOTHING
               RETURNING snapshot_id""",
            (release, manifest_key, scope),
        ).fetchone()
        if result is None:
            print("同一快照已导入，跳过重复写入。")
            return conn.execute(
                "SELECT snapshot_id FROM drugtarget.dataset_snapshot WHERE manifest_sha256=%s",
                (manifest_key,),
            ).fetchone()[0]
        snapshot_id = result[0]
        targets = {}
        components = {}
        links = {}
        for source in files:
            raw = source["path"].read_bytes()
            if digest(raw) != source["sha256"]:
                raise ValueError(f"SHA-256 不匹配：{source['path']}")
            payload = json.loads(raw)
            file_id = conn.execute(
                """INSERT INTO drugtarget.source_file
                   (snapshot_id, file_label, url, sha256, retrieved_at)
                   VALUES (%s, %s, %s, %s, %s) RETURNING file_label""",
                (snapshot_id, source["label"], source["url"], source["sha256"],
                 source["retrieved_at"]),
            ).fetchone()[0]
            for record in payload.get("targets", [payload]):
                target_id = record["target_chembl_id"]
                target = (record.get("pref_name"), record["target_type"],
                          record.get("organism"), record.get("tax_id"))
                if target_id in targets and targets[target_id][0] != target:
                    raise ValueError(f"同一靶点具有冲突字段：{target_id}")
                targets.setdefault(target_id, (target, file_id))
                for item in record.get("target_components") or []:
                    component_id = item["component_id"]
                    component = (item.get("component_type"), item.get("accession"),
                                 item.get("component_description"))
                    if component_id in components and components[component_id] != component:
                        raise ValueError(f"同一组件具有冲突字段：{component_id}")
                    components[component_id] = component
                    key = (target_id, component_id)
                    relation = item.get("relationship")
                    if key in links and links[key] != relation:
                        raise ValueError(f"同一靶点、组件组合具有冲突关系：{key}")
                    links[key] = relation
        if not targets or (expected_count is not None and len(targets) != expected_count):
            raise ValueError("去重后靶点数量与清单不一致。")
        with conn.cursor() as cur:
            taxa = {}
            for attrs, _ in targets.values():
                name, tax = attrs[2:]
                if tax is None:
                    continue
                if name and taxa.get(tax) and taxa[tax] != name:
                    name = min(name, taxa[tax], key=lambda v: (len(v), v))
                taxa[tax] = name or taxa.get(tax)
            cur.executemany("INSERT INTO drugtarget.taxon VALUES (%s,%s,%s)",
                            [(snapshot_id, tax, name) for tax, name in taxa.items()])
            cur.executemany(
                """INSERT INTO drugtarget.target
                   (snapshot_id, chembl_id, name, target_type, unclassified_name, taxon_id, file_label)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                [(snapshot_id, key, *attrs[:2], attrs[2] if attrs[3] is None else None, attrs[3], file_id) for key, (attrs, file_id) in targets.items()],
            )
            cur.executemany(
                """INSERT INTO drugtarget.component
                   (snapshot_id, chembl_component_id, component_type, accession, description)
                   VALUES (%s, %s, %s, %s, %s)""",
                [(snapshot_id, key, *attrs) for key, attrs in components.items()],
            )
            cur.executemany(
                """INSERT INTO drugtarget.target_component
                   (snapshot_id, chembl_id, chembl_component_id, relationship)
                   VALUES (%s, %s, %s, %s)""",
                [(snapshot_id, *key, relation) for key, relation in links.items()],
            )
    print(f"快照 {snapshot_id}：{len(targets)} 个靶点，{len(components)} 个组件，{len(links)} 条关联。")
    return snapshot_id


def show_catalog():
    with connect(**connection_options()) as conn:
        snapshots = conn.execute(
            """SELECT snapshot_id, source_release, scope FROM drugtarget.dataset_snapshot
               ORDER BY snapshot_id"""
        ).fetchall()
        for snapshot_id, release, scope in snapshots:
            rows = conn.execute(
                """SELECT t.target_type, count(DISTINCT t.chembl_id), count(tc.chembl_component_id)
                   FROM drugtarget.target t LEFT JOIN drugtarget.target_component tc
                       USING (snapshot_id, chembl_id)
                   WHERE t.snapshot_id = %s GROUP BY t.target_type ORDER BY t.target_type""",
                (snapshot_id,),
            )
            print(f"快照 {snapshot_id}｜{release}｜{scope}｜类型 / 靶点数 / 关联数")
            for row in rows:
                print(*row, sep=" / ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    task = sub.add_parser("download")
    pages = task.add_mutually_exclusive_group()
    pages.add_argument("--max-pages", type=int, default=1)
    pages.add_argument("--all", action="store_true")
    sub.add_parser("import-pilot")
    task = sub.add_parser("import-download")
    task.add_argument("manifest", type=Path)
    sub.add_parser("show")
    args = parser.parse_args()
    check_data_location()
    if args.action == "download":
        if args.max_pages < 1:
            parser.error("--max-pages 必须至少为 1")
        try:
            download(None if args.all else args.max_pages)
        except (URLError, TimeoutError) as exc:
            parser.exit(1, f"连接 ChEMBL 失败：{exc}。可先使用 import-pilot。\n")
    elif args.action == "import-pilot":
        run_import(*pilot_files())
    elif args.action == "import-download":
        run_import(*downloaded_files(args.manifest))
    else:
        show_catalog()


if __name__ == "__main__":
    main()
