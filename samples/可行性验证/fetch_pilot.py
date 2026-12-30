"""只获取开题可行性样例；不是项目完整 ETL。不需要第三方 Python 包。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
URLS = {
    "chembl_status": "https://www.ebi.ac.uk/chembl/api/data/status.json",
    "targets": "https://www.ebi.ac.uk/chembl/api/data/target.json?target_chembl_id__in=CHEMBL203,CHEMBL1824,CHEMBL3717,CHEMBL4247,CHEMBL279&limit=20",
    "egfr_activities": "https://www.ebi.ac.uk/chembl/api/data/activity.json?target_chembl_id=CHEMBL203&standard_type=IC50&assay_type=B&limit=20&order_by=activity_id",
    "egfr_assay": "https://www.ebi.ac.uk/chembl/api/data/assay/CHEMBL674637.json",
    "sample_compound": "https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL68920.json",
    "sample_document": "https://www.ebi.ac.uk/chembl/api/data/document/CHEMBL1134862.json",
    "egfr_uniprot": "https://rest.uniprot.org/uniprotkb/P00533.json",
    "egfr_ensembl": "https://rest.ensembl.org/lookup/id/ENSG00000146648?expand=1&content-type=application/json",
    "ensembl_release": "https://rest.ensembl.org/info/data?content-type=application/json",
    "egfr_go": "https://www.ebi.ac.uk/QuickGO/services/annotation/search?geneProductId=UniProtKB%3AP00533&limit=5&page=1",
    "egfr_cdna": "https://rest.ensembl.org/sequence/id/ENST00000275493?type=cdna&content-type=application/json",
    "egfr_strict_assays": "https://www.ebi.ac.uk/chembl/api/data/assay.json?target_chembl_id=CHEMBL203&confidence_score=9&assay_type=B&limit=5&order_by=assay_chembl_id",
    "sample_go_term": "https://www.ebi.ac.uk/QuickGO/services/ontology/go/terms/GO%3A1900087",
}


def fetch(item):
    name, url = item
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "BIO3514-course-feasibility/1.0"})
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read()
                data = json.loads(raw)
                release_headers = {k: v for k, v in response.headers.items() if k.lower().startswith("x-uniprot")}
            RAW.mkdir(parents=True, exist_ok=True)
            (RAW / f"{name}.json").write_bytes(raw)
            return {"name": name, "url": url, "ok": True, "file": f"raw/{name}.json", "sha256": sha256(raw).hexdigest(), "bytes": len(raw), "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "release_headers": release_headers}, data
        except Exception as exc:
            if attempt == 2:
                return {"name": name, "url": url, "ok": False, "error": str(exc)}, None
            time.sleep(attempt + 1)


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(fetch, URLS.items()))
    strict = next((payload for meta, payload in results if meta["name"] == "egfr_strict_assays" and meta["ok"]), {})
    assay_ids = [a["assay_chembl_id"] for a in strict.get("assays", [])]
    if assay_ids:
        url = "https://www.ebi.ac.uk/chembl/api/data/activity.json?assay_chembl_id__in=" + ",".join(assay_ids) + "&standard_type=IC50&limit=5&order_by=activity_id"
        results.append(fetch(("egfr_strict_activity_sample", url)))
    manifest = [meta for meta, _ in results]
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    data = {meta["name"]: payload for meta, payload in results if meta["ok"]}
    summary = {"successful_requests": sum(x["ok"] for x in manifest), "total_requests": len(manifest)}
    summary["targets"] = [{"id": t["target_chembl_id"], "name": t["pref_name"], "type": t["target_type"], "tax_id": t["tax_id"], "components": [{"accession": c["accession"], "component_type": c["component_type"]} for c in t["target_components"]]} for t in data.get("targets", {}).get("targets", [])]
    summary["chembl"] = data.get("chembl_status")
    summary["ensembl"] = data.get("ensembl_release")
    e = data.get("egfr_ensembl", {})
    summary["egfr_gene"] = {"id": e.get("id"), "version": e.get("version"), "assembly": e.get("assembly_name"), "transcript_count": len(e.get("Transcript", [])), "protein_coding_count": sum(t.get("biotype") == "protein_coding" for t in e.get("Transcript", [])), "canonical_transcript": e.get("canonical_transcript")}
    summary["activities_total_before_quality_filter"] = data.get("egfr_activities", {}).get("page_meta", {}).get("total_count")
    fields = ["activity_id", "molecule_chembl_id", "assay_chembl_id", "document_chembl_id", "type", "value", "units", "relation", "standard_type", "standard_relation", "standard_value", "standard_units", "data_validity_comment", "potential_duplicate"]
    summary["activities_first_five"] = [{k: a.get(k) for k in fields} for a in data.get("egfr_activities", {}).get("activities", [])[:5]]
    a = data.get("egfr_assay", {})
    summary["assay"] = {k: a.get(k) for k in ["assay_chembl_id", "target_chembl_id", "assay_type", "confidence_score", "relationship_type", "description", "variant_sequence"]}
    summary["uniprot_ensembl_xrefs"] = [x for x in data.get("egfr_uniprot", {}).get("uniProtKBCrossReferences", []) if x["database"] == "Ensembl"]
    summary["go_sample"] = data.get("egfr_go", {})
    s = data.get("egfr_cdna", {})
    summary["sequence"] = {"id": s.get("id"), "molecule": s.get("molecule"), "length": len(s.get("seq", "")), "alphabet": sorted(set(s.get("seq", "")))}
    summary["strict_assay_total"] = strict.get("page_meta", {}).get("total_count")
    summary["strict_activity_sample"] = [{k: a.get(k) for k in fields} for a in data.get("egfr_strict_activity_sample", {}).get("activities", [])]
    summary["go_term"] = data.get("sample_go_term")
    (ROOT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
