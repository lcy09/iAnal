"""Update-event helpers: payload/trigger hashing and invalidation planning.

The 2026Q3 quarterly report is an *update event* disclosed after the initial
``as_of=2026-09-30``.  Its manifest lives in ``data/updates/moore_2026q3/``.
Trigger idempotency:

    payload_sha256 = sha256(compact JSON of [{"source_id","sha256"}...] sorted by source_id)
    trigger_key    = sha256(project_id|event_type|event_natural_key|available_at|payload_sha256)
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .artifacts import canonical_json, read_json, sha256_file, sha256_hex
from .inputs import INITIAL_CUTOFF, update_manifest_path


def _valid_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def compute_payload_sha256(sources: list[dict]) -> str:
    """Hash the sorted ``(source_id, sha256)`` pairs of update sources."""

    payload = [
        {"source_id": str(s.get("source_id", "")), "sha256": str(s.get("sha256", ""))}
        for s in sorted(
            (s for s in sources if isinstance(s, dict)),
            key=lambda s: str(s.get("source_id", "")),
        )
    ]
    # Locked contract (matches scripts/build_manifests.py): compact JSON array, keys in
    # insertion order {"source_id","sha256"}, no key sorting.
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return sha256_hex(raw.encode("utf-8"))


def compute_trigger_key(
    project_id: str, event_type: str, event_natural_key: str, available_at: str, payload_sha256: str
) -> str:
    raw = f"{project_id}|{event_type}|{event_natural_key}|{available_at}|{payload_sha256}"
    return sha256_hex(raw.encode("utf-8"))


def load_update_manifest(root: str | Path) -> dict:
    return read_json(update_manifest_path(root))


def event_info(manifest: dict) -> dict:
    """Extract the event summary fields from an update manifest.

    The nested ``event`` object is authoritative when present; top-level copies
    are a convenience mirror only.
    """

    event = manifest.get("event") if isinstance(manifest.get("event"), dict) else {}

    def pick(key: str):
        val = event.get(key)
        if val not in (None, ""):
            return val
        return manifest.get(key)

    return {
        "event_id": pick("event_id"),
        "event_type": pick("event_type"),
        "event_natural_key": pick("event_natural_key"),
        "event_title": pick("event_title"),
        "published_at": pick("published_at"),
        "available_at": pick("available_at"),
        "payload_sha256": pick("payload_sha256"),
        "trigger_key": pick("trigger_key"),
    }


def _finding(code: str, anchor: str, observation: str, required_fix: str) -> dict:
    return {
        "code": code,
        "severity": "BLOCKER",
        "category": "update",
        "language": "n/a",
        "location": {"artifact": "data/updates/moore_2026q3/manifest.json", "anchor": anchor},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": "update manifest passes G-UPD-01 validation (fields, hashes, dates, trigger_key)",
    }


def validate_update_manifest(manifest: dict, root: str | Path, *, project_id: str = "evident-research") -> list[dict]:
    """Validate an update manifest (G-UPD-01 static part); return findings."""

    root = Path(root)
    findings: list[dict] = []
    if not isinstance(manifest, dict):
        return [_finding("UPD_BAD_MANIFEST", "manifest", "update manifest is not an object", "provide a JSON object")]

    info = event_info(manifest)
    event = manifest.get("event") if isinstance(manifest.get("event"), dict) else {}
    for key in ("event_id", "event_type", "event_natural_key", "event_title", "published_at", "available_at", "payload_sha256", "trigger_key"):
        if event and key in event and key in manifest and event.get(key) not in (None, "") and manifest.get(key) not in (None, "") and event.get(key) != manifest.get(key):
            findings.append(_finding(f"UPD_MIRROR_{key.upper()}", key, f"top-level {key} differs from event.{key}", "keep the top-level mirror consistent with event (or regenerate the manifest)"))
    for key in ("event_type", "event_natural_key", "event_title", "published_at", "available_at", "payload_sha256", "trigger_key"):
        if not info.get(key):
            findings.append(_finding(f"UPD_MISSING_{key.upper()}", key, f"missing required event field: {key}", f"add {key} to the update manifest"))
    for key in ("published_at", "available_at"):
        val = info.get(key)
        if val and not _valid_date(val):
            findings.append(_finding(f"UPD_BAD_{key.upper()}", key, f"{key} is not an ISO date: {val!r}", "use YYYY-MM-DD"))
    available_at = info.get("available_at")
    if _valid_date(available_at):
        if available_at <= INITIAL_CUTOFF:
            findings.append(_finding("UPD_ASOF_NOT_AFTER_CUTOFF", "available_at", f"update available_at {available_at} must be after initial cutoff {INITIAL_CUTOFF}", "use the actual disclosure date after 2026-09-30"))
        if _valid_date(info.get("published_at")) and info["published_at"] > available_at:
            findings.append(_finding("UPD_PUBLISHED_AFTER_AVAILABLE", "published_at", "published_at is after available_at", "set published_at <= available_at"))

    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        findings.append(_finding("UPD_NO_SOURCES", "sources", "update manifest has no sources", "list at least one public source with excerpt sha256"))
        return findings
    seen: set[str] = set()
    for idx, src in enumerate(sources):
        if not isinstance(src, dict):
            findings.append(_finding("UPD_BAD_SOURCE", f"sources[{idx}]", "source entry is not an object", "fix source entry"))
            continue
        sid = src.get("source_id")
        anchor = str(sid or f"sources[{idx}]")
        if not isinstance(sid, str) or not sid:
            findings.append(_finding("UPD_SOURCE_ID", anchor, "source_id missing", "provide a unique source_id"))
            continue
        if sid in seen:
            findings.append(_finding("UPD_DUPLICATE_SOURCE", anchor, f"duplicate source_id {sid}", "remove duplicate source"))
        seen.add(sid)
        for key in ("sha256", "size_bytes", "excerpt_file", "published_at", "available_at", "origin", "source_url", "license_note"):
            if key not in src or src.get(key) in (None, ""):
                findings.append(_finding(f"UPD_SOURCE_MISSING_{key.upper()}", anchor, f"source {sid} missing {key}", f"add {key} to source {sid}"))
        if src.get("origin") != "public":
            findings.append(_finding("UPD_SOURCE_ORIGIN", anchor, f"source {sid} origin must be 'public'", "use public sources only"))
        url = src.get("source_url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            findings.append(_finding("UPD_SOURCE_URL", anchor, f"source {sid} has invalid source_url", "provide http(s) URL"))
        for key in ("published_at", "available_at"):
            val = src.get(key)
            if val and not _valid_date(val):
                findings.append(_finding(f"UPD_SOURCE_BAD_{key.upper()}", anchor, f"source {sid} {key} invalid: {val!r}", "use YYYY-MM-DD"))
        s_avail = src.get("available_at")
        if _valid_date(s_avail):
            if s_avail <= INITIAL_CUTOFF:
                findings.append(_finding("UPD_SOURCE_BEFORE_CUTOFF", anchor, f"update source {sid} available_at {s_avail} must be after {INITIAL_CUTOFF}", "replace with post-cutoff disclosure"))
            if _valid_date(available_at) and s_avail > available_at:
                findings.append(_finding("UPD_SOURCE_AFTER_EVENT", anchor, f"update source {sid} available_at {s_avail} is after event available_at {available_at}", "remove future source"))
        rel = src.get("excerpt_file")
        if isinstance(rel, str) and rel:
            ep = (root / rel).resolve()
            try:
                ep.relative_to(root.resolve())
            except ValueError:
                findings.append(_finding("UPD_EXCERPT_PATH", anchor, f"excerpt path escapes project root: {rel}", "use a relative path inside the project"))
            else:
                if not ep.is_file():
                    findings.append(_finding("UPD_EXCERPT_MISSING", anchor, f"excerpt file not found: {rel}", "add the excerpt file or fix excerpt_file"))
                else:
                    raw = ep.read_bytes()
                    if src.get("size_bytes") != len(raw):
                        findings.append(_finding("UPD_EXCERPT_SIZE", anchor, f"excerpt size mismatch for {sid}: manifest {src.get('size_bytes')} != file {len(raw)}", "regenerate manifest with scripts/build_manifests.py"))
                    if src.get("sha256") != sha256_hex(raw):
                        findings.append(_finding("UPD_EXCERPT_SHA", anchor, f"excerpt sha256 mismatch for {sid}", "regenerate manifest with scripts/build_manifests.py"))

    payload = compute_payload_sha256(sources)
    if info.get("payload_sha256") and info["payload_sha256"] != payload:
        findings.append(_finding("UPD_PAYLOAD_SHA", "payload_sha256", "payload_sha256 does not match recomputed update sources hash", "recompute payload_sha256 from sorted [source_id, sha256] pairs"))
    if info.get("event_type") and info.get("event_natural_key") and _valid_date(available_at):
        expected_trigger = compute_trigger_key(project_id, str(info["event_type"]), str(info["event_natural_key"]), str(available_at), payload)
        if info.get("trigger_key") and info["trigger_key"] != expected_trigger:
            findings.append(_finding("UPD_TRIGGER_KEY", "trigger_key", "trigger_key does not match recomputed value", "recompute trigger_key with the locked formula"))
    return findings


def invalidation_plan(
    event_type: str | None,
    config: dict,
    *,
    event_natural_key: str | None = None,
    risk_disclosure_changed: bool = False,
) -> dict:
    """Return which sections must be regenerated for an update event."""

    updates_cfg = config.get("updates", {}) if isinstance(config, dict) else {}
    demo = updates_cfg.get("demo_event", {}) if isinstance(updates_cfg, dict) else {}
    required = list(config.get("sections", {}).get("required", []))
    removed = list(config.get("sections", {}).get("removed", []))
    known = bool(event_type) and event_type == demo.get("event_type")
    if event_natural_key is not None and known and demo.get("event_natural_key"):
        known = event_natural_key == demo.get("event_natural_key")
    if known:
        must = list(updates_cfg.get("invalidated_sections", ["financials", "valuation", "summary"]))
        reusable = list(updates_cfg.get("reusable_if_evidence_unchanged", ["business", "industry", "risks"]))
        if risk_disclosure_changed and "risks" in reusable:
            reusable.remove("risks")
            if "risks" not in must:
                must.append("risks")
        must = [s for s in must if s in required]
        reusable = [s for s in reusable if s in required and s not in must]
        return {
            "known": True,
            "must_regenerate": must,
            "reusable_if_evidence_unchanged": reusable,
            "removed": removed,
            "as_of_rule": demo.get("as_of_rule", "event.available_at"),
            "unknown_event": None,
        }
    return {
        "known": False,
        "must_regenerate": list(required),
        "reusable_if_evidence_unchanged": [],
        "removed": removed,
        "as_of_rule": "event.available_at",
        "unknown_event": "invalidate_all",
    }
