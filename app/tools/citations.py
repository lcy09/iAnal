"""Deterministic citation checks (``G-CIT-01``) for bilingual report drafts.

Standard library only.  Public API:

- ``EV_TOKEN_RE`` / ``FIG_PLACEHOLDER_RE``
- ``strip_html_comments(text)``
- ``extract_evidence_refs(text)`` / ``extract_figure_refs(text)``
- ``is_exempt_sentence(sentence, config)``
- ``citation_coverage(markdown, config)``
- ``check_citations(draft_zh, draft_en, evidence_doc, model_outputs, config, coverage_required=None)``

Findings are plain dicts shared with the other deterministic gates::

    {
        "code": "CIT_...",
        "severity": "BLOCKER" | "MAJOR",
        "category": "citation" | "target_price" | "bilingual",
        "language": "zh" | "en" | "both",
        "location": {"artifact": "draft.zh.md" | "draft.en.md" | "draft.both",
                     "anchor": "§<section>" | "document"},
        "observation": "...",
        "required_fix": "...",
        "acceptance_check": "...",
    }
"""

from __future__ import annotations

import re

from app.tools.docparse import SECTION_KEYS, parse_sections

EV_TOKEN_RE = re.compile(r"\[(EV-\d{6})\]")
FIG_PLACEHOLDER_RE = re.compile(r"\{\{FIG:([^{}]+)\}\}")

_HTML_COMMENT_RE = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
_DANGLING_EV_RE = re.compile(r"\[EV-", re.IGNORECASE)
_H2_TOKEN_RE = re.compile(r"^##\s+([A-Za-z_][A-Za-z0-9_-]*)")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?[\s:\-|]+\|?\s*$")
_LIST_MARKER_RE = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?])|(?<=\.)(?=\s|$)")

_COVERAGE_EPS = 1e-9
_DEFAULT_TP_FIGURE = "FIG-TARGET-PRICE"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _as_text(value) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return str(value)


def _finding(
    code: str,
    severity: str,
    category: str,
    language: str,
    anchor: str,
    observation: str,
    required_fix: str,
    acceptance_check: str,
) -> dict:
    artifact = "draft.both" if language == "both" else f"draft.{language}.md"
    return {
        "code": code,
        "severity": severity,
        "category": category,
        "language": language,
        "location": {"artifact": artifact, "anchor": anchor},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": acceptance_check,
    }


def _anchor(section: str | None) -> str:
    return f"§{section}" if section else "document"


def _target_price_config(config) -> dict:
    if not isinstance(config, dict):
        return {}
    sections = config.get("sections")
    if not isinstance(sections, dict):
        return {}
    valuation = sections.get("valuation")
    if not isinstance(valuation, dict):
        return {}
    target_price = valuation.get("target_price")
    return target_price if isinstance(target_price, dict) else {}


def _target_price_figure(config) -> str:
    figure = _target_price_config(config).get("figure_id")
    if isinstance(figure, str) and figure.strip():
        return figure.strip()
    return _DEFAULT_TP_FIGURE


# ---------------------------------------------------------------------------
# Public regex / extraction helpers
# ---------------------------------------------------------------------------


def strip_html_comments(text: str) -> str:
    """Remove ``<!-- ... -->`` comments (also tolerates an unterminated tail)."""

    return _HTML_COMMENT_RE.sub("", _as_text(text))


def extract_evidence_refs(text: str) -> list[str]:
    """Ordered list of ``EV-xxxxxx`` ids (duplicates kept), comments ignored."""

    return [m.group(1) for m in EV_TOKEN_RE.finditer(strip_html_comments(text))]


def extract_figure_refs(text: str) -> list[str]:
    """Ordered list of ``{{FIG:<id>}}`` ids (duplicates kept), comments ignored."""

    return [
        m.group(1).strip()
        for m in FIG_PLACEHOLDER_RE.finditer(strip_html_comments(text))
    ]


# ---------------------------------------------------------------------------
# Exemption rules
# ---------------------------------------------------------------------------


def _exempt_texts(config: dict) -> list[str]:
    """Approved non-factual texts taken from config (disclaimers + TP labels)."""

    if not isinstance(config, dict):
        return []
    out: list[str] = []

    disclaimers = config.get("disclaimers")
    if isinstance(disclaimers, dict):
        for key in ("zh", "en"):
            value = disclaimers.get(key)
            if isinstance(value, str) and value.strip():
                out.append(value)

    sections = config.get("sections")
    if isinstance(sections, dict):
        valuation = sections.get("valuation")
        if isinstance(valuation, dict):
            target_price = valuation.get("target_price")
            if isinstance(target_price, dict):
                for key in ("label_zh", "label_en"):
                    value = target_price.get(key)
                    if isinstance(value, str) and value.strip():
                        out.append(value)
    return out


