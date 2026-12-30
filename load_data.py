"""把已有清单中的来源记录映射到关系表。所有写入使用调用方的事务。"""
from datetime import datetime
from decimal import Decimal
import json

from psycopg import sql
from catalog import PILOT, digest


def read_bundle(folder=PILOT):
    """先核对字节，再解析。清单也参与批次标识。"""
    manifest = (folder / "manifest.json").read_bytes()
    files, data = {}, {}
    for entry in json.loads(manifest):
        name = entry["name"]
        path = (folder / entry["file"]).resolve()
        if not path.is_relative_to(folder.resolve()) or not entry["ok"] or name in files:
            raise ValueError(f"清单路径、状态或名称异常 {name}")
        raw = path.read_bytes()
        if digest(raw) != entry["sha256"]:
            raise ValueError(f"SHA-256 不匹配 {path}")
        files[name] = entry
        data[name] = json.loads(raw, parse_float=Decimal)
    return digest(manifest), files, data


def label(name):
    return f"pilot/{name}.json"


def put(conn, sid, table, **values):
    """列名来自程序，值通过 psycopg 参数发送。"""
    fields = {"snapshot_id": sid, **values}
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(",").join(map(sql.Identifier, fields)),
        sql.SQL(",").join(sql.Placeholder() for _ in fields),
    )
    conn.execute(query, tuple(fields.values()))


def number(value):
    if value is None or value == "":
        return None
    n = Decimal(str(value))
    if not n.is_finite():
        raise ValueError("非有限数值")
    return n


def activity_fields(row):
    """保持一行一次测定，界限符和可疑重复标记不能丢。"""
    return dict(
        activity_id=row["activity_id"], compound_id=row["molecule_chembl_id"],
        assay_id=row["assay_chembl_id"], document_id=row.get("document_chembl_id"),
        published_type=row.get("type"), published_relation=row.get("relation"),
        published_value=number(row.get("value")), published_units=row.get("units"),
        standard_type=row.get("standard_type"), standard_relation=row.get("standard_relation"),
        standard_value=number(row.get("standard_value")), standard_units=row.get("standard_units"),
        potential_duplicate={0: False, 1: True, None: None}[row.get("potential_duplicate")],
        data_validity_comment=row.get("data_validity_comment"),
    )


def load_evidence(conn, sid, data):
    # 优先使用详情文件。没有详情时只取 activity 本身能证明的字段。
    c, d = data["sample_compound"], data["sample_document"]
    compounds = {c["molecule_chembl_id"]: dict(
        name=c.get("pref_name"), canonical_smiles=(c.get("molecule_structures") or {}).get("canonical_smiles"),
        max_phase=c.get("max_phase"), file_label=label("sample_compound"))}
    docs = {d["document_chembl_id"]: dict(
        pubmed_id=d.get("pubmed_id"), doi=d.get("doi"), title=d.get("title"),
        pub_year=d.get("year"), journal=d.get("journal"), file_label=label("sample_document"))}
    assays = {}
    for name in ("egfr_assay", "egfr_strict_assays"):
        for row in data[name].get("assays", [data[name]]):
            doc = row.get("document_chembl_id")
            if doc:
                docs.setdefault(doc, dict(file_label=label(name)))
            assays[row["assay_chembl_id"]] = dict(
                target_id=row["target_chembl_id"], document_id=doc, assay_type=row.get("assay_type"),
                confidence_score=row.get("confidence_score"), relationship_type=row.get("relationship_type"),
                description=row.get("description"), variant_description=(row.get("variant_sequence") or {}).get("mutation"),
                file_label=label(name))
    activities = {}
    for name in ("egfr_activities", "egfr_strict_activity_sample"):
        for row in data[name]["activities"]:
            item = activity_fields(row)
            aid, cid, did = item["assay_id"], item["compound_id"], item["document_id"]
            compounds.setdefault(cid, dict(name=row.get("molecule_pref_name"),
                                           canonical_smiles=row.get("canonical_smiles"), file_label=label(name)))
            if did and (did not in docs or "pub_year" not in docs[did]):
                docs[did] = dict(pub_year=row.get("document_year"), journal=row.get("document_journal"),
                                 file_label=label(name))
            assay = assays.setdefault(aid, dict(
                target_id=row["target_chembl_id"], assay_type=row.get("assay_type"),
                description=row.get("assay_description"), file_label=label(name)))
            if assay["target_id"] != row["target_chembl_id"]:
                raise ValueError(f"实验靶点冲突 {aid}")
            key = item["activity_id"]
            if activities.setdefault(key, (item, name))[0] != item:
                raise ValueError(f"测定字段冲突 {key}")
    for key, attrs in compounds.items():
        put(conn, sid, "compound", compound_id=key, **attrs)
    for key, attrs in docs.items():
        put(conn, sid, "document", document_id=key, **attrs)
    for key, attrs in assays.items():
        put(conn, sid, "assay", assay_id=key, **attrs)
    for item, name in activities.values():
        put(conn, sid, "activity", **item, file_label=label(name))


