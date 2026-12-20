"""Deterministic point-in-time and assumption-labeling checks (G-PIT-01, stdlib only).

``check_pit`` validates two things for a run:

1. Every cited evidence item is time-consistent with the run:
   * ``available_at`` is present, a valid ``YYYY-MM-DD`` date, and ``<= as_of``
     (``PIT_AFTER_ASOF`` otherwise);
   * its ``source_id`` is in the run's allowed source whitelist
     (``PIT_SOURCE_NOT_ALLOWED`` otherwise);
   * in an initial run (``is_update_run=False``) ``available_at`` must not be
     after ``initial_cutoff`` (2026-09-30 by default) — later information such
     as the 2026Q3 report belongs only to a linked update run
     (``PIT_INITIAL_POST_CUTOFF``).
   When an item omits/invalidates ``available_at`` a finding is still emitted,
   and the manifest source's ``available_at`` is used as a fallback so any
   as_of / cutoff violation is reported as well.

2. ``assumptions_doc`` contains a non-empty ``assumptions`` list and every
   assumption has a unique ``assumption_id`` matching ``^ASM-\\d{2}$``,
   non-empty ``text`` and ``basis``, and ``is_estimate is True`` (estimates and
   assumptions may never be presented as facts).

Findings are dicts with keys ``code, severity, category ("pit"),
location {"artifact": "evidence.json" | "assumptions.json", "anchor": ...},
observation, required_fix, acceptance_check, evidence_refs``.  The function
never raises for malformed input; structural problems become findings.

Codes emitted: ``PIT_BAD_AS_OF``, ``PIT_EVIDENCE_DOC_INVALID``,
``PIT_EVIDENCE_ITEMS_INVALID``, ``PIT_EVIDENCE_ITEM_INVALID``,
``PIT_SOURCE_ID_MISSING``, ``PIT_SOURCE_NOT_ALLOWED``,
``PIT_AVAILABLE_AT_MISSING``, ``PIT_AVAILABLE_AT_INVALID``,
``PIT_AFTER_ASOF``, ``PIT_INITIAL_POST_CUTOFF``, ``PIT_NO_ASSUMPTIONS``,
``PIT_ASSUMPTION_INVALID``, ``PIT_ASSUMPTION_ID_INVALID``,
``PIT_ASSUMPTION_ID_DUPLICATE``, ``PIT_ASSUMPTION_TEXT_MISSING``,
``PIT_ASSUMPTION_BASIS_MISSING``, ``PIT_ASSUMPTION_NOT_ESTIMATE``.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ASSUMPTION_ID_RE = re.compile(r"^ASM-\d{2}$")
_DEFAULT_INITIAL_CUTOFF = "2026-09-30"


def _parse_iso_date(value: Any) -> date | None:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _make_finding(
    *,
    code: str,
    severity: str,
    artifact: str,
    anchor: Any,
    observation: str,
    required_fix: str,
    acceptance_check: str,
    evidence_refs: list[str] | None = None,
) -> dict:
    if not isinstance(anchor, str) or not anchor.strip():
        anchor = "evidence_items" if artifact == "evidence.json" else "assumptions"
    return {
        "code": code,
        "severity": severity,
        "category": "pit",
        "location": {"artifact": artifact, "anchor": anchor.strip()},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": acceptance_check,
        "evidence_refs": list(evidence_refs) if evidence_refs else [],
    }


def _normalize_allowed(allowed_source_ids: Any) -> set[str]:
    if isinstance(allowed_source_ids, (set, frozenset, list, tuple)):
        return {item for item in allowed_source_ids if isinstance(item, str)}
    return set()


def _check_evidence_pit(
    evidence_doc: Any,
    as_of_date: date | None,
    as_of_str: str,
    allowed: set[str],
    lookup: dict,
    is_update: bool,
    cutoff_date: date | None,
) -> list[dict]:
    findings: list[dict] = []

    if not isinstance(evidence_doc, dict):
        findings.append(
            _make_finding(
                code="PIT_EVIDENCE_DOC_INVALID",
                severity="BLOCKER",
                artifact="evidence.json",
                anchor="evidence_items",
                observation=(
                    "evidence_doc must be a JSON object containing an evidence_items list; "
                    f"got {type(evidence_doc).__name__}."
                ),
                required_fix="Provide evidence.json as an object with an evidence_items list before the point-in-time check.",
                acceptance_check="evidence_doc is a JSON object with an evidence_items list.",
            )
        )
        return findings

    items = evidence_doc.get("evidence_items")
    if not isinstance(items, list):
        findings.append(
            _make_finding(
                code="PIT_EVIDENCE_ITEMS_INVALID",
                severity="BLOCKER",
                artifact="evidence.json",
                anchor="evidence_items",
                observation=f"evidence_items must be a list; got {type(items).__name__}.",
                required_fix="Set evidence_items to a list of cited evidence item objects.",
                acceptance_check="evidence_doc.evidence_items is a list.",
            )
        )
        return findings

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            findings.append(
                _make_finding(
                    code="PIT_EVIDENCE_ITEM_INVALID",
                    severity="BLOCKER",
                    artifact="evidence.json",
                    anchor="evidence_items",
                    observation=f"evidence_items[{idx}] must be an object; got {type(item).__name__}.",
                    required_fix="Represent every cited evidence item as a JSON object with evidence_id, source_id and available_at.",
                    acceptance_check="Every element of evidence_items is a JSON object.",
                )
            )
            continue

        eid_raw = item.get("evidence_id")
        eid = eid_raw.strip() if isinstance(eid_raw, str) else ""
        anchor = eid or "evidence_items"
        refs = [eid] if eid else []
        prefix = f"evidence_items[{idx}]" + (f" ({eid})" if eid else "")

        def add(code: str, severity: str, observation: str, required_fix: str, acceptance_check: str) -> None:
            findings.append(
                _make_finding(
                    code=code,
                    severity=severity,
                    artifact="evidence.json",
                    anchor=anchor,
                    observation=observation,
                    required_fix=required_fix,
                    acceptance_check=acceptance_check,
                    evidence_refs=refs,
                )
            )

        # --- source whitelist ---------------------------------------------
        sid_raw = item.get("source_id")
        sid = sid_raw if isinstance(sid_raw, str) and sid_raw.strip() else ""
        if not sid:
            add(
                "PIT_SOURCE_ID_MISSING",
                "BLOCKER",
                f"{prefix} is missing a non-empty source_id.",
                "Set source_id to a source that is allowed for this run.",
                "Every cited evidence item has a non-empty source_id in allowed_source_ids.",
            )
        elif sid not in allowed:
            add(
                "PIT_SOURCE_NOT_ALLOWED",
                "BLOCKER",
                f"{prefix} uses source_id {sid!r}, which is not in the allowed source whitelist for this run.",
                f"Remove or replace the evidence item so its source_id is one of the allowed sources (not {sid!r}).",
                "Every cited evidence item uses a source_id contained in allowed_source_ids.",
            )

        # --- available_at (item, with manifest fallback for evaluation) ---
        avail_raw = item.get("available_at")
        avail_date = _parse_iso_date(avail_raw)
        avail_str = avail_raw if isinstance(avail_raw, str) else ""
        date_source = "evidence item"
        if avail_date is None:
            if avail_raw is None or (isinstance(avail_raw, str) and not avail_raw.strip()):
                add(
                    "PIT_AVAILABLE_AT_MISSING",
                    "BLOCKER",
                    f"{prefix} is missing available_at; every cited evidence item must state its availability date.",
                    "Set available_at to the source's registered availability date (YYYY-MM-DD).",
                    "Every cited evidence item has a non-empty ISO available_at date.",
                )
            else:
                add(
                    "PIT_AVAILABLE_AT_INVALID",
                    "BLOCKER",
                    f"{prefix} available_at {avail_raw!r} is not a valid YYYY-MM-DD ISO date.",
                    "Set available_at to the source's registered availability date (YYYY-MM-DD).",
                    "Every cited evidence item has a valid YYYY-MM-DD available_at date.",
                )
            src = lookup.get(sid) if sid else None
            if isinstance(src, dict):
                fallback = src.get("available_at")
                fallback_date = _parse_iso_date(fallback)
                if fallback_date is not None:
                    avail_date = fallback_date
                    avail_str = fallback
                    date_source = "manifest source fallback"

        if avail_date is None:
            continue

        if as_of_date is not None and avail_date > as_of_date:
            add(
                "PIT_AFTER_ASOF",
                "BLOCKER",
                (
                    f"{prefix} has available_at {avail_str} ({date_source}) after as_of {as_of_str}; "
                    "evidence must be available on or before as_of."
                ),
                f"Remove or replace the evidence item with evidence whose available_at <= as_of ({as_of_str}).",
                f"Every cited evidence item has available_at <= as_of ({as_of_str}).",
            )

        if not is_update and cutoff_date is not None and avail_date > cutoff_date:
            cutoff_str = cutoff_date.isoformat()
            add(
                "PIT_INITIAL_POST_CUTOFF",
                "BLOCKER",
                (
                    f"{prefix} has available_at {avail_str} ({date_source}) after the initial cutoff {cutoff_str}; "
                    "post-cutoff information may only be used in a linked update run."
                ),
                f"Initial runs may only cite evidence with available_at <= {cutoff_str}; move this evidence to a linked update run.",
                f"Initial-run evidence all have available_at <= {cutoff_str}.",
            )

    return findings


def _check_assumptions_pit(assumptions_doc: Any) -> list[dict]:
    findings: list[dict] = []

    def add(
        code: str,
        anchor: Any,
        observation: str,
        required_fix: str,
        acceptance_check: str,
        refs: list[str] | None = None,
        severity: str = "MAJOR",
    ) -> None:
        findings.append(
            _make_finding(
                code=code,
                severity=severity,
                artifact="assumptions.json",
                anchor=anchor,
                observation=observation,
                required_fix=required_fix,
                acceptance_check=acceptance_check,
                evidence_refs=refs,
            )
        )

    if not isinstance(assumptions_doc, dict):
        add(
            "PIT_NO_ASSUMPTIONS",
            "assumptions",
            (
                "assumptions.json must be an object containing a non-empty assumptions list; "
                f"got {type(assumptions_doc).__name__}."
            ),
            "Provide assumptions.json with explicit assumptions (assumption_id, text, basis, is_estimate=true) or document data gaps.",
            "assumptions.json is an object containing at least one fully labeled assumption.",
        )
        return findings

    assumptions = assumptions_doc.get("assumptions")
    if not isinstance(assumptions, list) or not assumptions:
        if "assumptions" not in assumptions_doc:
            detail = "assumptions key is missing"
        elif isinstance(assumptions, list):
            detail = "assumptions list is empty"
        else:
            detail = f"assumptions must be a list, got {type(assumptions).__name__}"
        add(
            "PIT_NO_ASSUMPTIONS",
            "assumptions",
            f"assumptions.json must contain a non-empty assumptions list; {detail}.",
            "Add explicit assumptions (assumption_id, text, basis, is_estimate=true) or document data gaps.",
            "assumptions.json contains a non-empty assumptions list with all required fields.",
        )
        if not isinstance(assumptions, list):
            return findings

    seen_ids: set[str] = set()
    for idx, asm in enumerate(assumptions):
        if not isinstance(asm, dict):
            add(
                "PIT_ASSUMPTION_INVALID",
                "assumptions",
                f"assumptions[{idx}] must be an object; got {type(asm).__name__}.",
                "Represent every assumption as an object with assumption_id, text, basis and is_estimate=true.",
                "Every assumptions[] entry is an object with the required fields.",
            )
            continue

        aid_raw = asm.get("assumption_id")
        aid = aid_raw.strip() if isinstance(aid_raw, str) else ""
        aid_valid = isinstance(aid_raw, str) and bool(_ASSUMPTION_ID_RE.match(aid_raw))
        anchor = aid or "assumptions"
        refs = [aid] if aid else []
        prefix = f"assumptions[{idx}]" + (f" ({aid})" if aid else "")

        if not aid_valid:
            add(
                "PIT_ASSUMPTION_ID_INVALID",
                anchor,
                f"{prefix} assumption_id {aid_raw!r} is missing or does not match ^ASM-\\d{{2}}$ (e.g. ASM-01).",
                "Assign assumption_id in the form ASM-01 (ASM- plus exactly 2 digits).",
                "Every assumption has an assumption_id matching ^ASM-\\d{2}$.",
                refs,
            )
        elif aid in seen_ids:
            add(
                "PIT_ASSUMPTION_ID_DUPLICATE",
                anchor,
                f"{prefix} duplicates assumption_id {aid}; assumption_id values must be unique.",
                f"Give the assumption at assumptions[{idx}] a new unique assumption_id.",
                "No assumption_id occurs more than once in assumptions.",
                refs,
            )
        else:
            seen_ids.add(aid)

        text = asm.get("text")
        if not isinstance(text, str) or not text.strip():
            add(
                "PIT_ASSUMPTION_TEXT_MISSING",
                anchor,
                f"{prefix} is missing a non-empty text.",
                "Describe the assumption in a non-empty text field.",
                "Every assumption has a non-empty text string.",
                refs,
            )

        basis = asm.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            add(
                "PIT_ASSUMPTION_BASIS_MISSING",
                anchor,
                f"{prefix} is missing a non-empty basis.",
                "State the basis for the assumption (evidence_id or public-excerpt reference) in a non-empty basis field.",
                "Every assumption has a non-empty basis string.",
                refs,
            )

        if asm.get("is_estimate") is not True:
            add(
                "PIT_ASSUMPTION_NOT_ESTIMATE",
                anchor,
                (
                    f"{prefix} has is_estimate={asm.get('is_estimate')!r}; every assumption must be explicitly "
                    "labeled is_estimate=true (estimates/assumptions may not be presented as facts)."
                ),
                "Set is_estimate to true and state the basis; do not present estimates or assumptions as factual evidence.",
                "Every assumption item has is_estimate === true.",
                refs,
            )

    return findings


def check_pit(
    evidence_doc: dict,
    assumptions_doc: dict,
    as_of: str,
    allowed_source_ids: set[str] | list[str],
    sources_by_id: dict,
    *,
    is_update_run: bool = False,
    initial_cutoff: str = "2026-09-30",
) -> list[dict]:
    """Validate point-in-time rules and assumption labeling (G-PIT-01).

    Returns a list of findings (``[]`` when valid).  Malformed input produces
    findings instead of exceptions.
    """

    findings: list[dict] = []

    as_of_str = as_of if isinstance(as_of, str) else ""
    as_of_date = _parse_iso_date(as_of)
    if as_of_date is None:
        findings.append(
            _make_finding(
                code="PIT_BAD_AS_OF",
                severity="BLOCKER",
                artifact="evidence.json",
                anchor="as_of",
                observation=f"as_of {as_of!r} is not a valid YYYY-MM-DD ISO date.",
                required_fix="Provide a valid ISO date (YYYY-MM-DD) for the run's as_of before citing evidence.",
                acceptance_check="as_of parses as a valid YYYY-MM-DD date and every cited evidence item has available_at <= as_of.",
            )
        )

    cutoff_date = _parse_iso_date(initial_cutoff)
    if cutoff_date is None:
        cutoff_date = _parse_iso_date(_DEFAULT_INITIAL_CUTOFF)

    allowed = _normalize_allowed(allowed_source_ids)
    lookup: dict = sources_by_id if isinstance(sources_by_id, dict) else {}
    is_update = bool(is_update_run)

    findings.extend(
        _check_evidence_pit(evidence_doc, as_of_date, as_of_str, allowed, lookup, is_update, cutoff_date)
    )
    findings.extend(_check_assumptions_pit(assumptions_doc))
    return findings