def _has_content(text: str) -> bool:
    # ``str.isalnum`` is True for ASCII letters/digits and for CJK ideographs.
    return any(ch.isalnum() for ch in text)


def is_exempt_sentence(sentence: str, config: dict) -> bool:
    """True for approved disclaimer/label sentences and punctuation-only text."""

    text = _as_text(sentence)
    if not _has_content(text):
        return True
    for exempt in _exempt_texts(config):
        if exempt in text:
            return True
    return False


def _consists_only_of_exempt(line: str, config: dict) -> bool:
    """True when a line is exempt text plus punctuation / Markdown noise only."""

    if not _has_content(line):
        return True
    remaining = line
    for exempt in _exempt_texts(config):
        remaining = remaining.replace(exempt, " ")
    if not _has_content(remaining):
        return True
    sentences = [part.strip() for part in _split_sentences(_strip_list_marker(line))]
    sentences = [part for part in sentences if part]
    return bool(sentences) and all(is_exempt_sentence(part, config) for part in sentences)


# ---------------------------------------------------------------------------
# Citation coverage
# ---------------------------------------------------------------------------


def _split_sentences(text: str) -> list[str]:
    """Split after ``。！？!?`` and after ``.`` followed by whitespace / end.

    Decimals such as ``150,552.51`` are not split because the dot is followed
    by a digit.
    """

    return _SENTENCE_SPLIT_RE.split(text)


def _strip_list_marker(line: str) -> str:
    return _LIST_MARKER_RE.sub("", line, count=1)


def _is_table_separator(line: str) -> bool:
    return bool(_TABLE_SEPARATOR_RE.match(line)) and "-" in line


def _next_nonempty_is_separator(lines: list[str], index: int) -> bool:
    for next_line in lines[index + 1 :]:
        stripped = next_line.strip()
        if not stripped:
            continue
        return _is_table_separator(stripped)
    return False


def _section_units(body: str, config: dict) -> list[str]:
    """Extract citation units from one section body (see ``citation_coverage``)."""

    cleaned = strip_html_comments(_as_text(body)).replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.split("\n")
    units: list[str] = []

    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if _is_table_separator(line):
            continue
        # Table header row: contains a pipe and is followed by a separator row.
        if "|" in line and _next_nonempty_is_separator(lines, index):
            continue
        if line.startswith("|"):
            # A table data row is one unit per row.
            if is_exempt_sentence(line, config) or _consists_only_of_exempt(line, config):
                continue
            units.append(line)
            continue
        if _consists_only_of_exempt(line, config):
            continue
        for sentence in _split_sentences(_strip_list_marker(line)):
            item = sentence.strip()
            if not item or is_exempt_sentence(item, config):
                continue
            units.append(item)
    return units


def citation_coverage(markdown: str, config: dict) -> dict:
    """Compute citation coverage over canonical required sections present.

    A unit is covered iff it contains at least one format-valid
    ``[EV-xxxxxx]`` token.  Approved disclaimer / target-price-label sentences
    and pure-markup lines are exempt.  Figure placeholders alone do not cover a
    unit (strict rule).
    """

    parsed = parse_sections(_as_text(markdown))
    sections = parsed.get("sections", {})
    per_section: dict[str, dict] = {}
    uncovered: list[dict] = []
    total_all = 0
    covered_all = 0

    for key in SECTION_KEYS:
        if key not in sections:
            continue
        units = _section_units(sections[key], config)
        total = len(units)
        covered = 0
        for unit in units:
            if EV_TOKEN_RE.search(unit):
                covered += 1
            else:
                uncovered.append({"section": key, "excerpt": unit[:80]})
        per_section[key] = {
            "total": total,
            "covered": covered,
            "coverage": 1.0 if total == 0 else covered / total,
        }
        total_all += total
        covered_all += covered

    return {
        "units_total": total_all,
        "units_covered": covered_all,
        "coverage": 1.0 if total_all == 0 else covered_all / total_all,
        "per_section": per_section,
        "uncovered": uncovered,
    }


# ---------------------------------------------------------------------------
# Token scanning with section anchors
# ---------------------------------------------------------------------------


def _iter_lines_with_sections(markdown):
    """Yield ``(section_key_or_None, line)`` over comment-stripped markdown."""

    text = strip_html_comments(_as_text(markdown)).replace("\r\n", "\n").replace("\r", "\n")
    current: str | None = None
    for line in text.split("\n"):
        if line.startswith("## "):
            match = _H2_TOKEN_RE.match(line)
            current = match.group(1).lower() if match else None
        elif line.startswith("# "):
            current = None
        yield current, line


def _scan_ev_occurrences(markdown) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for section, line in _iter_lines_with_sections(markdown):
        for match in EV_TOKEN_RE.finditer(line):
            out.append((section, match.group(1)))
    return out


