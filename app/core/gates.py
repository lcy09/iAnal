"""Deterministic gates (10 groups) for iAnal.

Each ``gate_*`` function returns a gate-result dict::

    {"gate_id": "G-EVD-01", "status": "pass" | "fail",
     "findings": [<finding dicts>], "checked_at": <ISO ts>}

Findings carry: finding_id, gate, source="gate", status="open", severity,
category, language, location, observation, evidence_refs, required_fix,
acceptance_check, code.  Gate failures never depend on LLM judgement except
G-RPT-01, which validates the Reviewer's structured report (identity, schema,
coverage and consistency with the frozen candidate).
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from ..tools import citations, evidence, finance, pit, wording
from . import updates
from .artifacts import read_json, sha256_file, sha256_hex, utc_now_iso
from .inputs import (
    INITIAL_CUTOFF,
    PACKAGE_VERSION,
    PROMPT_VERSION,
    UPDATE_DIR_REL,
    SubjectInputs,
    config_path,
    data_manifest_path,
    brief_path,
    load_subject_inputs,
    parse_brief_as_of,
    update_manifest_path,
)
from .manifest import check_manifest

REQUIRED_SECTIONS = ["summary", "business", "industry", "financials", "valuation", "risks", "appendix"]
REVIEW_SCOPE_REQUIRED = {"citation", "pit", "numeric", "valuation", "target_price", "bilingual", "wording", "risks"}
REVIEW_SEVERITIES = {"BLOCKER", "MAJOR", "MINOR", "NOTE"}
REVIEW_LANGUAGES = {"zh", "en", "both"}

_RAW_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])[-+]?\d[\d,]*(?:\.\d+)?%?(?![A-Za-z0-9_])")
_CAL_DATE_RE = re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")
_CAL_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?=\s*年|\b)")
_CODE_WITH_DIGITS_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,4}-\d+(?![0-9])")
_PERIOD_CODE_RE = re.compile(r"(?<![A-Za-z0-9])(?:(?:19|20)\d{2}\s*(?:Q[1-4]|H[12])(?![A-Za-z0-9])|FY\s*(?:19|20)\d{2}(?![0-9])|(?:19|20)\d{2}\s*[AFY](?![A-Za-z0-9]))", re.I)
_CN_FULL_DATE_RE = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
_CN_YEAR_MONTH_RE = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月")
_CN_MONTH_DAY_RE = re.compile(r"\d{1,2}\s*月\s*\d{1,2}\s*日")
_CN_MONTH_RE = re.compile(r"(?<!\d)\d{1,2}\s*月")
_EN_MONTHS = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
_EN_FULL_DATE_RE = re.compile(rf"\b{_EN_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b", re.I)
_EN_FULL_DATE_DMY_RE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_EN_MONTHS}\.?,?\s+\d{{4}}\b", re.I)
_EN_MONTH_YEAR_RE = re.compile(rf"\b{_EN_MONTHS}\.?,?\s+\d{{4}}\b", re.I)
_EN_MONTH_DAY_RE = re.compile(rf"\b{_EN_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I)
_MD_SEPARATOR_RE = re.compile(r"^\s*\|?[\s:\-|]+\|?\s*$")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _iso_valid(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _wrap_findings(gate_id: str, raw_findings: list[dict], *, default_category: str = "gate", default_language: str = "n/a") -> list[dict]:
    out: list[dict] = []
    for idx, f in enumerate(raw_findings or [], 1):
        if not isinstance(f, dict):
            f = {"observation": str(f)}
        loc = f.get("location")
        if not isinstance(loc, dict):
            loc = {"artifact": str(loc or ""), "anchor": ""}
        out.append(
            {
                "finding_id": str(f.get("finding_id") or f"{gate_id}-{idx:03d}"),
                "gate": gate_id,
                "source": "gate",
                "status": "open",
                "severity": f.get("severity") or "BLOCKER",
                "category": f.get("category") or default_category,
                "language": f.get("language") or default_language,
                "location": loc,
                "observation": f.get("observation") or f.get("message") or "",
                "evidence_refs": list(f.get("evidence_refs") or []),
                "required_fix": f.get("required_fix") or "repair according to the observation and re-run the gate",
                "acceptance_check": f.get("acceptance_check") or f"{gate_id} passes on the repaired candidate",
                "code": f.get("code") or "",
            }
        )
    return out


def make_gate_result(gate_id: str, raw_findings: list[dict], *, now_iso: str | None = None, default_category: str = "gate") -> dict:
    findings = _wrap_findings(gate_id, raw_findings, default_category=default_category)
    return {
        "gate_id": gate_id,
        "status": "pass" if not findings else "fail",
        "findings": findings,
        "checked_at": now_iso or utc_now_iso(),
    }


def _raw(code: str, anchor: str, observation: str, required_fix: str, *, severity: str = "BLOCKER", category: str = "input", artifact: str = "", acceptance: str = "") -> dict:
    return {
        "code": code,
        "severity": severity,
        "category": category,
        "language": "n/a",
        "location": {"artifact": artifact, "anchor": anchor},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": acceptance or "the gate passes after the input is corrected",
    }


# ---------------------------------------------------------------------------
# G-IN-01  input validation
# ---------------------------------------------------------------------------


def validate_inputs(root: str | Path, *, for_update: bool = False, now_iso: str | None = None) -> tuple[dict, SubjectInputs | None]:
    root = Path(root)
    raws: list[dict] = []
    cfg_rel = "data/companies/moore_threads/config.json"
    brief_rel = "data/companies/moore_threads/brief.md"
    man_rel = "data/companies/moore_threads/manifest.json"
    upd_rel = UPDATE_DIR_REL + "/manifest.json"

    config = brief_text = data_manifest = None
    cpath, bpath, mpath = config_path(root), brief_path(root), data_manifest_path(root)
    if not cpath.is_file():
        raws.append(_raw("IN_CONFIG_MISSING", "config", f"config file missing: {cfg_rel}", "restore frozen config.json", artifact=cfg_rel))
    else:
        try:
            config = read_json(cpath)
            if not isinstance(config, dict):
                raws.append(_raw("IN_CONFIG_SCHEMA", "config", "config.json is not an object", "fix config.json", artifact=cfg_rel))
                config = None
        except Exception as exc:
            raws.append(_raw("IN_CONFIG_JSON", "config", f"config.json unreadable: {exc}", "fix config.json JSON syntax", artifact=cfg_rel))
    if not bpath.is_file():
        raws.append(_raw("IN_BRIEF_MISSING", "brief", f"brief file missing: {brief_rel}", "restore frozen brief.md", artifact=brief_rel))
    else:
        brief_text = bpath.read_text(encoding="utf-8")
    if not mpath.is_file():
        raws.append(_raw("IN_MANIFEST_MISSING", "manifest", f"data manifest missing: {man_rel}", "restore manifest.json", artifact=man_rel))
    else:
        try:
            data_manifest = read_json(mpath)
            if not isinstance(data_manifest, dict):
                raws.append(_raw("IN_MANIFEST_SCHEMA", "manifest", "manifest.json is not an object", "fix manifest.json", artifact=man_rel))
                data_manifest = None
        except Exception as exc:
            raws.append(_raw("IN_MANIFEST_JSON", "manifest", f"manifest.json unreadable: {exc}", "fix manifest.json JSON syntax", artifact=man_rel))

    # ------------------------------------------------------------- config rules
    cfg = config or {}
    if config is not None:
        if cfg.get("project_id") != "evident-research":
            raws.append(_raw("IN_CONFIG_PROJECT", "config.project_id", f"project_id must be evident-research, got {cfg.get('project_id')!r}", "set project_id=evident-research", artifact=cfg_rel))
        if cfg.get("company_id") != "ianal":
            raws.append(_raw("IN_CONFIG_COMPANY", "config.company_id", f"company_id must be ianal, got {cfg.get('company_id')!r}", "set company_id=ianal", artifact=cfg_rel))
        langs = cfg.get("report_languages")
        if not isinstance(langs, list) or "zh-CN" not in langs or "en" not in langs:
            raws.append(_raw("IN_CONFIG_LANGS", "config.report_languages", "report_languages must include zh-CN and en", "configure both report languages", artifact=cfg_rel))
        sections = cfg.get("sections") if isinstance(cfg.get("sections"), dict) else {}
        req = sections.get("required") if isinstance(sections.get("required"), list) else []
        for sec in REQUIRED_SECTIONS:
            if sec not in req:
                raws.append(_raw("IN_CONFIG_SECTIONS", f"config.sections.required.{sec}", f"required section missing from config: {sec}", f"add {sec} to sections.required", artifact=cfg_rel))
        removed = sections.get("removed") if isinstance(sections.get("removed"), list) else []
        if "catalysts" not in removed:
            raws.append(_raw("IN_CONFIG_CATALYSTS", "config.sections.removed", "sections.removed must include catalysts", "remove catalysts from the report sections", artifact=cfg_rel))
        if "catalysts" in req:
            raws.append(_raw("IN_CONFIG_CATALYSTS_REQUIRED", "config.sections.required", "catalysts must not be a required section", "remove catalysts from required sections", artifact=cfg_rel))
        rating = sections.get("rating") if isinstance(sections.get("rating"), dict) else {}
        if rating.get("allowed") is not False:
            raws.append(_raw("IN_CONFIG_RATING", "config.sections.rating.allowed", "rating must be disabled (allowed=false)", "set sections.rating.allowed=false", artifact=cfg_rel))
        valuation = sections.get("valuation") if isinstance(sections.get("valuation"), dict) else {}
        if valuation.get("valuation_range") is not True or valuation.get("scenarios") is not True or valuation.get("sensitivity") is not True:
            raws.append(_raw("IN_CONFIG_VALUATION", "config.sections.valuation", "valuation must include valuation_range, scenarios and sensitivity", "enable valuation range, scenarios and sensitivity", artifact=cfg_rel))
        tp = valuation.get("target_price") if isinstance(valuation.get("target_price"), dict) else {}
        if tp.get("allowed") is not True or tp.get("figure_id") != "FIG-TARGET-PRICE" or tp.get("is_illustrative") is not True or tp.get("rating", "x") is not None:
            raws.append(_raw("IN_CONFIG_TARGET_PRICE", "config.sections.valuation.target_price", "target price must be allowed as FIG-TARGET-PRICE, illustrative, rating=null", "fix target_price config", artifact=cfg_rel))
        policy = cfg.get("policy") if isinstance(cfg.get("policy"), dict) else {}
        if policy.get("allow_rating") is not False:
            raws.append(_raw("IN_CONFIG_ALLOW_RATING", "config.policy.allow_rating", "policy.allow_rating must be false", "set allow_rating=false", artifact=cfg_rel))
        if policy.get("allow_target_price") is not True:
            raws.append(_raw("IN_CONFIG_ALLOW_TARGET", "config.policy.allow_target_price", "policy.allow_target_price must be true", "set allow_target_price=true", artifact=cfg_rel))
        if not isinstance(policy.get("required_clean_reviews"), int) or policy.get("required_clean_reviews", 0) < 1:
            raws.append(_raw("IN_CONFIG_CLEAN_REVIEWS", "config.policy.required_clean_reviews", "required_clean_reviews must be an integer >= 1", "fix policy.required_clean_reviews", artifact=cfg_rel))
        budgets = cfg.get("budgets") if isinstance(cfg.get("budgets"), dict) else {}
        for key in ("max_rounds", "max_attempts_per_step", "llm_timeout_seconds", "max_tool_calls_per_round", "max_total_active_seconds"):
            val = budgets.get(key)
            if isinstance(val, bool) or not isinstance(val, (int, float)) or val <= 0:
                raws.append(_raw("IN_CONFIG_BUDGET", f"config.budgets.{key}", f"invalid budget {key}={val!r}", "set positive budget values", artifact=cfg_rel))
        checks = cfg.get("checks") if isinstance(cfg.get("checks"), dict) else {}
        if len(checks.get("required") or []) != 10:
            raws.append(_raw("IN_CONFIG_GATES", "config.checks.required", "config must list exactly 10 required gates", "list all 10 gate ids", artifact=cfg_rel))
        dp = cfg.get("data_policy") if isinstance(cfg.get("data_policy"), dict) else {}
        if dp.get("origin") != "public" or not isinstance(dp.get("max_quote_chars"), int):
            raws.append(_raw("IN_CONFIG_DATA_POLICY", "config.data_policy", "data_policy must declare origin=public and integer max_quote_chars", "fix data_policy", artifact=cfg_rel))
        disc = cfg.get("disclaimers") if isinstance(cfg.get("disclaimers"), dict) else {}
        if not disc.get("zh") or not disc.get("en"):
            raws.append(_raw("IN_CONFIG_DISCLAIMERS", "config.disclaimers", "config disclaimers zh/en missing", "restore approved D-10 disclaimers", artifact=cfg_rel))

    # -------------------------------------------------------------- brief/as_of
    brief_as_of = parse_brief_as_of(brief_text or "")
    if brief_text is not None:
        if not brief_as_of:
            raws.append(_raw("IN_BRIEF_ASOF", "brief.as_of", "cannot parse as_of from brief.md", "add as_of date to brief", artifact=brief_rel))
        elif not _iso_valid(brief_as_of):
            raws.append(_raw("IN_BRIEF_ASOF_FORMAT", "brief.as_of", f"invalid as_of date: {brief_as_of}", "use YYYY-MM-DD", artifact=brief_rel))

    # ------------------------------------------------------------- data manifest
    cutoff = INITIAL_CUTOFF
    if data_manifest is not None:
        if data_manifest.get("project_id") not in (None, "evident-research"):
            raws.append(_raw("IN_MANIFEST_PROJECT", "manifest.project_id", f"unexpected project_id {data_manifest.get('project_id')!r}", "fix manifest project_id", artifact=man_rel))
        if data_manifest.get("origin") != "public":
            raws.append(_raw("IN_MANIFEST_ORIGIN", "manifest.origin", "manifest origin must be public", "use public sources only", artifact=man_rel))
        man_as_of = data_manifest.get("as_of")
        if not _iso_valid(man_as_of):
            raws.append(_raw("IN_MANIFEST_ASOF", "manifest.as_of", f"invalid manifest as_of: {man_as_of!r}", "use YYYY-MM-DD", artifact=man_rel))
        elif brief_as_of and man_as_of != brief_as_of:
            raws.append(_raw("IN_MANIFEST_ASOF_MISMATCH", "manifest.as_of", f"manifest as_of {man_as_of} != brief as_of {brief_as_of}", "align manifest.as_of and brief as_of", artifact=man_rel))
        sources = data_manifest.get("sources")
        if not isinstance(sources, list) or not sources:
            raws.append(_raw("IN_MANIFEST_NO_SOURCES", "manifest.sources", "manifest has no sources", "list public sources", artifact=man_rel))
        else:
            seen: set[str] = set()
            for idx, src in enumerate(sources):
                if not isinstance(src, dict):
                    raws.append(_raw("IN_SOURCE_ENTRY", f"sources[{idx}]", "source entry is not an object", "fix source entry", artifact=man_rel))
                    continue
                sid = src.get("source_id")
                anchor = str(sid or f"sources[{idx}]")
                if not isinstance(sid, str) or not sid:
                    raws.append(_raw("IN_SOURCE_ID", anchor, "source_id missing", "add source_id", artifact=man_rel))
                    continue
                if sid in seen:
                    raws.append(_raw("IN_SOURCE_DUPLICATE", anchor, f"duplicate source_id: {sid}", "remove duplicate source", artifact=man_rel))
                seen.add(sid)
                for key in ("title", "doc_type", "fiscal_period", "published_at", "available_at", "origin", "source_url", "publisher", "license_note", "locator_scheme", "excerpt_file", "sha256", "size_bytes", "language"):
                    if src.get(key) in (None, ""):
                        raws.append(_raw(f"IN_SOURCE_FIELD_{key.upper()}", anchor, f"source {sid} missing {key}", f"add {key} to source {sid}", artifact=man_rel))
                if src.get("origin") != "public":
                    raws.append(_raw("IN_SOURCE_ORIGIN", anchor, f"source {sid} origin must be public", "only public sources are allowed", artifact=man_rel))
                url = src.get("source_url")
                if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                    raws.append(_raw("IN_SOURCE_URL", anchor, f"source {sid} has invalid source_url", "provide an http(s) URL", artifact=man_rel))
                av = src.get("available_at")
                pub = src.get("published_at")
                if av and not _iso_valid(av):
                    raws.append(_raw("IN_SOURCE_AVAILABLE_DATE", anchor, f"source {sid} has invalid available_at {av!r}", "use YYYY-MM-DD", artifact=man_rel))
                if pub and not _iso_valid(pub):
                    raws.append(_raw("IN_SOURCE_PUBLISHED_DATE", anchor, f"source {sid} has invalid published_at {pub!r}", "use YYYY-MM-DD", artifact=man_rel))
                if _iso_valid(av) and _iso_valid(man_as_of) and av > man_as_of:
                    raws.append(_raw("IN_SOURCE_AFTER_ASOF", anchor, f"source {sid} available_at {av} is after manifest as_of {man_as_of}", "initial manifest must only contain sources available by as_of", artifact=man_rel))
                if _iso_valid(pub) and _iso_valid(av) and pub > av:
                    raws.append(_raw("IN_SOURCE_DATE_ORDER", anchor, f"source {sid} published_at {pub} is after available_at {av}", "fix source dates", artifact=man_rel))
                rel = src.get("excerpt_file")
                if isinstance(rel, str) and rel:
                    try:
                        ep = (root / rel).resolve()
                        ep.relative_to(root.resolve())
                    except (ValueError, OSError):
                        raws.append(_raw("IN_SOURCE_EXCERPT_PATH", anchor, f"excerpt path escapes project root: {rel}", "store excerpts inside data/", artifact=man_rel))
                    else:
                        if not ep.is_file():
                            raws.append(_raw("IN_SOURCE_EXCERPT_MISSING", anchor, f"excerpt file missing for {sid}: {rel}", "add the frozen excerpt file", artifact=man_rel))
                        else:
                            raw = ep.read_bytes()
                            if src.get("size_bytes") != len(raw):
                                raws.append(_raw("IN_SOURCE_SIZE_MISMATCH", anchor, f"size_bytes mismatch for {sid}", "run scripts/build_manifests.py to regenerate manifest", artifact=man_rel))
                            if src.get("sha256") != sha256_hex(raw):
                                raws.append(_raw("IN_SOURCE_SHA_MISMATCH", anchor, f"sha256 mismatch for {sid}", "run scripts/build_manifests.py to regenerate manifest", artifact=man_rel))

    # --------------------------------------------------------- update manifest
    if for_update:
        upath = update_manifest_path(root)
        if not upath.is_file():
            raws.append(_raw("IN_UPDATE_MISSING", "update_manifest", f"update manifest missing: {upd_rel}", "restore the frozen update manifest", artifact=upd_rel))
        else:
            try:
                um = read_json(upath)
                if isinstance(um, dict) and isinstance(data_manifest, dict):
                    project_id = str(cfg.get("project_id", "evident-research"))
                    for f in updates.validate_update_manifest(um, root, project_id=project_id):
                        raw = dict(f)
                        raw.setdefault("category", "input")
                        raw["location"] = {"artifact": upd_rel, "anchor": (f.get("location") or {}).get("anchor", "")}
                        raws.append(raw)
                    initial_ids = {s.get("source_id") for s in (data_manifest.get("sources") or []) if isinstance(s, dict)}
                    for s in um.get("sources") or []:
                        if isinstance(s, dict) and s.get("source_id") in initial_ids:
                            raws.append(_raw("IN_UPDATE_SOURCE_COLLISION", str(s.get("source_id")), f"update source {s.get('source_id')} duplicates an initial source_id", "use a distinct source_id for update sources", artifact=upd_rel))
            except Exception as exc:
                raws.append(_raw("IN_UPDATE_JSON", "update_manifest", f"update manifest unreadable: {exc}", "fix update manifest JSON", artifact=upd_rel))

    result = make_gate_result("G-IN-01", raws, now_iso=now_iso, default_category="input")
    if result["status"] != "pass":
        return result, None
    try:
        inputs = load_subject_inputs(root, for_update=for_update)
    except Exception as exc:  # pragma: no cover - defensive
        res = make_gate_result("G-IN-01", [_raw("IN_LOAD", "inputs", f"failed to load inputs: {exc}", "fix input files", category="input")], now_iso=now_iso)
        return res, None
    return result, inputs


# ---------------------------------------------------------------------------
# evidence / point-in-time / citations / numeric / compliance
# ---------------------------------------------------------------------------


def gate_evidence(inputs: SubjectInputs, evidence_doc: dict, *, now_iso: str | None = None) -> dict:
    sources = inputs.sources_for(include_update=inputs.is_update_run)
    max_q = int((inputs.config.get("data_policy") or {}).get("max_quote_chars", 160))
    raws = evidence.check_evidence(evidence_doc, sources, inputs.root, max_quote_chars=max_q)
    return make_gate_result("G-EVD-01", raws, now_iso=now_iso, default_category="evidence")


def gate_pit(inputs: SubjectInputs, evidence_doc: dict, assumptions_doc: dict, *, now_iso: str | None = None) -> dict:
    allowed = inputs.source_ids_for(include_update=inputs.is_update_run)
    sources = inputs.sources_for(include_update=inputs.is_update_run)
    raws = pit.check_pit(
        evidence_doc,
        assumptions_doc,
        inputs.as_of,
        allowed,
        sources,
        is_update_run=inputs.is_update_run,
        initial_cutoff=INITIAL_CUTOFF,
    )
    return make_gate_result("G-PIT-01", raws, now_iso=now_iso, default_category="pit")


def gate_citations(inputs: SubjectInputs, evidence_doc: dict, model_outputs: dict, drafts: dict, *, now_iso: str | None = None) -> dict:
    raws = citations.check_citations(
        drafts.get("zh", ""),
        drafts.get("en", ""),
        evidence_doc,
        model_outputs,
        inputs.config,
    )
    return make_gate_result("G-CIT-01", raws, now_iso=now_iso, default_category="citation")


def _strip_for_number_scan(text: str, config: dict, as_of: str, ticker: str) -> str:
    s = citations.strip_html_comments(text or "")
    s = re.sub(r"\{\{FIG:[^{}]+\}\}", " ", s)
    s = re.sub(r"\[EV-\d{6}\]", " ", s)
    for key in ("zh", "en"):
        val = ((config.get("disclaimers") or {}).get(key)) or ""
        if val:
            s = s.replace(val, " ")
    tp = ((config.get("sections") or {}).get("valuation") or {}).get("target_price") or {}
    for key in ("label_zh", "label_en"):
        val = tp.get(key) or ""
        if val:
            s = s.replace(val, " ")
    if as_of:
        s = s.replace(as_of, " ")
    if ticker:
        s = s.replace(ticker, " ")
        digits = ticker.split(".")[0]
        s = s.replace(digits, " ")
    s = _CAL_DATE_RE.sub(" ", s)
    s = _CN_FULL_DATE_RE.sub(" ", s)
    s = _CN_YEAR_MONTH_RE.sub(" ", s)
    s = _CN_MONTH_DAY_RE.sub(" ", s)
    s = _CN_MONTH_RE.sub(" ", s)
    s = _EN_FULL_DATE_RE.sub(" ", s)
    s = _EN_FULL_DATE_DMY_RE.sub(" ", s)
    s = _EN_MONTH_YEAR_RE.sub(" ", s)
    s = _EN_MONTH_DAY_RE.sub(" ", s)
    s = _PERIOD_CODE_RE.sub(" ", s)
    s = _CAL_YEAR_RE.sub(" ", s)
    s = _CODE_WITH_DIGITS_RE.sub(" ", s)
    return s


def find_raw_numbers(text: str, config: dict, as_of: str, ticker: str = "") -> list[dict]:
    """Find numeric literals that are not figure placeholders / allowed labels."""

    stripped = _strip_for_number_scan(text, config, as_of, ticker)
    hits = []
    for m in _RAW_NUMBER_RE.finditer(stripped):
        start, end = m.start(), m.end()
        excerpt = stripped[max(0, start - 25): min(len(stripped), end + 25)].replace("\n", " ").strip()
        hits.append({"token": m.group(0), "excerpt": excerpt})
    return hits


def _section_for_offset(text: str, offset: int) -> str:
    """Best-effort section key for a character offset (uses H2 headings)."""

    current = "preamble"
    for m in re.finditer(r"^##\s+([A-Za-z_][A-Za-z0-9_-]*)\b", text[:offset], flags=re.M):
        current = m.group(1).lower()
    return current


def gate_numeric(inputs: SubjectInputs, drafts: dict, model_outputs: dict, *, now_iso: str | None = None) -> dict:
    raws: list[dict] = []
    cfg = inputs.config
    outputs = model_outputs if isinstance(model_outputs, dict) else {}
    fig_by_id = {}
    for fig in outputs.get("figures") or []:
        if isinstance(fig, dict) and isinstance(fig.get("figure_id"), str):
            fig_by_id[fig["figure_id"]] = fig
    tp = outputs.get("target_price")
    if isinstance(tp, dict) and isinstance(tp.get("figure_id"), str):
        fig_by_id.setdefault(tp["figure_id"], tp)
    ticker = str((inputs.subject or {}).get("ticker", ""))

    for lang in ("zh", "en"):
        draft = drafts.get(lang, "") if isinstance(drafts, dict) else ""
        artifact = f"draft.{lang}.md"
        # unknown figure placeholders
        for fid in citations.extract_figure_refs(draft):
            if fid not in fig_by_id:
                raws.append(_raw("NUM_UNKNOWN_FIGURE", fid, f"{artifact}: placeholder {{{{FIG:{fid}}}}} is not in the figure registry", f"register {fid} or fix the placeholder", category="numeric", artifact=artifact, acceptance="every figure placeholder resolves to a registry figure"))
        # raw numeric literals outside placeholders/labels
        for hit in find_raw_numbers(draft, cfg, inputs.as_of, ticker):
            raw = _raw("NUM_UNREGISTERED_NUMBER", hit["token"], f"{artifact}: raw number {hit['token']!r} is not a {{{{FIG:...}}}} placeholder (context: {hit['excerpt']})", "replace the numeric literal with a registered figure placeholder", category="numeric", artifact=artifact, acceptance="no raw numeric literals remain outside figure placeholders / approved labels")
            raw["language"] = lang
            raws.append(raw)
        # placeholders must resolve to complete figures
        for fid in sorted(set(citations.extract_figure_refs(draft))):
            fig = fig_by_id.get(fid)
            if not isinstance(fig, dict) or fig.get("value") is None or not fig.get("display"):
                raws.append(_raw("NUM_FIGURE_INCOMPLETE", fid, f"{artifact}: figure {fid} lacks value/display in registry", "compute figures via app.tools.finance and register value/display", category="numeric", artifact=artifact))
    # both languages must share the same registry and both must be present
    for lang in ("zh", "en"):
        if not isinstance(drafts.get(lang), str) or not drafts.get(lang, "").strip():
            raws.append(_raw("NUM_DRAFT_MISSING", "document", f"draft.{lang}.md is empty; cannot verify numbers for both languages", "provide both zh and en drafts", category="numeric", artifact=f"draft.{lang}.md"))
    return make_gate_result("G-NUM-01", raws, now_iso=now_iso, default_category="numeric")


def gate_model(inputs: SubjectInputs, model_outputs: dict, assumptions_doc: dict, *, now_iso: str | None = None) -> dict:
    assumptions = []
    if isinstance(assumptions_doc, dict) and isinstance(assumptions_doc.get("assumptions"), list):
        assumptions = assumptions_doc["assumptions"]
    raws = finance.verify_registry(model_outputs, policy=inputs.config.get("policy"), assumptions=assumptions)
    return make_gate_result("G-NUM-02", raws, now_iso=now_iso, default_category="numeric")


def gate_compliance(inputs: SubjectInputs, drafts: dict, *, now_iso: str | None = None) -> dict:
    raws = wording.check_compliance(drafts if isinstance(drafts, dict) else {}, inputs.config, inputs.as_of)
    return make_gate_result("G-CMP-01", raws, now_iso=now_iso, default_category="compliance")


# ---------------------------------------------------------------------------
# G-RPT-01  Reviewer report validation
# ---------------------------------------------------------------------------


def expected_review_binding(inputs: SubjectInputs, state: dict) -> dict:
    cand = state.get("candidate") or {}
    return {
        "run_id": state.get("run_id"),
        "round": state.get("round"),
        "candidate_id": cand.get("candidate_id"),
        "candidate_hash": cand.get("candidate_hash"),
        "evidence_set_hash": cand.get("evidence_set_hash"),
        "input_version": {
            "data_manifest_hash": state.get("data_manifest_hash"),
            "config_hash": state.get("config_hash"),
            "brief_hash": state.get("brief_hash"),
        },
    }


def validate_review_report(review: object, expected: dict, *, now_iso: str | None = None) -> tuple[dict, list[dict]]:
    """Return ``(gate_result, valid_findings)``; findings are wrapped gate findings."""

    raws: list[dict] = []
    art = "review.json"
    loc = lambda anchor: {"artifact": art, "anchor": anchor}  # noqa: E731

    def bad(code: str, anchor: str, obs: str, fix: str = "return a valid Reviewer JSON report matching the frozen candidate") -> None:
        raws.append(_raw(code, anchor, obs, fix, category="review", artifact=art, acceptance="G-RPT-01 passes: valid schema and identity bound to the current round/candidate"))

    if review is None:
        bad("RPT_MISSING", "report", "review report missing for the current round/candidate", "dispatch the Reviewer and submit its structured JSON report")
        return make_gate_result("G-RPT-01", raws, now_iso=now_iso, default_category="review"), _wrap_findings("G-RPT-01", raws, default_category="review")

    if not isinstance(review, dict):
        bad("RPT_NOT_OBJECT", "report", "review report is not a JSON object")
        res = make_gate_result("G-RPT-01", raws, now_iso=now_iso, default_category="review")
        return res, res["findings"]

    required_str = ("report_id", "reviewer_role", "run_id", "candidate_id", "candidate_hash", "evidence_set_hash", "verdict")
    for key in required_str:
        if not isinstance(review.get(key), str) or not review.get(key):
            bad(f"RPT_FIELD_{key.upper()}", key, f"review.{key} missing or not a non-empty string")
    if review.get("reviewer_role") != "reviewer":
        bad("RPT_ROLE", "reviewer_role", f"reviewer_role must be 'reviewer', got {review.get('reviewer_role')!r}")
    if review.get("run_id") != expected.get("run_id"):
        bad("RPT_RUN_MISMATCH", "run_id", f"review.run_id {review.get('run_id')!r} != current run {expected.get('run_id')!r}")
    if not isinstance(review.get("round"), int) or isinstance(review.get("round"), bool) or review.get("round") != expected.get("round"):
        bad("RPT_ROUND_MISMATCH", "round", f"review.round {review.get('round')!r} != current round {expected.get('round')!r}")
    if review.get("candidate_id") != expected.get("candidate_id"):
        bad("RPT_CANDIDATE_ID", "candidate_id", f"review.candidate_id {review.get('candidate_id')!r} != frozen candidate {expected.get('candidate_id')!r}")
    if review.get("candidate_hash") != expected.get("candidate_hash"):
        bad("RPT_CANDIDATE_HASH", "candidate_hash", "review.candidate_hash does not match the frozen candidate hash")
    if review.get("evidence_set_hash") != expected.get("evidence_set_hash"):
        bad("RPT_EVIDENCE_HASH", "evidence_set_hash", "review.evidence_set_hash does not match the frozen evidence set hash")
    iv = review.get("input_version") if isinstance(review.get("input_version"), dict) else {}
    exp_iv = expected.get("input_version") or {}
    for key in ("data_manifest_hash", "config_hash", "brief_hash"):
        if iv.get(key) != exp_iv.get(key):
            bad("RPT_INPUT_VERSION", f"input_version.{key}", f"review.input_version.{key} does not match frozen inputs")
    verdict = review.get("verdict")
    if verdict not in {"clean", "findings"}:
        bad("RPT_VERDICT", "verdict", f"review.verdict must be 'clean' or 'findings', got {verdict!r}")
    scope = review.get("checked_scope")
    if not isinstance(scope, list) or not scope:
        bad("RPT_SCOPE", "checked_scope", "review.checked_scope must list the checked categories covering both languages and target price")
    else:
        missing_scope = sorted(REVIEW_SCOPE_REQUIRED - {str(s) for s in scope})
        if missing_scope:
            bad("RPT_SCOPE_MISSING", "checked_scope", f"checked_scope missing required categories: {', '.join(missing_scope)}")
    raw_findings = review.get("findings")
    if not isinstance(raw_findings, list):
        bad("RPT_FINDINGS", "findings", "review.findings must be a list (may be empty for clean verdicts)")
        raw_findings = []
    seen_ids: set[str] = set()
    blocking_sev = {"BLOCKER", "MAJOR"}
    for idx, f in enumerate(raw_findings):
        anchor = f"findings[{idx}]"
        if not isinstance(f, dict):
            bad("RPT_FINDING_OBJECT", anchor, "finding entry is not an object")
            continue
        fid = f.get("finding_id")
        if not isinstance(fid, str) or not fid:
            bad("RPT_FINDING_ID", anchor, "finding_id missing")
        elif fid in seen_ids:
            bad("RPT_FINDING_DUPLICATE", anchor, f"duplicate finding_id: {fid}")
        else:
            seen_ids.add(fid)
        if f.get("severity") not in REVIEW_SEVERITIES:
            bad("RPT_FINDING_SEVERITY", anchor, f"invalid severity: {f.get('severity')!r}")
        for key in ("category", "observation", "required_fix", "acceptance_check"):
            if not isinstance(f.get(key), str) or not f.get(key).strip():
                bad(f"RPT_FINDING_{key.upper()}", anchor, f"finding missing {key}")
        if f.get("language") not in REVIEW_LANGUAGES:
            bad("RPT_FINDING_LANGUAGE", anchor, f"invalid language: {f.get('language')!r}")
        locv = f.get("location")
        if not ((isinstance(locv, str) and locv.strip()) or (isinstance(locv, dict) and locv)):
            bad("RPT_FINDING_LOCATION", anchor, "finding missing locatable location")
        if "evidence_refs" in f and not isinstance(f["evidence_refs"], list):
            bad("RPT_FINDING_EVIDENCE", anchor, "finding.evidence_refs must be a list")
    if verdict == "clean":
        has_blocking = any(isinstance(f, dict) and f.get("severity") in blocking_sev for f in raw_findings)
        if has_blocking:
            bad("RPT_CLEAN_CONTRADICTION", "verdict", "verdict=clean contradicts BLOCKER/MAJOR findings")
    if verdict == "findings" and not raw_findings:
        bad("RPT_FINDINGS_EMPTY", "findings", "verdict=findings requires a non-empty findings list")

    res = make_gate_result("G-RPT-01", raws, now_iso=now_iso, default_category="review")
    return res, res["findings"]


def gate_review(review: object, inputs: SubjectInputs, state: dict, *, now_iso: str | None = None) -> dict:
    expected = expected_review_binding(inputs, state)
    res, _ = validate_review_report(review, expected, now_iso=now_iso)
    return res


# ---------------------------------------------------------------------------
# G-MAN-01 / G-UPD-01 wrappers
# ---------------------------------------------------------------------------


def gate_manifest(manifest: dict, output_dir: str | Path, config: dict, *, manifest_file: str | Path | None = None, manifest_sha_file: str | Path | None = None, now_iso: str | None = None) -> dict:
    raws = check_manifest(manifest, output_dir, config, manifest_file=manifest_file, manifest_sha_file=manifest_sha_file)
    return make_gate_result("G-MAN-01", raws, now_iso=now_iso, default_category="manifest")


def gate_update(manifest: dict, root: str | Path, *, project_id: str = "evident-research", now_iso: str | None = None) -> dict:
    raws = updates.validate_update_manifest(manifest, root, project_id=project_id)
    return make_gate_result("G-UPD-01", raws, now_iso=now_iso, default_category="update")


# ---------------------------------------------------------------------------
# convenience for Controller
# ---------------------------------------------------------------------------


def blocking_findings(findings: list[dict], config: dict) -> list[dict]:
    sev = set((config.get("policy") or {}).get("blocking_severities", ["BLOCKER", "MAJOR"]))
    return [f for f in findings if isinstance(f, dict) and f.get("severity") in sev]


def nonblocking_findings(findings: list[dict], config: dict) -> list[dict]:
    sev = set((config.get("policy") or {}).get("blocking_severities", ["BLOCKER", "MAJOR"]))
    return [f for f in findings if isinstance(f, dict) and f.get("severity") not in sev]


def run_candidate_gates(inputs: SubjectInputs, evidence_doc: dict, assumptions_doc: dict, model_outputs: dict, drafts: dict, *, now_iso: str | None = None) -> dict[str, dict]:
    """Run the six deterministic candidate gates; return ``{gate_id: result}``."""

    results = {
        "G-EVD-01": gate_evidence(inputs, evidence_doc, now_iso=now_iso),
        "G-PIT-01": gate_pit(inputs, evidence_doc, assumptions_doc, now_iso=now_iso),
        "G-CIT-01": gate_citations(inputs, evidence_doc, model_outputs, drafts, now_iso=now_iso),
        "G-NUM-01": gate_numeric(inputs, drafts, model_outputs, now_iso=now_iso),
        "G-NUM-02": gate_model(inputs, model_outputs, assumptions_doc, now_iso=now_iso),
        "G-CMP-01": gate_compliance(inputs, drafts, now_iso=now_iso),
    }
    return results
