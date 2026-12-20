"""Light-weight Markdown section parsing shared by citation/compliance/report tools.

Report drafts use fixed level-2 headings whose first token is the canonical
section key, optionally followed by a human readable title, e.g.::

    ## summary 摘要
    ## valuation Valuation & Target Price
    ## appendix 附录

Only ``##`` (H2) headings start or end a top-level section.  ``###`` and deeper
sub-headings stay inside the current section body.  A leading ``#`` title line
ends the current section as well.
"""

from __future__ import annotations

import re

#: Canonical required sections (order fixed by config / writing rubric).
SECTION_KEYS = [
    "summary",
    "business",
    "industry",
    "financials",
    "valuation",
    "risks",
    "appendix",
]

#: Sections that must never appear in a delivered memo.
FORBIDDEN_SECTION_KEYS = ["catalysts"]

KNOWN_SECTION_KEYS = SECTION_KEYS + FORBIDDEN_SECTION_KEYS

_H1_RE = re.compile(r"^#\s+.*$")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\b(.*)$")


def parse_sections(markdown: str) -> dict:
    """Parse top-level sections from a Markdown draft.

    Returns a dict with:

    - ``sections``: ``{key: body}`` for the first occurrence of each known
      section key (including ``catalysts`` so gates can flag it);
    - ``order``: section keys in document order (one entry per occurrence);
    - ``duplicates``: known keys that occurred more than once;
    - ``unknown``: unknown H2 keys / non-canonical H2 titles;
    - ``occurrences``: list of ``{"key", "title", "body", "raw"}``.
    """

    text = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    occurrences: list[dict] = []
    current: dict | None = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal current, buf
        if current is not None:
            occurrences.append(
                {
                    "key": current["key"],
                    "title": current["title"],
                    "raw": current["raw"],
                    "body": "\n".join(buf).strip(),
                }
            )
        current = None
        buf = []

    for line in lines:
        if line.startswith("## "):
            flush()
            m = _H2_RE.match(line)
            raw = (m.group(1) if m else "").strip()
            km = _KEY_RE.match(raw)
            if km:
                token = km.group(1).lower()
                rest = km.group(2).strip(" \t-—–:：")
                current = {"key": token, "title": rest, "raw": raw}
            else:
                current = {"key": None, "title": raw, "raw": raw}
        elif _H1_RE.match(line):
            flush()
        elif current is not None:
            buf.append(line)
    flush()

    sections: dict[str, str] = {}
    order: list[str] = []
    duplicates: list[str] = []
    unknown: list[str] = []

    for occ in occurrences:
        key = occ["key"]
        if key is None:
            unknown.append(occ["raw"])
            continue
        if key not in KNOWN_SECTION_KEYS:
            unknown.append(key)
            continue
        order.append(key)
        if key in sections:
            duplicates.append(key)
        else:
            sections[key] = occ["body"]

    return {
        "sections": sections,
        "order": order,
        "duplicates": duplicates,
        "unknown": unknown,
        "occurrences": occurrences,
    }


def title_for(key: str, lang: str) -> str:
    """Default localized display title for a canonical section key."""

    titles = {
        "zh": {
            "summary": "摘要",
            "business": "商业模式与产品",
            "industry": "行业与竞争",
            "financials": "财务分析",
            "valuation": "估值与目标价",
            "risks": "风险与反方观点",
            "appendix": "附录",
            "catalysts": "催化剂",
        },
        "en": {
            "summary": "Summary",
            "business": "Business & Products",
            "industry": "Industry & Competition",
            "financials": "Financial Analysis",
            "valuation": "Valuation & Target Price",
            "risks": "Risks & Counterarguments",
            "appendix": "Appendix",
            "catalysts": "Catalysts",
        },
    }
    return titles.get(lang, titles["en"]).get(key, key)