def _scan_malformed_ev(markdown) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for section, line in _iter_lines_with_sections(markdown):
        valid_spans = [(m.start(), m.end()) for m in EV_TOKEN_RE.finditer(line)]
        for match in _DANGLING_EV_RE.finditer(line):
            if any(s <= match.start() < e for s, e in valid_spans):
                continue
            out.append((section, line[match.start() : match.start() + 18].strip()))
    return out


def _scan_fig_occurrences(markdown) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for section, line in _iter_lines_with_sections(markdown):
        for match in FIG_PLACEHOLDER_RE.finditer(line):
            out.append((section, match.group(1).strip()))
    return out


def _scan_malformed_figs(markdown) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for section, line in _iter_lines_with_sections(markdown):
        spans = [(m.start(), m.end()) for m in FIG_PLACEHOLDER_RE.finditer(line)]
        pos = 0
        while True:
            idx = line.find("{{", pos)
            if idx < 0:
                break
            span = next(((s, e) for s, e in spans if s <= idx < e), None)
            if span is not None:
                pos = span[1]
                continue
            out.append((section, line[idx : idx + 24].strip()))
            pos = idx + 2
    return out


# ---------------------------------------------------------------------------
# check_citations (G-CIT-01)
# ---------------------------------------------------------------------------


def _valid_evidence_ids(evidence_doc) -> set[str]:
    ids: set[str] = set()
    if isinstance(evidence_doc, dict):
        items = evidence_doc.get("evidence_items")
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    evidence_id = item.get("evidence_id")
                    if isinstance(evidence_id, str) and evidence_id:
                        ids.add(evidence_id)
    return ids


def _valid_figure_ids(model_outputs) -> set[str]:
    ids: set[str] = set()
    if isinstance(model_outputs, dict):
        figures = model_outputs.get("figures")
        if isinstance(figures, list):
            for figure in figures:
                if isinstance(figure, dict):
                    figure_id = figure.get("figure_id")
                    if isinstance(figure_id, str) and figure_id:
                        ids.add(figure_id)
        target_price = model_outputs.get("target_price")
        if isinstance(target_price, dict):
            figure_id = target_price.get("figure_id")
            if isinstance(figure_id, str) and figure_id:
                ids.add(figure_id)
    return ids


def _coverage_required(config: dict, override) -> float:
    if override is not None:
        try:
            return float(override)
        except (TypeError, ValueError):
            pass
    policy = config.get("policy") if isinstance(config, dict) else None
    raw = policy.get("citation_coverage_required", 1.0) if isinstance(policy, dict) else 1.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 1.0


