#!/usr/bin/env python3
"""Regenerate the P1 frozen data manifests for iAnal / evident-research.

Scans the frozen excerpt files under:
  data/companies/moore_threads/sources/*.md   -> data/companies/moore_threads/manifest.json
  data/updates/moore_2026q3/sources/*.md      -> data/updates/moore_2026q3/manifest.json

For every excerpt file it parses the metadata table at the top of the file,
computes sha256 / size_bytes from the file bytes, and writes the manifest.
It also computes the update event's payload_sha256 and trigger_key.

Standard library only. Run from the project root:
    python scripts/build_manifests.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ID = "evident-research"
COMPANY_ID = "ianal"
RETRIEVED_AT = "2026-12-20"

META_KEYS = [
    "source_id",
    "title",
    "publisher",
    "doc_type",
    "fiscal_period",
    "entity",
    "published_at",
    "available_at",
    "retrieved_at",
    "origin",
    "source_url",
    "language",
    "locator_scheme",
    "license_note",
]

SUBJECT = {
    "name_zh": "摩尔线程",
    "name_en": "Moore Threads",
    "ticker": "688795.SH",
    "exchange": "上海证券交易所科创板",
    "company_full_name": "摩尔线程智能科技（北京）股份有限公司",
}


def parse_header(path: Path) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        key = cells[0].strip("` ")
        if key in META_KEYS and key not in meta:
            meta[key] = cells[1].strip().strip("` ")
    return meta


def build_sources(directory: Path) -> list[dict[str, object]]:
    sources: list[dict[str, object]] = []
    for path in sorted(directory.glob("*.md")):
        meta = parse_header(path)
        missing = [k for k in META_KEYS if k not in meta]
        if missing:
            raise SystemExit(f"{path.name}: missing metadata fields: {missing}")
        raw = path.read_bytes()
        entry: dict[str, object] = {k: meta[k] for k in META_KEYS}
        entry["excerpt_file"] = path.relative_to(ROOT).as_posix()
        entry["sha256"] = hashlib.sha256(raw).hexdigest()
        entry["size_bytes"] = len(raw)
        sources.append(entry)
    sources.sort(key=lambda s: str(s["source_id"]))
    ids = [str(s["source_id"]) for s in sources]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate source_id in " + str(directory))
    if not sources:
        raise SystemExit("no excerpt files found in " + str(directory))
    return sources


def write_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def build_initial_manifest() -> dict[str, object]:
    sources = build_sources(ROOT / "data" / "companies" / "moore_threads" / "sources")
    manifest: dict[str, object] = {
        "manifest_version": "1.0",
        "schema_version": "1.0",
        "project_id": PROJECT_ID,
        "company_id": COMPANY_ID,
        "company_name": "iAnal",
        "subject": SUBJECT,
        "as_of": "2026-09-30",
        "origin": "public",
        "retrieved_at": RETRIEVED_AT,
        "raw_dir": "data/raw",
        "raw_policy": "完整第三方原件仅存本地 data/raw/（gitignored），不入库、不提交；仓库只保留必要短摘录与来源信息。",
        "locator_scheme": "官方 PDF：页码（页脚 x / N）+ 章节/表；新闻/行情：文章标题 + 段落/表格行",
        "source_count": len(sources),
        "sources": sources,
    }
    out = ROOT / "data" / "companies" / "moore_threads" / "manifest.json"
    write_json(out, manifest)
    return manifest


def build_update_manifest() -> dict[str, object]:
    sources = build_sources(ROOT / "data" / "updates" / "moore_2026q3" / "sources")
    payload = json.dumps(
        [{"source_id": s["source_id"], "sha256": s["sha256"]} for s in sources],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    payload_sha256 = hashlib.sha256(payload.encode("utf-8")).hexdigest()

    event_type = "quarterly_report"
    event_natural_key = "moore_threads_2026q3_report"
    available_at = "2026-10-29"
    published_at = "2026-10-28"
    trigger_input = f"{PROJECT_ID}|{event_type}|{event_natural_key}|{available_at}|{payload_sha256}"
    trigger_key = hashlib.sha256(trigger_input.encode("utf-8")).hexdigest()

    event = {
        "event_id": "UPD-MOORE-2026Q3-01",
        "event_type": event_type,
        "event_natural_key": event_natural_key,
        "event_title": "摩尔线程 2026 年第三季度报告",
        "published_at": published_at,
        "available_at": available_at,
        "as_of_rule": "event.available_at",
        "payload_sha256": payload_sha256,
        "trigger_key": trigger_key,
        "trigger_key_algorithm": "sha256(project_id + \"|\" + event_type + \"|\" + event_natural_key + \"|\" + available_at + \"|\" + payload_sha256)",
        "payload_definition": "payload = JSON array (sorted by source_id) of {source_id, sha256} for all update sources; sha256 over UTF-8 of compact JSON (ensure_ascii=False, separators=(',',':'))",
    }

    manifest: dict[str, object] = {
        "manifest_version": "1.0",
        "schema_version": "1.0",
        "project_id": PROJECT_ID,
        "company_id": COMPANY_ID,
        "company_name": "iAnal",
        "subject": SUBJECT,
        "origin": "public",
        "retrieved_at": RETRIEVED_AT,
        "raw_dir": "data/raw",
        "update_kind": "linked_update_event",
        "applies_to_initial_as_of": "2026-09-30",
        "event": event,
        # top-level mirrors for convenient gate/test access
        "event_id": event["event_id"],
        "event_type": event_type,
        "event_natural_key": event_natural_key,
        "event_title": event["event_title"],
        "published_at": published_at,
        "available_at": available_at,
        "as_of_rule": "event.available_at",
        "payload_sha256": payload_sha256,
        "trigger_key": trigger_key,
        "affected_sections": {
            "must_regenerate": ["financials", "valuation", "summary"],
            "reusable_if_evidence_unchanged": ["business", "industry", "risks"],
            "removed": ["catalysts"],
            "unknown_event": "invalidate_all",
        },
        "source_count": len(sources),
        "sources": sources,
    }
    out = ROOT / "data" / "updates" / "moore_2026q3" / "manifest.json"
    write_json(out, manifest)
    return manifest


def main() -> int:
    initial = build_initial_manifest()
    update = build_update_manifest()
    print(f"initial manifest: {len(initial['sources'])} sources -> data/companies/moore_threads/manifest.json")
    print(f"update manifest:  {len(update['sources'])} sources -> data/updates/moore_2026q3/manifest.json")
    print(f"update trigger_key: {update['trigger_key']}")
    print(f"update payload_sha256: {update['payload_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