def split_id(raw):
    """将带版本的稳定 ID 拆为字符串和整数。"""
    if not raw:
        return None, None
    stable, dot, version = raw.partition(".")
    return stable, int(version) if dot else None


def load_rna(conn, sid, data, batch):
    u, g, seq = data["egfr_uniprot"], data["egfr_ensembl"], data["egfr_cdna"]
    acc, tax = u["primaryAccession"], u["organism"]["taxonId"]
    if not conn.execute("""
        SELECT 1 FROM component c JOIN target_component tc USING(snapshot_id,chembl_component_id)
        JOIN target t USING(snapshot_id,chembl_id)
        WHERE c.snapshot_id=%s AND c.component_type='PROTEIN' AND c.accession=%s AND t.taxon_id=%s
        """, (sid, acc, tax)).fetchone():
        raise ValueError("样例的蛋白 accession 与靶点物种无法核对")
    if g["species"].lower().replace("_", " ") != u["organism"]["scientificName"].lower():
        raise ValueError("Ensembl 与 UniProt 物种不符")
    functions = [t["value"] for c in u["comments"] if c["commentType"] == "FUNCTION"
                 for t in c.get("texts", [])]
    put(conn, sid, "protein", accession=acc, taxon_id=tax,
        name=u["proteinDescription"]["recommendedName"]["fullName"]["value"],
        function_text="\n".join(functions) or None, file_label=label("egfr_uniprot"))
    put(conn, sid, "gene", gene_id=g["id"], version=g["version"], symbol=g.get("display_name"),
        species=g["species"], assembly=g["assembly_name"], region=g.get("seq_region_name"),
        file_label=label("egfr_ensembl"))
    transcripts = {}
    for t in g["Transcript"]:
        if t["Parent"] != g["id"]:
            raise ValueError("转录本的亲本基因不一致")
        tr = t.get("Translation") or {}
        if tr.get("id"):
            conn.execute("INSERT INTO translation VALUES (%s,%s,%s)", (sid,tr["id"],tr.get("version")))
        transcripts[t["id"]] = t
        put(conn, sid, "transcript", transcript_id=t["id"], version=t["version"], gene_id=t["Parent"],
            biotype=t["biotype"], is_canonical=bool(t["is_canonical"]), start_pos=t["start"],
            end_pos=t["end"], strand=t["strand"], translation_id=tr.get("id"),
            file_label=label("egfr_ensembl"))
    ref = transcripts[seq["id"]]
    if seq["version"] != ref["version"] or len(seq["seq"]) != ref["length"] or seq["molecule"] != "dna":
        raise ValueError("cDNA 版本、长度或分子类型不符")
    put(conn, sid, "cdna", transcript_id=seq["id"], sequence=seq["seq"], file_label=label("egfr_cdna"))
    for x in u["uniProtKBCrossReferences"]:
        if x["database"] != "Ensembl":
            continue
        props = {p["key"]: p["value"] for p in x["properties"]}
        tid, tv = split_id(x["id"])
        gid, gv = split_id(props.get("GeneId"))
        pid, pv = split_id(props.get("ProteinId"))
        if tid not in transcripts:
            put(conn, sid, "import_reject", batch_key=batch, file_label=label("egfr_uniprot"),
                record_key=x["id"] + "/" + x.get("isoformId", acc), reason="缺少 Ensembl 转录本")
            continue
        conn.execute("INSERT INTO isoform VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                     (sid, x.get("isoformId") or acc, acc))
        put(conn, sid, "protein_transcript_map", transcript_id=tid,
            isoform_id=x.get("isoformId") or acc, ref_transcript_version=tv, ref_gene_id=gid,
            ref_gene_version=gv, ref_translation_id=pid, ref_translation_version=pv,
            file_label=label("egfr_uniprot"))


def load_go(conn, sid, data):
    u = data["egfr_uniprot"]
    acc = u["primaryAccession"]
    terms = {t["id"]: t for t in data["sample_go_term"]["results"]}
    seen = set()
    for row in data["egfr_go"]["results"]:
        if row["geneProductId"] != "UniProtKB:" + acc or row["taxonId"] != u["organism"]["taxonId"]:
            raise ValueError("GO 注释的蛋白或物种不一致")
        go = row["goId"]
        if go not in seen:
            term = terms.get(go, {})
            put(conn, sid, "go_term", go_id=go, name=term.get("name") or row.get("goName"),
                aspect=term.get("aspect") or row["goAspect"], is_obsolete=term.get("isObsolete"),
                file_label=label("sample_go_term" if term else "egfr_go"))
            seen.add(go)
        put(conn, sid, "annotation", annotation_id=row["id"], accession=acc, go_id=go,
            qualifier=row.get("qualifier"), evidence=row.get("goEvidence"), eco=row.get("evidenceCode"),
            assigned_by=row.get("assignedBy"), annotated_on=datetime.strptime(row["date"], "%Y%m%d").date(),
            file_label=label("egfr_go"))
        for ref in (row.get("reference") or "").split("|"):
            if ref:
                put(conn, sid, "annotation_reference", annotation_id=row["id"], reference_id=ref)


def enrich(conn, sid, bundle):
    batch, files, data = bundle
    current = conn.execute("SELECT batch_key FROM import_batch WHERE snapshot_id=%s", (sid,)).fetchall()
    if current:
        if current != [(batch,)]:
            raise ValueError("已有其他批次。变更样例须创建新快照。")
        return False
    for name, entry in files.items():
        if name != "targets":  # 已由目录导入器写入
            put(conn, sid, "source_file", file_label=label(name), url=entry["url"],
                sha256=entry["sha256"], retrieved_at=entry["retrieved_at_utc"])
    conn.execute("INSERT INTO batch_manifest VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                 (batch, files["egfr_uniprot"]["release_headers"].get("X-UniProt-Release"),
                  data["ensembl_release"]["releases"][0]))
    put(conn, sid, "import_batch", batch_key=batch)
    load_evidence(conn, sid, data)
    load_rna(conn, sid, data, batch)
    load_go(conn, sid, data)
    conn.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_mapping_counts")
    conn.execute("""
        INSERT INTO enrichment_record
        SELECT c.snapshot_id,c.chembl_component_id,p.provider,
          CASE WHEN c.component_type IS DISTINCT FROM 'PROTEIN' THEN 'not_applicable'
               WHEN u.accession IS NULL THEN 'pending'
               WHEN p.provider='UniProt' THEN 'mapped'
               WHEN p.provider='Ensembl' AND EXISTS
                    (SELECT FROM v_mapping m WHERE (m.snapshot_id,m.accession)=(c.snapshot_id,c.accession))
                    THEN 'mapped'
               WHEN p.provider='QuickGO' AND EXISTS
                    (SELECT FROM annotation a WHERE (a.snapshot_id,a.accession)=(c.snapshot_id,c.accession))
                    THEN 'mapped'
               ELSE 'unmapped' END
        FROM component c LEFT JOIN protein u USING(snapshot_id,accession)
        CROSS JOIN (VALUES ('UniProt'),('Ensembl'),('QuickGO')) p(provider)
        WHERE c.snapshot_id=%s""", (sid,))
    return True
