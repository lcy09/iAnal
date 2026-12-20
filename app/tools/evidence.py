"""Deterministic evidence helpers and G-EVD-01 checks (Python stdlib only).

Public API
----------
``normalize_text(text)``
    Replace NBSP / ideographic spaces with a normal space, normalize line
    endings, collapse whitespace runs to one space and strip.
``excerpt_search_text(raw_md)``
    Prepare frozen excerpt Markdown for quote matching: blockquote lines
    (``> ...``) lose the leading ``>`` and one optional following space, then
    the joined text is normalized.
``quote_hash(quote)``
    ``"sha256:" + sha256(normalize_text(quote) as UTF-8)``.
``evidence_set_hash(evidence_doc)``
    Deterministic hash over the canonically sorted list of
    ``{"evidence_id", "source_id", "quote_hash"}`` tuples.
``dedupe_evidence(evidence_doc)``
    Return a NEW document with duplicate ``(source_id, normalized quote)``
    items merged into the first occurrence (extra evidence_ids go to
    ``derived_from``) and duplicate ``evidence_id`` items dropped with the
    alias recorded in ``aliases``.  The input is never mutated.
``check_evidence(evidence_doc, sources_by_id, root, max_quote_chars=160)``
    Validate an evidence document against the source manifest and frozen
    excerpt files; returns a list of findings (``[]`` when valid).

Finding shape::

    {
      "code": str,
      "severity": "BLOCKER" | "MAJOR",
      "category": "evidence",
      "location": {"artifact": "evidence.json",
                   "anchor": "<evidence_id>" | "evidence_items"},
      "observation": str,
      "required_fix": str,
      "acceptance_check": str,
      "evidence_refs": [str, ...]
    }

Codes emitted by ``check_evidence``
-----------------------------------
Document level: ``EVIDENCE_DOC_INVALID``, ``EVIDENCE_ITEMS_INVALID``,
``EVIDENCE_ITEMS_EMPTY``, ``EVIDENCE_ITEM_INVALID``.
Item level: ``EVIDENCE_ID_INVALID``, ``EVIDENCE_ID_DUPLICATE``,
``SOURCE_ID_MISSING``, ``SOURCE_UNKNOWN``, ``MANIFEST_SOURCE_INVALID``,
``MANIFEST_SOURCE_INCOMPLETE``, ``ORIGIN_NOT_PUBLIC``, ``SOURCE_URL_INVALID``,
``SOURCE_URL_MISMATCH``, ``LOCATOR_MISSING``, ``QUOTE_MISSING``,
``QUOTE_TOO_LONG``, ``QUOTE_HASH_INVALID``, ``QUOTE_HASH_MISMATCH``,
``PUBLISHED_AT_INVALID``, ``PUBLISHED_AT_MISMATCH``, ``AVAILABLE_AT_INVALID``,
``AVAILABLE_AT_MISMATCH``, ``SOURCE_SHA256_MISSING``,
``SOURCE_SHA256_MISMATCH``, ``IS_ESTIMATE_INVALID``, ``DOC_TYPE_MISMATCH``,
``FISCAL_PERIOD_MISMATCH``, ``DERIVED_FROM_INVALID``, ``DUPLICATE_QUOTE``,
``EXCERPT_FILE_INVALID``, ``EXCERPT_FILE_MISSING``, ``EXCERPT_FILE_UNREADABLE``,
``EXCERPT_TAMPERED``, ``EXCERPT_DECODE_ERROR``, ``QUOTE_NOT_FOUND``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_SPACE_CHARS = (
    "\u00a0",  # NO-BREAK SPACE
    "\u1680",  # OGHAM SPACE MARK
    "\u2000",
    "\u2001",
    "\u2002",
    "\u2003",
    "\u2004",
    "\u2005",
    "\u2006",
    "\u2007",
    "\u2008",
    "\u2009",
    "\u200a",
    "\u202f",  # NARROW NO-BREAK SPACE
    "\u205f",  # MEDIUM MATHEMATICAL SPACE
    "\u3000",  # IDEOGRAPHIC SPACE
)

_WS_RE = re.compile(r"\s+")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EVIDENCE_ID_RE = re.compile(r"^EV-\d{6}$")

_MANIFEST_REQUIRED_FIELDS = (
    "source_url",
    "published_at",
    "available_at",
    "sha256",
    "size_bytes",
    "excerpt_file",
)

_EXCERPT_FIXES = {
    "EXCERPT_FILE_INVALID": (
        "Fix the manifest excerpt_file to a relative path that resolves inside the project root.",
        "excerpt_file resolves inside the project root and exists.",
    ),
    "EXCERPT_FILE_MISSING": (
        "Restore the registered frozen excerpt file from the manifest or remove the offending evidence item.",
        "excerpt_file exists under the project root and matches manifest sha256/size_bytes.",
    ),
    "EXCERPT_FILE_UNREADABLE": (
        "Ensure the registered frozen excerpt file is readable by the process.",
        "excerpt_file can be read and matches manifest sha256/size_bytes.",
    ),
    "EXCERPT_TAMPERED": (
        "Restore the frozen excerpt to the manifest-verified bytes; never verify quotes against a modified excerpt.",
        "Excerpt file size_bytes and sha256 equal the manifest values and the quote matches the frozen text.",
    ),
    "EXCERPT_DECODE_ERROR": (
        "Restore a valid UTF-8 frozen excerpt file matching the manifest sha256/size_bytes.",
        "excerpt_file decodes as UTF-8 and matches manifest sha256/size_bytes.",
    ),
    "MANIFEST_SOURCE_INCOMPLETE": (
        "Complete the manifest source entry (excerpt_file, sha256, size_bytes) before validating evidence.",
        "Manifest source entry has excerpt_file, sha256 and size_bytes.",
    ),
}


# ---------------------------------------------------------------------------
# Text / hash helpers
# ---------------------------------------------------------------------------


def normalize_text(text: str) -> str:
    """Return ``text`` with normalized spaces, line endings and whitespace runs."""

    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in _SPACE_CHARS:
        text = text.replace(ch, " ")
    return _WS_RE.sub(" ", text).strip()


def excerpt_search_text(raw_md: str) -> str:
    """Prepare frozen excerpt Markdown for normalized quote substring matching."""

    if not isinstance(raw_md, str):
        return ""
    text = raw_md.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in text.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith(">"):
            body = stripped[1:]
            if body.startswith(" "):
                body = body[1:]
            line = body
        lines.append(line)
    return normalize_text("\n".join(lines))


def quote_hash(quote: str) -> str:
    """Hash a quote after whitespace normalization: ``sha256:<hex>``."""

    normalized = normalize_text(quote)
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return str(value)


def evidence_set_hash(evidence_doc: dict) -> str:
    """Deterministic ``sha256:<hex>`` hash of an evidence set.

    The hashed payload is compact canonical JSON (``ensure_ascii=False``,
    ``sort_keys=True``, ``separators=(",", ":")``) of the sorted list of
    ``{"evidence_id", "source_id", "quote_hash"}`` objects.  When an item has
    no non-empty ``quote_hash`` string, ``quote_hash(quote)`` is used if a
    quote is present, otherwise ``""``.  Malformed documents degrade to an
    empty list instead of raising.
    """

    raw_items: Any = []
    if isinstance(evidence_doc, dict):
        raw_items = evidence_doc.get("evidence_items", [])
    if not isinstance(raw_items, list):
        raw_items = []

    normalized: list[dict[str, str]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        qh = item.get("quote_hash")
        if not isinstance(qh, str) or not qh.strip():
            quote = item.get("quote")
            if isinstance(quote, str) and normalize_text(quote):
                qh = quote_hash(quote)
            else:
                qh = ""
        normalized.append(
            {
                "evidence_id": _as_text(item.get("evidence_id")),
                "source_id": _as_text(item.get("source_id")),
                "quote_hash": qh,
            }
        )

    normalized.sort(key=lambda row: (row["evidence_id"], row["source_id"], row["quote_hash"]))
    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Dedupe
# ---------------------------------------------------------------------------


def _add_unique_list_field(target: dict, field: str, value: Any) -> None:
    current = target.get(field)
    if not isinstance(current, list):
        current = []
    if value not in current:
        current.append(value)
    target[field] = current


def dedupe_evidence(evidence_doc: dict) -> dict:
    """Return a new evidence document with duplicates merged (no mutation).

    * Duplicate ``(source_id, normalize_text(quote))`` items are folded into
      the first occurrence; each later item's evidence_id is recorded in the
      first item's ``derived_from`` list (and its own ``derived_from`` /
      ``aliases`` entries are carried over).
    * Duplicate ``evidence_id`` items are dropped, keeping the first item;
      the repeated id is recorded in the kept item's ``aliases`` list.
    * Order of first occurrences is preserved; non-dict items are kept as-is.
    """

    if not isinstance(evidence_doc, dict):
        return {"evidence_items": []}

    try:
        doc = copy.deepcopy(evidence_doc)
    except Exception:
        doc = {k: v for k, v in evidence_doc.items()}
        raw_items = evidence_doc.get("evidence_items")
        if isinstance(raw_items, list):
            copied: list[Any] = []
            for entry in raw_items:
                try:
                    copied.append(copy.deepcopy(entry))
                except Exception:
                    copied.append(dict(entry) if isinstance(entry, dict) else entry)
            doc["evidence_items"] = copied
    if not isinstance(doc, dict):
        return {"evidence_items": []}

    items = doc.get("evidence_items")
    if not isinstance(items, list):
        doc["evidence_items"] = []
        return doc

    out_items: list[Any] = []
    owner_by_quote: dict[tuple[str, str], dict] = {}
    owner_by_id: dict[str, dict] = {}

    for item in items:
        if not isinstance(item, dict):
            out_items.append(item)
            continue

        eid_raw = item.get("evidence_id")
        eid = eid_raw if isinstance(eid_raw, str) else ""
        sid = item.get("source_id")
        sid_text = sid if isinstance(sid, str) else ""
        quote = item.get("quote")
        nq = normalize_text(quote) if isinstance(quote, str) else ""

        # 1) Duplicate evidence_id: keep first, record alias, drop the repeat.
        if eid and eid in owner_by_id:
            owner = owner_by_id[eid]
            _add_unique_list_field(owner, "aliases", eid)
            for extra_key in ("derived_from", "aliases"):
                extra = item.get(extra_key)
                if isinstance(extra, list):
                    for value in extra:
                        _add_unique_list_field(owner, extra_key, value)
            continue

        # 2) Duplicate (source_id, normalized quote): merge into first item.
        key = (sid_text, nq)
        if nq and key in owner_by_quote:
            first = owner_by_quote[key]
            first_eid = first.get("evidence_id")
            if eid and eid != first_eid:
                _add_unique_list_field(first, "derived_from", eid)
                owner_by_id[eid] = first
            for extra_key in ("derived_from", "aliases"):
                extra = item.get(extra_key)
                if isinstance(extra, list):
                    for value in extra:
                        _add_unique_list_field(first, extra_key, value)
            continue

        # 3) First occurrence: keep the full item.
        out_items.append(item)
        if eid:
            owner_by_id[eid] = item
        if nq:
            owner_by_quote[key] = item

    doc["evidence_items"] = out_items
    return doc


# ---------------------------------------------------------------------------
# check_evidence (G-EVD-01)
# ---------------------------------------------------------------------------


def _make_finding(
    *,
    code: str,
    severity: str,
    anchor: Any,
    observation: str,
    required_fix: str,
    acceptance_check: str,
    evidence_refs: list[str] | None = None,
    artifact: str = "evidence.json",
    category: str = "evidence",
) -> dict:
    if not isinstance(anchor, str) or not anchor.strip():
        anchor = "evidence_items"
    return {
        "code": code,
        "severity": severity,
        "category": category,
        "location": {"artifact": artifact, "anchor": anchor.strip()},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": acceptance_check,
        "evidence_refs": list(evidence_refs) if evidence_refs else [],
    }


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_http_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text or any(ch.isspace() for ch in text):
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _locator_ok(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (dict, list)):
        return len(value) > 0
    return False


def _short(text: str, limit: int = 60) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _resolve_excerpt_path(root: Any, rel: str) -> tuple[Path | None, str]:
    try:
        root_path = Path(root)
        rel_path = Path(rel)
    except (TypeError, ValueError):
        return None, f"excerpt_file {rel!r} could not be resolved against the project root"
    if rel_path.is_absolute():
        return None, f"excerpt_file {rel!r} must be a path relative to the project root"
    try:
        root_resolved = root_path.resolve()
        candidate = (root_path / rel_path).resolve()
    except (OSError, RuntimeError, ValueError):
        return None, f"excerpt_file {rel!r} could not be resolved"
    try:
        inside = candidate.is_relative_to(root_resolved)
    except (OSError, ValueError):
        inside = False
    if not inside:
        return None, f"excerpt_file {rel!r} resolves outside the project root"
    return candidate, ""


def _load_excerpt_status(root: Any, src: dict, sid: str) -> dict:
    """Verify a frozen excerpt file against its manifest entry and load it."""

    rel = src.get("excerpt_file")
    expected_sha_raw = src.get("sha256")
    expected_size = src.get("size_bytes")

    if not _non_empty_str(rel):
        return {
            "ok": False,
            "code": "MANIFEST_SOURCE_INCOMPLETE",
            "message": f"manifest entry for source {sid} has no excerpt_file path",
        }
    if not _non_empty_str(expected_sha_raw):
        return {
            "ok": False,
            "code": "MANIFEST_SOURCE_INCOMPLETE",
            "message": f"manifest entry for source {sid} has no sha256",
        }
    if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size < 0:
        return {
            "ok": False,
            "code": "MANIFEST_SOURCE_INCOMPLETE",
            "message": f"manifest entry for source {sid} has no valid integer size_bytes",
        }

    rel_text = rel.strip()
    candidate, err = _resolve_excerpt_path(root, rel_text)
    if candidate is None:
        return {"ok": False, "code": "EXCERPT_FILE_INVALID", "message": err}

    try:
        if not candidate.is_file():
            return {
                "ok": False,
                "code": "EXCERPT_FILE_MISSING",
                "message": f"frozen excerpt_file {rel_text!r} for source {sid} does not exist under the project root",
            }
    except OSError:
        return {
            "ok": False,
            "code": "EXCERPT_FILE_INVALID",
            "message": f"frozen excerpt_file {rel_text!r} for source {sid} could not be checked",
        }

    try:
        raw_bytes = candidate.read_bytes()
    except OSError as exc:
        return {
            "ok": False,
            "code": "EXCERPT_FILE_UNREADABLE",
            "message": f"frozen excerpt_file {rel_text!r} for source {sid} could not be read ({type(exc).__name__})",
        }

    expected_sha = expected_sha_raw.strip().lower()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    actual_size = len(raw_bytes)
    if actual_size != expected_size or actual_sha != expected_sha:
        details: list[str] = []
        if actual_size != expected_size:
            details.append(f"size_bytes actual {actual_size} != manifest {expected_size}")
        if actual_sha != expected_sha:
            details.append(f"sha256 actual {actual_sha} != manifest {expected_sha}")
        return {
            "ok": False,
            "code": "EXCERPT_TAMPERED",
            "message": f"frozen excerpt_file {rel_text!r} for source {sid} failed integrity check ({'; '.join(details)})",
        }

    try:
        raw_md = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {
            "ok": False,
            "code": "EXCERPT_DECODE_ERROR",
            "message": f"frozen excerpt_file {rel_text!r} for source {sid} is not valid UTF-8",
        }

    return {"ok": True, "search_text": excerpt_search_text(raw_md)}


def check_evidence(
    evidence_doc: dict,
    sources_by_id: dict,
    root: Path,
    max_quote_chars: int = 160,
) -> list[dict]:
    """Validate an evidence document (G-EVD-01) and return findings.

    Returns ``[]`` when the document is valid.  Never raises for malformed
    input: structural problems and invalid field values become findings.
    """

    findings: list[dict] = []

    if isinstance(max_quote_chars, bool) or not isinstance(max_quote_chars, int) or max_quote_chars <= 0:
        max_quote_chars = 160
    lookup: dict = sources_by_id if isinstance(sources_by_id, dict) else {}

    if not isinstance(evidence_doc, dict):
        findings.append(
            _make_finding(
                code="EVIDENCE_DOC_INVALID",
                severity="BLOCKER",
                anchor="evidence_items",
                observation=(
                    "evidence.json must be a JSON object containing an evidence_items list; "
                    f"got {type(evidence_doc).__name__}."
                ),
                required_fix="Provide evidence.json as an object with a non-empty evidence_items list.",
                acceptance_check="evidence.json is an object with a non-empty evidence_items list.",
            )
        )
        return findings

    items = evidence_doc.get("evidence_items")
    if not isinstance(items, list):
        findings.append(
            _make_finding(
                code="EVIDENCE_ITEMS_INVALID",
                severity="BLOCKER",
                anchor="evidence_items",
                observation=f"evidence_items must be a list; got {type(items).__name__}.",
                required_fix="Set evidence_items to a non-empty list of evidence item objects.",
                acceptance_check="evidence_items is a non-empty list.",
            )
        )
        return findings
    if not items:
        findings.append(
            _make_finding(
                code="EVIDENCE_ITEMS_EMPTY",
                severity="BLOCKER",
                anchor="evidence_items",
                observation="evidence_items is empty; at least one registered evidence item is required.",
                required_fix="Add at least one evidence item extracted from the frozen public excerpts.",
                acceptance_check="evidence_items contains at least one valid evidence item.",
            )
        )
        return findings

    seen_ids: set[str] = set()
    quote_owners: dict[tuple[str, str], str | None] = {}
    excerpt_cache: dict[str, dict] = {}

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            findings.append(
                _make_finding(
                    code="EVIDENCE_ITEM_INVALID",
                    severity="BLOCKER",
                    anchor="evidence_items",
                    observation=f"evidence_items[{idx}] must be an object; got {type(item).__name__}.",
                    required_fix="Represent every evidence item as a JSON object.",
                    acceptance_check="Every element of evidence_items is a JSON object.",
                )
            )
            continue

        eid_raw = item.get("evidence_id")
        eid_text = eid_raw.strip() if isinstance(eid_raw, str) else ""
        eid_valid = isinstance(eid_raw, str) and bool(_EVIDENCE_ID_RE.match(eid_raw))
        anchor = eid_text or "evidence_items"
        refs = [eid_text] if eid_valid else []
        prefix = f"evidence_items[{idx}]" + (f" ({eid_text})" if eid_text else "")

        def add(code: str, severity: str, observation: str, required_fix: str, acceptance_check: str) -> None:
            findings.append(
                _make_finding(
                    code=code,
                    severity=severity,
                    anchor=anchor,
                    observation=observation,
                    required_fix=required_fix,
                    acceptance_check=acceptance_check,
                    evidence_refs=refs,
                )
            )

        # --- evidence_id ---------------------------------------------------
        if not eid_valid:
            add(
                "EVIDENCE_ID_INVALID",
                "BLOCKER",
                f"{prefix} evidence_id {eid_raw!r} is missing or does not match ^EV-\\d{{6}}$.",
                "Assign an evidence_id of the form EV-000001 (EV- plus exactly 6 digits).",
                "Every evidence item has an evidence_id matching ^EV-\\d{6}$.",
            )
        elif eid_text in seen_ids:
            add(
                "EVIDENCE_ID_DUPLICATE",
                "BLOCKER",
                f"{prefix} duplicates evidence_id {eid_text}; evidence_id values must be unique.",
                f"Give the item at evidence_items[{idx}] a new unique evidence_id or remove the duplicate.",
                "No evidence_id occurs more than once in evidence_items.",
            )
        else:
            seen_ids.add(eid_text)

        # --- source_id / manifest lookup -----------------------------------
        sid_raw = item.get("source_id")
        sid = sid_raw if isinstance(sid_raw, str) and sid_raw.strip() else ""
        src: dict | None = None
        if not sid:
            add(
                "SOURCE_ID_MISSING",
                "BLOCKER",
                f"{prefix} is missing a non-empty source_id.",
                "Set source_id to a source registered in the manifest source whitelist.",
                "Every evidence item has a source_id present in the registered source whitelist.",
            )
        elif sid not in lookup:
            add(
                "SOURCE_UNKNOWN",
                "BLOCKER",
                f"{prefix} source_id {sid!r} is not in the registered source whitelist.",
                "Replace source_id with a registered manifest source or remove the evidence item.",
                f"source_id {sid!r} exists in the registered sources_by_id mapping.",
            )
        elif not isinstance(lookup.get(sid), dict):
            add(
                "MANIFEST_SOURCE_INVALID",
                "BLOCKER",
                f"{prefix} manifest entry for source {sid!r} is not an object.",
                f"Repair the manifest entry for {sid!r} so it is a source metadata object.",
                f"Manifest entry for {sid!r} is an object with source metadata.",
            )
        else:
            src = lookup[sid]

        if src is not None:
            missing_fields: list[str] = []
            for field in _MANIFEST_REQUIRED_FIELDS:
                value = src.get(field)
                if field == "size_bytes":
                    if isinstance(value, bool) or not isinstance(value, int):
                        missing_fields.append(field)
                elif not _non_empty_str(value):
                    missing_fields.append(field)
            if missing_fields:
                add(
                    "MANIFEST_SOURCE_INCOMPLETE",
                    "BLOCKER",
                    f"{prefix} manifest entry for source {sid!r} is missing/invalid fields: {', '.join(missing_fields)}.",
                    f"Complete the manifest entry for {sid!r} (source_url, published_at, available_at, sha256, size_bytes, excerpt_file).",
                    f"Manifest entry for {sid!r} contains all required source metadata.",
                )

        # --- origin --------------------------------------------------------
        if item.get("origin") != "public":
            add(
                "ORIGIN_NOT_PUBLIC",
                "BLOCKER",
                f"{prefix} origin {item.get('origin')!r} must be 'public'.",
                "Set origin to \"public\" and cite only registered public sources.",
                "Every evidence item has origin == \"public\".",
            )

        # --- source_url ----------------------------------------------------
        url = item.get("source_url")
        if not _is_http_url(url):
            add(
                "SOURCE_URL_INVALID",
                "BLOCKER",
                f"{prefix} source_url {url!r} must be a non-empty http(s) URL.",
                "Set source_url to the registered public http(s) URL from the manifest.",
                "Every evidence item has a non-empty http(s) source_url.",
            )
        elif src is not None:
            expected_url = src.get("source_url")
            if _non_empty_str(expected_url) and url.strip() != expected_url.strip():
                add(
                    "SOURCE_URL_MISMATCH",
                    "BLOCKER",
                    f"{prefix} source_url {url!r} does not match the registered source_url for {sid!r}.",
                    f"Copy source_url from the manifest entry for {sid!r}.",
                    f"source_url equals the registered manifest source_url for {sid!r}.",
                )

        # --- locator -------------------------------------------------------
        if not _locator_ok(item.get("locator")):
            add(
                "LOCATOR_MISSING",
                "BLOCKER",
                f"{prefix} locator is missing or empty (need a non-empty string, object or array).",
                "Add a precise locator (page/section/table row or paragraph) for the quote.",
                "Every evidence item carries a non-empty locator.",
            )

        # --- quote ---------------------------------------------------------
        quote_raw = item.get("quote")
        nq = normalize_text(quote_raw) if isinstance(quote_raw, str) else ""
        if not nq:
            add(
                "QUOTE_MISSING",
                "BLOCKER",
                f"{prefix} quote must be a non-empty string.",
                "Provide a short verbatim quote copied from the frozen excerpt.",
                "Every evidence item has a non-empty quote.",
            )
        elif len(quote_raw) > max_quote_chars or len(nq) > max_quote_chars:
            add(
                "QUOTE_TOO_LONG",
                "BLOCKER",
                (
                    f"{prefix} quote length ({len(nq)} normalized / {len(quote_raw)} raw chars) "
                    f"exceeds max_quote_chars={max_quote_chars}."
                ),
                f"Shorten the quote to at most {max_quote_chars} characters taken verbatim from the frozen excerpt.",
                f"Every evidence item quote has at most {max_quote_chars} characters.",
            )

        # --- quote_hash ----------------------------------------------------
        qh = item.get("quote_hash")
        if qh is not None:
            if not isinstance(qh, str):
                add(
                    "QUOTE_HASH_INVALID",
                    "BLOCKER",
                    f"{prefix} quote_hash must be a string when present; got {type(qh).__name__}.",
                    "Set quote_hash to quote_hash(quote) or leave it empty for runtime fill.",
                    "quote_hash is either absent/empty or equals quote_hash(quote).",
                )
            elif qh.strip() and qh.strip() != quote_hash(quote_raw if isinstance(quote_raw, str) else ""):
                add(
                    "QUOTE_HASH_MISMATCH",
                    "BLOCKER",
                    f"{prefix} quote_hash {qh!r} does not equal sha256 of the normalized quote.",
                    "Set quote_hash to quote_hash(quote) or leave it empty for runtime fill.",
                    "When present and non-empty, quote_hash equals quote_hash(quote).",
                )

        # --- dates ---------------------------------------------------------
        for field in ("published_at", "available_at"):
            value = item.get(field)
            if not _valid_iso_date(value):
                add(
                    f"{field.upper()}_INVALID",
                    "BLOCKER",
                    f"{prefix} {field} {value!r} is not a valid YYYY-MM-DD ISO date.",
                    f"Set {field} to the valid YYYY-MM-DD date registered in the manifest.",
                    f"Every evidence item has a valid YYYY-MM-DD ISO date in {field}.",
                )
            elif src is not None:
                expected = src.get(field)
                if _non_empty_str(expected) and value != expected.strip():
                    add(
                        f"{field.upper()}_MISMATCH",
                        "BLOCKER",
                        f"{prefix} {field} {value} does not match manifest {field} {expected.strip()} for {sid!r}.",
                        f"Copy {field} from the manifest entry for {sid!r}.",
                        f"{field} equals the registered manifest value for {sid!r}.",
                    )

        # --- source_sha256 -------------------------------------------------
        sha_raw = item.get("source_sha256")
        if not _non_empty_str(sha_raw):
            add(
                "SOURCE_SHA256_MISSING",
                "BLOCKER",
                f"{prefix} is missing source_sha256.",
                "Set source_sha256 to the sha256 of the frozen excerpt registered in the manifest.",
                "Every evidence item has a non-empty source_sha256.",
            )
        elif src is not None:
            expected_sha = src.get("sha256")
            if _non_empty_str(expected_sha) and sha_raw.strip().lower() != expected_sha.strip().lower():
                add(
                    "SOURCE_SHA256_MISMATCH",
                    "BLOCKER",
                    f"{prefix} source_sha256 {sha_raw.strip()} does not match manifest sha256 for {sid!r}.",
                    f"Copy sha256 from the manifest entry for {sid!r} into source_sha256.",
                    f"source_sha256 equals the registered manifest sha256 for {sid!r}.",
                )

        # --- is_estimate ---------------------------------------------------
        is_est = item.get("is_estimate")
        if not isinstance(is_est, bool):
            add(
                "IS_ESTIMATE_INVALID",
                "MAJOR",
                f"{prefix} is_estimate must be a boolean; got {is_est!r}.",
                "Set is_estimate to true for estimates/assumptions or false for factual evidence.",
                "Every evidence item has a boolean is_estimate field.",
            )

        # --- optional doc_type / fiscal_period -----------------------------
        if src is not None:
            for field, code in (("doc_type", "DOC_TYPE_MISMATCH"), ("fiscal_period", "FISCAL_PERIOD_MISMATCH")):
                if field not in item:
                    continue
                expected = src.get(field)
                if _non_empty_str(expected) and item.get(field) != expected:
                    add(
                        code,
                        "MAJOR",
                        f"{prefix} {field} {item.get(field)!r} does not match manifest {field} {expected!r} for {sid!r}.",
                        f"Copy {field} from the manifest entry for {sid!r} or remove the optional field.",
                        f"{field} equals the registered manifest value for {sid!r} when provided.",
                    )

        # --- derived_from --------------------------------------------------
        if "derived_from" in item and not isinstance(item.get("derived_from"), list):
            add(
                "DERIVED_FROM_INVALID",
                "BLOCKER",
                f"{prefix} derived_from must be a list when present; got {type(item.get('derived_from')).__name__}.",
                "Set derived_from to a list of evidence_ids (or remove the field).",
                "derived_from is a list whenever present.",
            )

        # --- duplicate (source_id, normalized quote) -----------------------
        if nq and sid:
            key = (sid, nq)
            cur_owner = eid_text if eid_valid else None
            if key in quote_owners:
                first_owner = quote_owners[key]
                if first_owner != cur_owner:
                    owner_desc = first_owner or "an earlier evidence item"
                    add(
                        "DUPLICATE_QUOTE",
                        "BLOCKER",
                        (
                            f"{prefix} repeats the same (source_id, normalized quote) as {owner_desc} "
                            f"for source {sid!r}; duplicate quote; merge into the first occurrence."
                        ),
                        "Merge duplicate-quote items into the first occurrence (keep one item and list other evidence_ids in derived_from).",
                        "No two evidence items share the same (source_id, normalized quote).",
                    )
            else:
                quote_owners[key] = cur_owner

        # --- excerpt integrity + quote match -------------------------------
        excerpt_ready = (
            src is not None
            and _non_empty_str(src.get("excerpt_file"))
            and _non_empty_str(src.get("sha256"))
            and isinstance(src.get("size_bytes"), int)
            and not isinstance(src.get("size_bytes"), bool)
        )
        if excerpt_ready:
            res = excerpt_cache.get(sid)
            if res is None:
                res = _load_excerpt_status(root, src, sid)
                excerpt_cache[sid] = res
            if not res.get("ok"):
                code = res.get("code", "EXCERPT_FILE_INVALID")
                fix, accept = _EXCERPT_FIXES.get(code, _EXCERPT_FIXES["EXCERPT_FILE_INVALID"])
                add(
                    code,
                    "BLOCKER",
                    f"{prefix} quote verification failed: {res.get('message', 'frozen excerpt could not be verified')}.",
                    fix,
                    accept,
                )
            elif nq and nq not in res.get("search_text", ""):
                add(
                    "QUOTE_NOT_FOUND",
                    "BLOCKER",
                    f"{prefix} quote not found in the frozen excerpt for source {sid!r}: {_short(nq)!r}.",
                    (
                        f"Replace quote with an exact short substring (<= {max_quote_chars} chars) of the "
                        f"normalized frozen excerpt for {sid!r}, or remove the evidence item."
                    ),
                    f"normalize_text(quote) is a substring of excerpt_search_text(excerpt_file) for {sid!r}.",
                )

    return findings
