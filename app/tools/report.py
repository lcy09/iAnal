"""Deterministic bilingual (zh / en) HTML report renderer for iAnal.

Public API
----------
``render_markdown_body(markdown, *, lang, figures_by_id, evidence_index=None)``
    Convert a Markdown draft (fixed 7-section memo template) into an HTML body
    fragment (no ``<html>`` / ``<head>``).  Source HTML is always escaped;
    figure placeholders ``{{FIG:ID}}`` and inline citations ``[EV-xxxxxx]``
    are resolved against the supplied registry / rendered as citation anchors.
    When an ``evidence_index`` is supplied, a localized, auto-generated
    evidence index section is appended after the draft body so that every
    ``href="#ev-xxxxxx"`` citation has a matching ``<li id="ev-xxxxxx">``
    target.

``render_memo_html(markdown, *, lang, meta, figures_by_id, evidence_index=None, config=None)``
    Wrap the rendered body in a complete standalone HTML5 document with an
    inline print-friendly stylesheet, memo header / badges / disclaimer and
    footer disclaimer.  Output contains no scripts and no unresolved
    ``{{FIG:...}}`` placeholders.

Design notes
------------
* Only Python's standard library is used.
* Block parsing is deliberately small and deterministic (H1/H2/H3, fenced
  code, paragraphs, unordered/ordered lists, blockquotes, GFM pipe tables,
  simple thematic breaks); it is not a general Markdown implementation.
* Every piece of source or caller-provided text is escaped with
  ``html.escape(..., quote=False)`` (attributes use ``quote=True``) before
  being emitted.  Generated HTML (figure spans, citation anchors, inline code)
  is protected with internal sentinels so it is never double-escaped or
  reformatted by later inline passes.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from app.tools.docparse import title_for

__all__ = ["render_markdown_body", "render_memo_html"]

# ---------------------------------------------------------------------------
# Localized static strings
# ---------------------------------------------------------------------------

_DOC_TITLE = {"zh": "iAnal 研究备忘录", "en": "iAnal Research Memo"}
_MEMO_HEADING = {
    "zh": "证据锚定公司研究备忘录",
    "en": "Evidence-Anchored Company Research Memo",
}
_DISCLOSURE = {
    "zh": "课程演示 · 不构成投资建议",
    "en": "Course demo · Not investment advice",
}
_LANG_BADGE = {"zh": "中文（zh-CN）", "en": "English (en)"}
_EVIDENCE_INDEX_TITLE = {
    "zh": "证据索引（自动生成）",
    "en": "Evidence Index (auto-generated)",
}
_SOURCE_LINK_TEXT = {"zh": "来源链接", "en": "Source link"}
_STATIC_MODE_BADGE = "STATIC 回放，非实时"

# ---------------------------------------------------------------------------
# Inline markup patterns
# ---------------------------------------------------------------------------

#: One combined scanner for protected inline constructs (scanned left-to-right).
#: Citations are matched case-insensitively (inline flag group) so a lowercase
#: ``[ev-000001]`` is still normalised to the canonical uppercase evidence id;
#: figure placeholders stay strict (``{{FIG:...}}``).
_INLINE_TOKEN_RE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\{\{(?P<fig_kw>FIG):(?P<fig_id>[A-Za-z0-9_.-]+)\}\}"
    r"|\[(?P<cit>(?i:EV-)[A-Za-z0-9_-]+)\]",
)

#: Sentinels used to protect generated HTML from escaping / inline formatting.
_SENTINEL_RE = re.compile(r"\x00(\d+)\x00")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)

#: Leftover / malformed template tokens that must never reach the output.
_LEFTOVER_FIG_RE = re.compile(r"\{\{\s*FIG(?![A-Za-z0-9])", re.IGNORECASE)
_LEFTOVER_CIT_RE = re.compile(r"\[EV-", re.IGNORECASE)
_EV_DISPLAY_RE = re.compile(r"^EV-(\d+)$", re.IGNORECASE)
_BRACKET_EV_RE = re.compile(r"\[(EV-\d+)\]", re.IGNORECASE)


def format_evidence_display(ev_id: Any) -> str:
    """Return the compact human-readable evidence label (``EV-000001`` -> ``EV-001``).

    Internal identifiers, anchors and ``data-evidence-id`` attributes keep the canonical
    ``EV-000001`` form so citations, evidence matching and schemas stay unchanged; only the
    visible label uses at most three digits (no redundant leading zeros).
    """

    text = str(ev_id or "").strip()
    match = _EV_DISPLAY_RE.match(text)
    if not match:
        return text
    number = int(match.group(1))
    return f"EV-{number:03d}" if number <= 999 else f"EV-{number}"


def display_evidence_labels_html(html_text: str) -> str:
    """Shorten visible ``[EV-000001]`` citation labels in already-rendered memo HTML.

    Only bracketed display text is changed (e.g. citation anchors and the evidence index);
    anchors, ``data-evidence-id`` attributes, JSON data and delivered files are untouched.
    """

    if not isinstance(html_text, str):
        return ""
    return _BRACKET_EV_RE.sub(lambda m: "[" + format_evidence_display(m.group(1)) + "]", html_text)

# ---------------------------------------------------------------------------
# Block markup patterns
# ---------------------------------------------------------------------------

_COMMENT_RE = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^[ \t]{0,3}(#{1,6})[ \t]+(.*)$")
_CLOSING_HASHES_RE = re.compile(r"[ \t]+#+[ \t]*$")
_BQ_RE = re.compile(r"^[ \t]{0,3}>[ \t]?(.*)$")
_UL_RE = re.compile(r"^[ \t]{0,3}[-*+][ \t]+(.*)$")
_OL_RE = re.compile(r"^[ \t]{0,3}\d+[.)][ \t]+(.*)$")
_SECTION_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\b(.*)$")
_SECTION_TITLE_TRIM = " \t-—–:："
_TABLE_SEP_CELL_RE = re.compile(r"^:?-+:?$")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _normalize_lang(lang: Any) -> str:
    """Return ``"zh"`` or ``"en"``; raise ``ValueError`` otherwise."""

    if not isinstance(lang, str):
        raise ValueError(f"unsupported language: {lang!r}")
    key = lang.strip().lower().replace("_", "-")
    if key == "zh" or key.startswith("zh-"):
        return "zh"
    if key == "en" or key.startswith("en-"):
        return "en"
    raise ValueError(f"unsupported language: {lang!r}")


def _escape_multiline(text: str) -> str:
    """Escape text for HTML and keep line breaks as ``<br>``."""

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return html.escape(normalized, quote=False).replace("\n", "<br>")


def _meta_text(value: Any) -> str:
    """Coerce a whitelisted metadata scalar to a stripped string."""

    if value is None or isinstance(value, (Mapping, list, tuple, set, bool)):
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value.strip()
    return ""


def _normalize_figures(figures_by_id: Any) -> dict[str, dict[str, Any]]:
    """Normalise the figure registry into ``{figure_id: figure_dict}``.

    Accepts either a mapping ``figure_id -> figure`` (or a registry object
    containing ``"figures": [...]``) or a list of figure dicts.  Values that
    are plain strings are tolerated as ``display`` text.
    """

    out: dict[str, dict[str, Any]] = {}

    def add(item: Any, fallback_id: Any = None) -> None:
        if isinstance(item, Mapping):
            fig = dict(item)
            fid = fig.get("figure_id")
            if fid is None or str(fid).strip() == "":
                fid = fallback_id
            if fid is None or str(fid).strip() == "":
                return
            fid_s = str(fid).strip()
            out[fid_s] = fig
            if fallback_id is not None and str(fallback_id).strip():
                out.setdefault(str(fallback_id).strip(), fig)
        elif fallback_id is not None and isinstance(item, (str, int, float)):
            fb = str(fallback_id).strip()
            if fb:
                out[fb] = {"figure_id": fb, "display": str(item)}

    if isinstance(figures_by_id, Mapping):
        nested = figures_by_id.get("figures")
        if isinstance(nested, (list, tuple)):
            for item in nested:
                add(item)
        for key, val in figures_by_id.items():
            if key == "figures" and isinstance(val, (list, tuple)):
                continue
            add(val, key)
    elif isinstance(figures_by_id, (list, tuple)):
        for item in figures_by_id:
            add(item)
    return out


def _figure_display(fig: Mapping[str, Any]) -> str:
    """Return the display string for a figure (fallback: value + unit)."""

    display = fig.get("display")
    if display is None or (isinstance(display, str) and display.strip() == ""):
        value = fig.get("value")
        if value is None:
            return ""
        unit = fig.get("unit")
        if unit is None or str(unit) == "":
            return str(value)
        return f"{value}{unit}"
    return str(display)


def _safe_http_url(value: Any) -> str | None:
    """Return a trimmed http(s) URL, or ``None`` when unsafe / invalid."""

    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    if not parts.netloc:
        return None
    return url


def _locator_text(locator: Any) -> str:
    """Render a locator as a string (dict -> compact JSON)."""

    if isinstance(locator, str):
        return locator
    try:
        return json.dumps(locator, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return str(locator)


# ---------------------------------------------------------------------------
# Inline rendering
# ---------------------------------------------------------------------------


def _render_inline(
    text: str,
    *,
    lang: str,
    figures: Mapping[str, Mapping[str, Any]],
) -> str:
    """Render inline Markdown (bold, code, figures, citations) safely.

    Protected constructs are first replaced by sentinels; the remaining plain
    text is HTML-escaped, bold markers are converted, and the generated HTML
    tokens are restored afterwards so they are never escaped or reformatted.
    """

    del lang  # reserved for future language-specific inline behaviour
    source = (text or "").replace("\x00", "")

    tokens: list[str] = []
    plain_parts: list[str] = []
    pos = 0

    for match in _INLINE_TOKEN_RE.finditer(source):
        plain_parts.append(source[pos:match.start()])
        code_text = match.group("code")
        fig_id = match.group("fig_id")
        cit = match.group("cit")

        if code_text is not None:
            if _LEFTOVER_FIG_RE.search(code_text):
                raise ValueError(
                    f"figure placeholder is not allowed inside inline code: {code_text!r}"
                )
            tokens.append("<code>" + html.escape(code_text, quote=False) + "</code>")
        elif fig_id is not None:
            fig = figures.get(fig_id)
            if fig is None:
                raise ValueError(f"unknown figure: {fig_id}")
            display = _figure_display(fig).replace("\x00", "")
            tokens.append(
                '<span class="figure" data-figure-id="'
                + html.escape(fig_id, quote=True)
                + '">'
                + html.escape(display, quote=False)
                + "</span>"
            )
        else:
            cit_norm = cit.upper()
            anchor = cit_norm.lower()
            display_ev = format_evidence_display(cit_norm)
            tokens.append(
                '<a class="citation" href="#'
                + html.escape(anchor, quote=True)
                + '" data-evidence-id="'
                + html.escape(cit_norm, quote=True)
                + '">['
                + html.escape(display_ev, quote=False)
                + "]</a>"
            )

        plain_parts.append(f"\x00{len(tokens) - 1}\x00")
        pos = match.end()

    plain_parts.append(source[pos:])
    plain = "".join(plain_parts)

    leftover_fig = _LEFTOVER_FIG_RE.search(plain)
    if leftover_fig:
        snippet = plain[leftover_fig.start():leftover_fig.start() + 48]
        raise ValueError(f"unresolved figure placeholder: {snippet!r}")
    leftover_cit = _LEFTOVER_CIT_RE.search(plain)
    if leftover_cit:
        snippet = plain[leftover_cit.start():leftover_cit.start() + 48]
        raise ValueError(f"unresolved citation token: {snippet!r}")

    escaped = html.escape(plain, quote=False)
    formatted = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    if tokens:
        formatted = _SENTINEL_RE.sub(lambda m: tokens[int(m.group(1))], formatted)
    return formatted


# ---------------------------------------------------------------------------
# Block helpers
# ---------------------------------------------------------------------------


def _is_hr(line: str) -> bool:
    """True for a simple thematic break (``---``, ``***``, ``___``)."""

    s = line.strip()
    if len(s) < 3 or s[0] not in "-*_":
        return False
    mark = s[0]
    if s.count(mark) < 3:
        return False
    return all(ch == mark or ch in " \t" for ch in s)


def _split_table_row(line: str) -> list[str]:
    """Split a GFM pipe-table row on unescaped ``|`` characters."""

    s = line.strip()
    if not s:
        return []
    raw_cells = re.split(r"(?<!\\)\|", s)
    if raw_cells and raw_cells[0] == "" and s.startswith("|"):
        raw_cells = raw_cells[1:]
    if raw_cells and raw_cells[-1] == "" and re.search(r"(?<!\\)\|\s*$", s):
        raw_cells = raw_cells[:-1]
    return [cell.replace("\\|", "|").strip() for cell in raw_cells]


def _is_table_separator(line: str) -> bool:
    """True when *line* is a GFM table delimiter row (``|---|:---:|---:|``)."""

    s = line.strip()
    if "|" not in s or "-" not in s:
        return False
    cells = _split_table_row(s)
    if not cells:
        return False
    return all(bool(_TABLE_SEP_CELL_RE.match(cell)) for cell in cells)


def _looks_like_table_start(lines: list[str], idx: int) -> bool:
    if idx + 1 >= len(lines):
        return False
    header_line = lines[idx]
    sep_line = lines[idx + 1]
    if "|" not in header_line or "|" not in sep_line:
        return False
    if not _is_table_separator(sep_line):
        return False
    header_cells = _split_table_row(header_line)
    sep_cells = _split_table_row(sep_line)
    return bool(header_cells) and len(header_cells) == len(sep_cells)


def _starts_block(lines: list[str], idx: int) -> bool:
    """True when ``lines[idx]`` begins a non-paragraph block."""

    line = lines[idx]
    if not line.strip():
        return True
    if _FENCE_OPEN_RE.match(line):
        return True
    if _HEADING_RE.match(line):
        return True
    if _is_hr(line):
        return True
    if _BQ_RE.match(line):
        return True
    if _UL_RE.match(line) or _OL_RE.match(line):
        return True
    if _looks_like_table_start(lines, idx):
        return True
    return False


def _render_table(
    header_cells: list[str],
    rows: list[list[str]],
    *,
    inline: Any,
) -> str:
    ncols = len(header_cells)

    head_html = (
        "<thead><tr>"
        + "".join(f"<th>{inline(text)}</th>" for text in header_cells)
        + "</tr></thead>"
    )

    body_rows: list[str] = []
    for row in rows:
        padded = list(row[:ncols]) + [""] * max(0, ncols - len(row))
        body_rows.append(
            "<tr>" + "".join(f"<td>{inline(text)}</td>" for text in padded) + "</tr>"
        )
    return (
        '<table class="figure-table">'
        + head_html
        + "<tbody>"
        + "".join(body_rows)
        + "</tbody></table>"
    )


def _render_evidence_index(evidence_index: Any, *, lang: str) -> str:
    """Render the localized, auto-generated evidence index section."""

    items: list[Any]
    if isinstance(evidence_index, Mapping):
        raw_items = evidence_index.get("evidence_items")
        if raw_items is None:
            raw_items = evidence_index.get("items")
        if isinstance(raw_items, Mapping):
            items = [raw_items]
        elif isinstance(raw_items, (list, tuple)):
            items = list(raw_items)
        else:
            items = []
    elif isinstance(evidence_index, (list, tuple)):
        items = list(evidence_index)
    else:
        items = []

    title = html.escape(_EVIDENCE_INDEX_TITLE[lang], quote=False)
    parts: list[str] = [
        '<section class="evidence-index" id="evidence-index">'
        f"<h2>{title}</h2>"
        "<ol>"
    ]

    for idx, raw_item in enumerate(items, start=1):
        if isinstance(raw_item, Mapping):
            item: Mapping[str, Any] = raw_item
        else:
            item = {"quote": "" if raw_item is None else str(raw_item)}

        ev_raw = item.get("evidence_id")
        ev_id = str(ev_raw).strip() if ev_raw is not None else ""
        anchor = ev_id.lower() if ev_id else f"ev-item-{idx}"
        ev_text = ev_id if ev_id else f"missing-evidence-id-{idx}"
        ev_display = format_evidence_display(ev_text)

        li: list[str] = [
            f'<li id="{html.escape(anchor, quote=True)}">',
            "<strong>[" + html.escape(ev_display, quote=False) + "]</strong>",
        ]

        quote_raw = item.get("quote")
        if quote_raw is not None and str(quote_raw) != "":
            li.append(
                ' <span class="evidence-quote">'
                + html.escape(str(quote_raw), quote=False)
                + "</span>"
            )

        meta_bits: list[str] = []
        source_id = item.get("source_id")
        if source_id is not None and str(source_id).strip() != "":
            meta_bits.append(html.escape(str(source_id).strip(), quote=False))
        locator = item.get("locator")
        if locator is not None and locator != "":
            locator_str = _locator_text(locator)
            if locator_str != "":
                meta_bits.append(html.escape(locator_str, quote=False))
        available_at = item.get("available_at")
        if available_at is not None and str(available_at).strip() != "":
            meta_bits.append(html.escape(str(available_at).strip(), quote=False))

        if meta_bits:
            li.append(' <span class="evidence-meta">' + " · ".join(meta_bits) + "</span>")

        url = _safe_http_url(item.get("source_url"))
        if url is not None:
            li.append(
                ' <a class="evidence-source" href="'
                + html.escape(url, quote=True)
                + '" rel="noopener noreferrer">'
                + html.escape(_SOURCE_LINK_TEXT[lang], quote=False)
                + "</a>"
            )

        li.append("</li>")
        parts.append("".join(li))

    parts.append("</ol></section>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Public: Markdown body renderer
# ---------------------------------------------------------------------------


def render_markdown_body(
    markdown: str,
    *,
    lang: str,
    figures_by_id: dict,
    evidence_index: dict | None = None,
) -> str:
    """Render a Markdown draft into a safe HTML body fragment.

    ``lang`` must be ``"zh"`` or ``"en"`` (common variants such as ``"zh-CN"``
    are normalised).  ``figures_by_id`` may be a ``{figure_id: figure}`` dict
    or a list of figure dicts.  Unknown ``{{FIG:ID}}`` placeholders raise
    ``ValueError("unknown figure: ID")``; malformed placeholders and leftover
    citation tokens also raise ``ValueError``.
    """

    norm_lang = _normalize_lang(lang)
    figures = _normalize_figures(figures_by_id)

    text = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("\ufeff"):
        text = text[1:]
    text = _COMMENT_RE.sub("", text)
    lines = text.split("\n")

    parts: list[str] = []
    section_open = False

    def inline(value: str) -> str:
        return _render_inline(value, lang=norm_lang, figures=figures)

    def close_section() -> None:
        nonlocal section_open
        if section_open:
            parts.append("</section>")
            section_open = False

    i = 0
    fallback_sections = 0

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # ---- fenced code block ------------------------------------------
        fence_match = _FENCE_OPEN_RE.match(line)
        if fence_match:
            fence = fence_match.group(1)
            fence_char = fence[0]
            fence_len = len(fence)
            code_lines: list[str] = []
            i += 1
            while i < len(lines):
                candidate = lines[i].strip()
                if (
                    len(candidate) >= fence_len
                    and set(candidate) == {fence_char}
                ):
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            code_text = "\n".join(code_lines)
            if _LEFTOVER_FIG_RE.search(code_text):
                raise ValueError(
                    "unresolved figure placeholder inside fenced code block"
                )
            parts.append(
                "<pre><code>" + html.escape(code_text, quote=False) + "</code></pre>"
            )
            continue

        # ---- headings ---------------------------------------------------
        heading_match = _HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match.group(1))
            heading_text = _CLOSING_HASHES_RE.sub("", heading_match.group(2)).strip()
            if level == 1:
                close_section()
                parts.append("<h1>" + inline(heading_text) + "</h1>")
            elif level == 2:
                close_section()
                key_match = _SECTION_KEY_RE.match(heading_text)
                if key_match:
                    key = key_match.group(1).lower()
                    title = (
                        key_match.group(2).strip(_SECTION_TITLE_TRIM)
                        or title_for(key, norm_lang)
                    )
                    section_id = key
                else:
                    fallback_sections += 1
                    section_id = f"section-{fallback_sections}"
                    title = heading_text
                parts.append(
                    '<section class="memo-section" id="'
                    + html.escape(section_id, quote=True)
                    + '"><h2>'
                    + inline(title)
                    + "</h2>"
                )
                section_open = True
            else:
                tag = f"h{level}"
                parts.append(f"<{tag}>" + inline(heading_text) + f"</{tag}>")
            i += 1
            continue

        # ---- thematic break ---------------------------------------------
        if _is_hr(line):
            parts.append("<hr>")
            i += 1
            continue

        # ---- GFM pipe table ---------------------------------------------
        if _looks_like_table_start(lines, i):
            header_cells = _split_table_row(line)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines):
                row_line = lines[i]
                if not row_line.strip() or "|" not in row_line:
                    break
                if _HEADING_RE.match(row_line) or _FENCE_OPEN_RE.match(row_line):
                    break
                if (
                    _BQ_RE.match(row_line)
                    or _UL_RE.match(row_line)
                    or _OL_RE.match(row_line)
                    or _is_hr(row_line)
                ):
                    break
                rows.append(_split_table_row(row_line))
                i += 1
            parts.append(_render_table(header_cells, rows, inline=inline))
            continue

        # ---- blockquote -------------------------------------------------
        if _BQ_RE.match(line):
            quote_lines: list[str] = []
            while i < len(lines):
                quote_match = _BQ_RE.match(lines[i])
                if not quote_match:
                    break
                quote_lines.append(quote_match.group(1))
                i += 1
            parts.append(
                "<blockquote><p>"
                + inline(" ".join(quote_lines).strip())
                + "</p></blockquote>"
            )
            continue

        # ---- unordered list ---------------------------------------------
        if _UL_RE.match(line):
            items: list[str] = []
            while i < len(lines):
                item_match = _UL_RE.match(lines[i])
                if not item_match:
                    break
                items.append(item_match.group(1))
                i += 1
            parts.append(
                "<ul>"
                + "".join("<li>" + inline(item) + "</li>" for item in items)
                + "</ul>"
            )
            continue

        # ---- ordered list -----------------------------------------------
        if _OL_RE.match(line):
            items = []
            while i < len(lines):
                item_match = _OL_RE.match(lines[i])
                if not item_match:
                    break
                items.append(item_match.group(1))
                i += 1
            parts.append(
                "<ol>"
                + "".join("<li>" + inline(item) + "</li>" for item in items)
                + "</ol>"
            )
            continue

        # ---- paragraph --------------------------------------------------
        para_lines: list[str] = [line.strip()]
        i += 1
        while i < len(lines) and not _starts_block(lines, i):
            para_lines.append(lines[i].strip())
            i += 1
        parts.append("<p>" + inline(" ".join(para_lines)) + "</p>")

    close_section()

    if evidence_index is not None and evidence_index is not False:
        parts.append(_render_evidence_index(evidence_index, lang=norm_lang))

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Public: complete memo document renderer
# ---------------------------------------------------------------------------


def _mode_badge(mode: Any) -> tuple[str, str] | None:
    """Return ``(badge_text, css_slug)`` for a run mode, or ``None``."""

    if mode is None:
        return None
    text = str(mode).strip()
    if not text:
        return None
    upper = text.upper().replace("_", "-")
    if upper == "LIVE":
        return "LIVE", "live"
    if upper in {"RECORDED-REFERENCE", "RECORDED", "RECORDEDREFERENCE"}:
        return "RECORDED-REFERENCE", "recorded-reference"
    if upper == "STATIC":
        return _STATIC_MODE_BADGE, "static"
    slug = re.sub(r"[^a-z0-9-]+", "-", upper.lower()).strip("-") or "other"
    return text, slug


def _config_disclaimer(config: Any, lang: str) -> str:
    if not isinstance(config, Mapping):
        return ""
    disclaimers = config.get("disclaimers")
    if not isinstance(disclaimers, Mapping):
        return ""
    raw = disclaimers.get(lang)
    if raw is None:
        raw = disclaimers.get("zh-CN" if lang == "zh" else "en")
    return raw.strip() if isinstance(raw, str) else ""


def render_memo_html(
    markdown: str,
    *,
    lang: str,
    meta: dict,
    figures_by_id: dict,
    evidence_index: dict | None = None,
    config: dict | None = None,
) -> str:
    """Render a complete standalone HTML5 bilingual memo document.

    Only whitelisted metadata fields are read from ``meta``: ``project``,
    ``company_name`` (or ``company``), ``ticker``, ``as_of``, ``mode``,
    ``round``, ``status`` and ``disclaimer``.  Any other keys are ignored, so
    secrets or filesystem paths accidentally attached to ``meta`` never reach
    the document.
    """

    norm_lang = _normalize_lang(lang)
    meta_map: Mapping[str, Any] = meta if isinstance(meta, Mapping) else {}
    figures = _normalize_figures(figures_by_id)

    body = render_markdown_body(
        markdown,
        lang=norm_lang,
        figures_by_id=figures,
        evidence_index=evidence_index,
    )

    project = _meta_text(meta_map.get("project"))
    company = _meta_text(meta_map.get("company_name")) or _meta_text(
        meta_map.get("company")
    )
    ticker = _meta_text(meta_map.get("ticker"))
    as_of = _meta_text(meta_map.get("as_of"))
    round_text = _meta_text(meta_map.get("round"))
    status = _meta_text(meta_map.get("status"))
    meta_disclaimer = _meta_text(meta_map.get("disclaimer"))
    config_disclaimer = _config_disclaimer(config, norm_lang)

    esc = lambda value: html.escape(value, quote=False)  # noqa: E731

    # ---- document title ------------------------------------------------
    title_parts: list[str] = [_DOC_TITLE[norm_lang]]
    if company and ticker:
        title_parts.append(f"{company} ({ticker})")
    elif company:
        title_parts.append(company)
    elif ticker:
        title_parts.append(ticker)
    if as_of:
        title_parts.append(f"as_of {as_of}")
    document_title = " — ".join(title_parts)

    # ---- header --------------------------------------------------------
    header: list[str] = ['<header class="memo-header">']
    if project:
        project_line = f"项目：{project}" if norm_lang == "zh" else f"Project: {project}"
        header.append(f'<div class="memo-project">{esc(project_line)}</div>')
    header.append(f'<h1 class="memo-title">{esc(_MEMO_HEADING[norm_lang])}</h1>')

    subtitle_bits: list[str] = [esc(part) for part in (company, ticker) if part]
    if as_of:
        subtitle_bits.append(f"as_of={esc(as_of)}")
    if subtitle_bits:
        header.append('<p class="memo-meta">' + " · ".join(subtitle_bits) + "</p>")

    badges: list[str] = [
        f'<span class="badge badge-language">{esc(_LANG_BADGE[norm_lang])}</span>',
        f'<span class="badge badge-disclosure">{esc(_DISCLOSURE[norm_lang])}</span>',
    ]
    mode_info = _mode_badge(meta_map.get("mode"))
    if mode_info is not None:
        mode_text, mode_slug = mode_info
        badges.append(
            f'<span class="badge badge-mode badge-mode-{mode_slug}">'
            f"{esc(mode_text)}</span>"
        )
    if round_text:
        round_label = f"第 {round_text} 轮" if norm_lang == "zh" else f"Round {round_text}"
        badges.append(f'<span class="badge badge-round">{esc(round_label)}</span>')
    if status:
        status_label = f"状态：{status}" if norm_lang == "zh" else f"Status: {status}"
        badges.append(f'<span class="badge badge-status">{esc(status_label)}</span>')
    header.append('<div class="badges">' + "".join(badges) + "</div>")

    header_disclaimer = meta_disclaimer or config_disclaimer
    if header_disclaimer:
        header.append(
            '<p class="header-disclaimer">'
            + _escape_multiline(header_disclaimer)
            + "</p>"
        )
    header.append("</header>")

    # ---- footer --------------------------------------------------------
    footer: list[str] = ['<footer class="memo-footer">']
    if config_disclaimer:
        footer.append(
            '<p class="disclaimer disclaimer-config">'
            + _escape_multiline(config_disclaimer)
            + "</p>"
        )
    if meta_disclaimer and meta_disclaimer != config_disclaimer:
        footer.append(
            '<p class="disclaimer disclaimer-meta">'
            + _escape_multiline(meta_disclaimer)
            + "</p>"
        )
    if not config_disclaimer and not meta_disclaimer:
        footer.append(
            '<p class="disclaimer disclaimer-fallback">'
            + esc(_DISCLOSURE[norm_lang])
            + "</p>"
        )
    footer.append("</footer>")

    html_lang = "zh-CN" if norm_lang == "zh" else "en"

    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{html_lang}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc(document_title)}</title>\n"
        "<style>\n"
        + _CSS
        + "\n</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="memo-page">\n'
        + "\n".join(header)
        + '\n<main class="memo-body">\n'
        + body
        + "\n</main>\n"
        + "\n".join(footer)
        + "\n</div>\n</body>\n</html>\n"
    )


# ---------------------------------------------------------------------------
# Inline print-friendly stylesheet (no external assets, no scripts)
# ---------------------------------------------------------------------------

_CSS = """\
:root {
  --ink: #1f2933;
  --muted: #5f6b7a;
  --line: #d9dee5;
  --soft: #f5f7fa;
  --accent: #0f4c81;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  padding: 32px 20px 48px;
  background: #eef1f5;
  color: var(--ink);
  font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Helvetica Neue", Arial, sans-serif;
  font-size: 15.5px;
  line-height: 1.72;
}
.memo-page {
  max-width: 960px;
  margin: 0 auto;
  padding: 40px 56px 44px;
  background: #ffffff;
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}
.memo-header {
  padding-bottom: 18px;
  margin-bottom: 28px;
  border-bottom: 2px solid var(--accent);
}
.memo-project {
  margin-bottom: 6px;
  font-size: 12.5px;
  letter-spacing: 0.04em;
  color: var(--muted);
  text-transform: uppercase;
}
.memo-title {
  margin: 0 0 8px;
  font-size: 27px;
  line-height: 1.3;
  color: #102a43;
}
.memo-meta {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 600;
  color: #334e68;
}
.badges {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.badge {
  display: inline-block;
  padding: 2px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--soft);
  color: #334e68;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.6;
}
.badge-disclosure {
  background: #fff4e5;
  border-color: #f0b429;
  color: #7c4a03;
}
.badge-mode {
  background: #e6f0fa;
  border-color: #9cc3e6;
  color: var(--accent);
}
.badge-mode-live {
  background: #e7f6ec;
  border-color: #8fd3a5;
  color: #166534;
}
.badge-mode-static,
.badge-mode-recorded-reference {
  background: #eef2f6;
  border-color: #b8c4d0;
  color: #334e68;
}
.badge-status {
  background: #f3e8ff;
  border-color: #c4a5e8;
  color: #553c9a;
}
.header-disclaimer {
  margin: 14px 0 0;
  padding: 10px 14px;
  background: var(--soft);
  border-left: 4px solid var(--accent);
  color: #334e68;
  font-size: 13.5px;
}
.memo-section { margin-top: 30px; }
h1, h2, h3, h4, h5, h6 { line-height: 1.35; color: #102a43; }
h2 {
  margin: 0 0 12px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--line);
  font-size: 21px;
}
h3 { margin: 20px 0 8px; font-size: 17px; }
p { margin: 10px 0; }
ul, ol { margin: 10px 0; padding-left: 24px; }
li { margin: 4px 0; }
blockquote {
  margin: 14px 0;
  padding: 8px 16px;
  background: var(--soft);
  border-left: 4px solid #9fb3c8;
  color: #486581;
}
blockquote p { margin: 0; }
hr { margin: 24px 0; border: 0; border-top: 1px solid var(--line); }
code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f0f4f8;
  font-family: Consolas, "SFMono-Regular", Menlo, monospace;
  font-size: 0.92em;
}
pre {
  margin: 14px 0;
  padding: 12px 14px;
  overflow-x: auto;
  background: #f0f4f8;
  border: 1px solid var(--line);
  border-radius: 6px;
}
pre code { padding: 0; background: transparent; }
table.figure-table {
  width: 100%;
  margin: 16px 0;
  border-collapse: collapse;
  font-size: 14px;
}
table.figure-table th,
table.figure-table td {
  padding: 7px 10px;
  border: 1px solid var(--line);
  text-align: left;
  vertical-align: top;
}
table.figure-table thead th {
  background: #eef2f6;
  color: #243b53;
  font-weight: 600;
}
table.figure-table tbody tr:nth-child(even) { background: #f8fafc; }
.figure {
  display: inline-block;
  padding: 0 5px;
  border-bottom: 1px dotted var(--accent);
  border-radius: 3px;
  background: #f0f7ff;
  color: var(--accent);
  font-weight: 600;
}
a.citation {
  color: #0b5cad;
  font-size: 0.86em;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  border-bottom: 1px dotted #0b5cad;
}
a.citation:hover { background: #e6f0fa; }
.evidence-index {
  margin-top: 40px;
  padding-top: 8px;
  border-top: 2px solid var(--line);
}
.evidence-index h2 { border-bottom: 0; }
.evidence-index li { margin: 8px 0; scroll-margin-top: 12px; }
.evidence-index li:target { background: #fff8e1; }
.evidence-quote { color: #243b53; }
.evidence-meta { color: var(--muted); font-size: 12.5px; }
a.evidence-source { margin-left: 6px; font-size: 12.5px; color: #0b5cad; }
.memo-footer {
  margin-top: 36px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 12.5px;
}
.memo-footer .disclaimer { margin: 6px 0; }
@media print {
  @page { margin: 16mm; }
  body {
    padding: 0;
    background: #ffffff;
    color: #000000;
    font-size: 11pt;
  }
  .memo-page {
    max-width: none;
    margin: 0;
    padding: 0;
    border: 0;
    border-radius: 0;
    box-shadow: none;
  }
  .badge { border-color: #666666; }
  a.citation, a.evidence-source { color: #000000; }
  h2, h3, h4 { break-after: avoid; page-break-after: avoid; }
  table.figure-table, blockquote, pre, .figure, tr {
    break-inside: avoid;
    page-break-inside: avoid;
  }
}
"""