def check_citations(
    draft_zh: str,
    draft_en: str,
    evidence_doc: dict,
    model_outputs: dict,
    config: dict,
    coverage_required: float | None = None,
) -> list[dict]:
    """Run deterministic citation / target-price-binding checks on both drafts.

    Returns a list of findings; an empty list means the citation gate passes.
    """

    cfg = config if isinstance(config, dict) else {}
    findings: list[dict] = []

    valid_ev = _valid_evidence_ids(evidence_doc)
    valid_fig = _valid_figure_ids(model_outputs)
    required_cov = _coverage_required(cfg, coverage_required)

    tp_cfg = _target_price_config(cfg)
    tp_allowed = tp_cfg.get("allowed") is True
    tp_figure = _target_price_figure(cfg)
    tp_placeholder = "{{FIG:" + tp_figure + "}}"

    tp_present: dict[str, bool] = {}

    for lang, draft in (("zh", draft_zh), ("en", draft_en)):
        text = _as_text(draft)

        # --- evidence citations: unknown ids ---------------------------------
        for section, token in _scan_ev_occurrences(text):
            if token in valid_ev:
                continue
            findings.append(
                _finding(
                    "CIT_UNKNOWN_EVIDENCE",
                    "BLOCKER",
                    "citation",
                    lang,
                    _anchor(section),
                    f"Citation [{token}] does not resolve to any registered evidence item in draft.{lang}.md.",
                    "Replace it with a registered EV-xxxxxx id from evidence_doc or register the evidence item after verification.",
                    f"Every [EV-xxxxxx] token in draft.{lang}.md resolves to evidence_doc['evidence_items'].",
                )
            )

        # --- evidence citations: malformed / dangling markers ----------------
        for section, snippet in _scan_malformed_ev(text):
            findings.append(
                _finding(
                    "CIT_MALFORMED_EVIDENCE_MARKER",
                    "BLOCKER",
                    "citation",
                    lang,
                    _anchor(section),
                    f"Dangling or malformed evidence citation marker near '{snippet}' in draft.{lang}.md.",
                    "Replace the malformed marker with a complete registered [EV-xxxxxx] token or remove it.",
                    f"No leftover '[EV-' marker that is not a valid [EV-xxxxxx] token remains in draft.{lang}.md.",
                )
            )

        # --- figure placeholders: unknown ids --------------------------------
        for section, figure_id in _scan_fig_occurrences(text):
            if figure_id in valid_fig:
                continue
            findings.append(
                _finding(
                    "CIT_UNKNOWN_FIGURE",
                    "BLOCKER",
                    "citation",
                    lang,
                    _anchor(section),
                    f"Figure placeholder {{{{FIG:{figure_id}}}}} does not resolve to any registered figure in draft.{lang}.md.",
                    "Use a figure_id registered in model_outputs['figures'] / model_outputs['target_price'] or remove the placeholder.",
                    f"Every {{{{FIG:<id>}}}} placeholder in draft.{lang}.md resolves to the figure registry.",
                )
            )

        # --- figure placeholders: malformed / unresolved ---------------------
        for section, snippet in _scan_malformed_figs(text):
            findings.append(
                _finding(
                    "CIT_MALFORMED_FIGURE_PLACEHOLDER",
                    "BLOCKER",
                    "citation",
                    lang,
                    _anchor(section),
                    f"Unresolved placeholder near '{snippet}' in draft.{lang}.md is not a valid {{{{FIG:<id>}}}} placeholder.",
                    "Replace the leftover '{{' fragment with a valid registered {{FIG:<id>}} placeholder or remove it.",
                    f"No leftover '{{{{' fragment outside a valid {{{{FIG:<id>}}}} placeholder remains in draft.{lang}.md.",
                )
            )

        # --- citation coverage ------------------------------------------------
        coverage = citation_coverage(text, cfg)
        if coverage["units_total"] > 0 and coverage["coverage"] + _COVERAGE_EPS < required_cov:
            for key in SECTION_KEYS:
                info = coverage["per_section"].get(key)
                if not info or info["total"] <= 0 or info["covered"] > 0:
                    continue
                findings.append(
                    _finding(
                        "CIT_SECTION_UNCOVERED",
                        "MAJOR",
                        "citation",
                        lang,
                        f"§{key}",
                        f"Section '{key}' has {info['total']} citation unit(s) but none carries a valid [EV-xxxxxx] citation.",
                        f"Attach registered [EV-xxxxxx] citations to the factual sentences in section '{key}' or remove/rewrite uncited claims.",
                        f"Section '{key}' in draft.{lang}.md reaches the required citation coverage ({required_cov}).",
                    )
                )
            for item in coverage["uncovered"]:
                section_key = item["section"]
                excerpt = item["excerpt"]
                findings.append(
                    _finding(
                        "CIT_UNIT_UNCOVERED",
                        "MAJOR",
                        "citation",
                        lang,
                        f"§{section_key}",
                        f"Uncited unit in section '{section_key}': \"{excerpt}\"",
                        "Attach at least one supporting registered [EV-xxxxxx] citation to this sentence, or rewrite/remove the uncited claim.",
                        f"Every factual unit has a registered [EV-xxxxxx] citation and overall coverage is >= {required_cov}.",
                    )
                )

        # --- target price binding --------------------------------------------
        parsed = parse_sections(text)
        sections = parsed.get("sections", {})
        val_body = sections.get("valuation") if isinstance(sections, dict) else None
        val_clean = strip_html_comments(val_body) if isinstance(val_body, str) else ""
        present = tp_placeholder in val_clean
        tp_present[lang] = present

        if tp_allowed and not present:
            findings.append(
                _finding(
                    "CIT_TARGET_PRICE_UNBOUND",
                    "BLOCKER",
                    "target_price",
                    lang,
                    "§valuation",
                    f"The valuation section of draft.{lang}.md does not bind the required target price placeholder {tp_placeholder}.",
                    f"Insert {tp_placeholder} inside the valuation section next to the approved illustrative label.",
                    f"Section 'valuation' in draft.{lang}.md contains {tp_placeholder}.",
                )
            )

    # --- bilingual placeholder consistency -----------------------------------
    if tp_present.get("zh", False) != tp_present.get("en", False):
        findings.append(
            _finding(
                "CIT_BILINGUAL_TARGET_PRICE_MISMATCH",
                "BLOCKER",
                "bilingual",
                "both",
                "§valuation",
                (
                    f"Target price placeholder {tp_placeholder} presence in 'valuation' differs between zh "
                    f"({tp_present.get('zh', False)}) and en ({tp_present.get('en', False)})."
                ),
                f"Bind {tp_placeholder} in the valuation sections of both drafts, or remove it from both.",
                f"Both draft.zh.md and draft.en.md either bind {tp_placeholder} in 'valuation' or neither does.",
            )
        )

    return findings
