"""Deterministic compliance / prohibited-wording checks (``G-CMP-01``).

Standard library only.  Public API:

- ``RATING_WORDS_ZH`` / ``RATING_WORDS_EN``
- ``GUARANTEE_WORDS_ZH`` / ``GUARANTEE_WORDS_EN``
- ``PERSONALIZED_PATTERNS``
- ``find_prohibited_words(text, words, *, case_insensitive=False)``
- ``check_compliance(drafts, config, as_of)``

Findings are plain dicts shared with the other deterministic gates::

    {
        "code": "CMP_...",
        "severity": "BLOCKER" | "MAJOR",
        "category": "structure" | "compliance" | "wording" | "bilingual" | "target_price",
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

from app.tools.citations import strip_html_comments
from app.tools.docparse import FORBIDDEN_SECTION_KEYS, SECTION_KEYS, parse_sections

# ---------------------------------------------------------------------------
# Exported word lists / patterns (curated reference + config defaults)
# ---------------------------------------------------------------------------

RATING_WORDS_ZH = [
    "买入",
    "卖出",
    "增持",
    "减持",
    "强烈推荐",
    "推荐评级",
    "买入评级",
    "卖出评级",
    "增持评级",
    "减持评级",
    "跑赢行业",
    "跑输行业",
    "优于大市",
    "弱于大市",
    "建议买入",
    "建议卖出",
    "目标价意味着买入",
    "目标价意味着卖出",
]

RATING_WORDS_EN = [
    "buy rating",
    "sell rating",
    "hold rating",
    "strong buy",
    "strong sell",
    "overweight",
    "underweight",
    "outperform",
    "underperform",
    "market outperform",
    "market underperform",
    "recommend buying",
    "recommend selling",
    "buy/sell/hold recommendation",
]

GUARANTEE_WORDS_ZH = [
    "保证收益",
    "稳赚",
    "必涨",
    "必赚",
    "零风险",
    "无风险",
    "保本",
    "锁定收益",
    "稳赢",
    "翻倍",
    "必然上涨",
    "保证回报",
    "承诺收益",
    "稳赚不赔",
]

GUARANTEE_WORDS_EN = [
    "guaranteed return",
    "guaranteed returns",
    "risk-free",
    "sure win",
    "can't lose",
    "can’t lose",
    "cannot lose",
    "guaranteed profit",
    "sure thing",
    "will definitely rise",
    "double your money",
    "guaranteed gains",
]

#: Personalized / directive trading instructions.  Chinese patterns avoid
#: matching negated forms such as "不应该买入" or "不建议您重仓".
PERSONALIZED_PATTERNS = [
    re.compile(
        r"(?:你|您|投资者)(?:(?!不).){0,8}(?:应该|应当|应立即|可立即|建议)(?:(?!不).){0,8}"
        r"(?:买入|卖出|重仓|清仓|加仓|减仓)"
    ),
    re.compile(r"(?<!不)(?<!不要)(?:立即|赶紧|马上)(?:买入|卖出|清仓|重仓)"),
    re.compile(r"(?<!不)建议(?:您|你)?(?:重仓|清仓|全仓|满仓)"),
    re.compile(r"\byou should (?:buy|sell)\b", re.IGNORECASE),
    re.compile(r"\b(?:buy|sell) now\b", re.IGNORECASE),
    re.compile(r"\b(?:go|be) (?:long|short) (?:the )?(?:stock|shares)\b", re.IGNORECASE),
]

# ---------------------------------------------------------------------------
# Internal regexes / constants
# ---------------------------------------------------------------------------

_ZH_NEGATION_RE = re.compile(
    r"不提供|不构成|并非|不是|不做|不发布|禁止|不得|不含|不包含|未提供|不给予|不给出|没有|不作|不支持"
)
_EN_NEGATION_RE = re.compile(
    r"\b(?:not|no|never|without|does not|do not|is not|isn['’]t|not a|not an|not provide|"
    r"not providing|not offer|not offering|not recommend|not recommending|not rated)\b|\bnon-",
    re.IGNORECASE,
)

#: ``accumulate`` / ``reduce`` are only rating wording near a rating cue.
_CONTEXT_RATING_RE = re.compile(r"\b(?:accumulate|reduce)\b", re.IGNORECASE)
_CONTEXT_CUE_RE = re.compile(r"\b(?:ratings?|recommendations?|buy|sell)\b", re.IGNORECASE)

_CATALYST_EN_RE = re.compile(r"\bcatalysts?\b", re.IGNORECASE)
_CATALYST_ZH = "催化剂"

_SENTENCE_END_RE = re.compile(r"[。！？!?]+|\.(?=\s|$)")

_H2_KEY_RE = re.compile(r"^##\s+([A-Za-z_][A-Za-z0-9_-]*)")

_DEFAULT_TP_FIGURE = "FIG-TARGET-PRICE"
_DEFAULT_TP_LABELS = {
    "zh": "课程演示性模型输出，不构成投资建议",
    "en": "Illustrative model output for course demonstration only; not investment advice",
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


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


def _contains_cjk(text: str) -> bool:
    return any(
        "\u3400" <= ch <= "\u4dbf" or "\u4e00" <= ch <= "\u9fff" for ch in text
    )


def _dedupe(items) -> list:
    seen = set()
    out = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _clean_text(markdown) -> str:
    if isinstance(markdown, str):
        text = markdown
    elif markdown is None:
        text = ""
    else:
        text = str(markdown)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return strip_html_comments(text)


def _excerpt(text: str, start: int, end: int, width: int = 24) -> str:
    lo = max(0, start - width)
    hi = min(len(text), end + width)
    snippet = re.sub(r"\s+", " ", text[lo:hi]).strip()
    prefix = "…" if lo > 0 else ""
    suffix = "…" if hi < len(text) else ""
    return f"{prefix}{snippet}{suffix}"


def _find_all(text: str, needle: str) -> list[int]:
    if not needle:
        return []
    positions: list[int] = []
    pos = text.find(needle)
    while pos != -1:
        positions.append(pos)
        pos = text.find(needle, pos + 1)
    return positions


class _SectionLocator:
    """Map character offsets in cleaned markdown to the enclosing H2 key."""

    def __init__(self, cleaned: str) -> None:
        self._cleaned = cleaned
        self._offsets: list[int] = []
        self._keys: list[str | None] = []
        offset = 0
        for line in cleaned.split("\n"):
            if line.startswith("## "):
                match = _H2_KEY_RE.match(line)
                self._offsets.append(offset)
                self._keys.append(match.group(1).lower() if match else None)
            elif line.startswith("# "):
                self._offsets.append(offset)
                self._keys.append(None)
            offset += len(line) + 1

    def anchor_at(self, offset: int) -> str:
        key: str | None = None
        for boundary, section_key in zip(self._offsets, self._keys):
            if boundary > offset:
                break
            key = section_key
        return f"§{key}" if key else "document"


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
# Negation whitelist + prohibited word matching
# ---------------------------------------------------------------------------


def _is_negated(text: str, start: int, lang: str) -> bool:
    """Check the negation whitelist in the window immediately before ``start``.

    The window is scoped to the current sentence so that a negation cue in an
    earlier sentence (for example the tail of an approved disclaimer ending in
    "不构成投资建议。") cannot whitelist a prohibited phrase in the next one.
    """

    width = 16 if lang == "zh" else 30
    window = text[max(0, start - width) : start]
    last_end = None
    for match in _SENTENCE_END_RE.finditer(window):
        last_end = match.end()
    if last_end is not None:
        window = window[last_end:]
    if lang == "zh":
        return bool(_ZH_NEGATION_RE.search(window))
    return bool(_EN_NEGATION_RE.search(window))


def _language_of(word: str) -> str:
    return "zh" if _contains_cjk(word) else "en"


def find_prohibited_words(
    text: str,
    words: list[str],
    *,
    case_insensitive: bool = False,
) -> list[dict]:
    """Find prohibited words/phrases, longest-first and non-overlapping.

    Returns ``[{"word", "start", "excerpt"}, ...]`` sorted by ``start``.
    Overlapping candidates are resolved by preferring the longest match and
    counting the region once.  Matches whose preceding window contains a
    negation cue (zh: 16 chars, en: 30 chars) are whitelisted and ignored.
    """

    if not isinstance(text, str) or not text or not words:
        return []

    haystack = text.lower() if case_insensitive else text
    candidates: list[tuple[int, int, int, str]] = []  # (start, end, order, word)
    seen: set[str] = set()
    order = 0
    for raw_word in words:
        if not isinstance(raw_word, str):
            continue
        word = raw_word.strip()
        if not word:
            continue
        needle = word.lower() if case_insensitive else word
        if not needle or needle in seen:
            continue
        seen.add(needle)
        search_from = 0
        while True:
            idx = haystack.find(needle, search_from)
            if idx < 0:
                break
            candidates.append((idx, idx + len(needle), order, word))
            order += 1
            search_from = idx + 1

    if not candidates:
        return []

    # Longest-first (then earliest, then list order) greedy non-overlapping pick.
    candidates.sort(key=lambda cand: (-(cand[1] - cand[0]), cand[0], cand[2]))
    accepted: list[tuple[int, int, int, str]] = []
    for cand in candidates:
        start, end = cand[0], cand[1]
        if any(start < other_end and other_start < end for other_start, other_end, _, _ in accepted):
            continue
        accepted.append(cand)

    accepted.sort(key=lambda cand: cand[0])
    matches: list[dict] = []
    for start, end, _, word in accepted:
        if _is_negated(text, start, _language_of(word)):
            continue
        matches.append(
            {
                "word": word,
                "start": start,
                "excerpt": _excerpt(text, start, end),
            }
        )
    return matches


def _find_contextual_rating(text: str) -> list[dict]:
    """``accumulate`` / ``reduce`` only when near rating/recommendation cues."""

    if not isinstance(text, str) or not text:
        return []
    matches: list[dict] = []
    for match in _CONTEXT_RATING_RE.finditer(text):
        start, end = match.start(), match.end()
        before = text[max(0, start - 30) : start]
        after = text[end : end + 30]
        if not (_CONTEXT_CUE_RE.search(before) or _CONTEXT_CUE_RE.search(after)):
            continue
        if _is_negated(text, start, "en"):
            continue
        matches.append(
            {
                "word": match.group(0).lower(),
                "start": start,
                "excerpt": _excerpt(text, start, end),
            }
        )
    return matches


def _find_personalized(text: str) -> list[dict]:
    """Match personalized / directive trading instructions (longest-first)."""

    if not isinstance(text, str) or not text:
        return []
    candidates: list[tuple[int, int, str]] = []
    for pattern in PERSONALIZED_PATTERNS:
        for match in pattern.finditer(text):
            matched = match.group(0)
            if matched:
                candidates.append((match.start(), match.end(), matched))
    candidates.sort(key=lambda cand: (-(cand[1] - cand[0]), cand[0]))
    selected: list[tuple[int, int, str]] = []
    for start, end, matched in candidates:
        if any(start < other_end and other_start < end for other_start, other_end, _ in selected):
            continue
        lang = "zh" if _contains_cjk(matched) else "en"
        if _is_negated(text, start, lang):
            continue
        selected.append((start, end, matched))
    selected.sort(key=lambda cand: cand[0])
    return [
        {"word": matched, "start": start, "excerpt": _excerpt(text, start, end)}
        for start, end, matched in selected
    ]


# ---------------------------------------------------------------------------
# Wording scan
# ---------------------------------------------------------------------------


def _check_wording(cleaned: str, lang: str, config: dict) -> list[dict]:
    sections_cfg = config.get("sections") if isinstance(config.get("sections"), dict) else {}
    rating_cfg = sections_cfg.get("rating") if isinstance(sections_cfg.get("rating"), dict) else {}
    raw_cfg_words = rating_cfg.get("words_prohibited")
    cfg_words: list[str] = []
    if isinstance(raw_cfg_words, list):
        cfg_words = [w.strip() for w in raw_cfg_words if isinstance(w, str) and w.strip()]

    zh_rating = _dedupe(RATING_WORDS_ZH + [w for w in cfg_words if _contains_cjk(w)])
    en_rating = _dedupe(RATING_WORDS_EN + [w.lower() for w in cfg_words if not _contains_cjk(w)])

    groups: dict[tuple[str, str], dict] = {}
    group_order: list[tuple[str, str]] = []

    def add(kind: str, word: str, start: int, excerpt: str) -> None:
        norm = word if _contains_cjk(word) else word.lower()
        key = (kind, norm)
        if key not in groups:
            groups[key] = {
                "kind": kind,
                "word": word,
                "start": start,
                "count": 0,
                "excerpt": excerpt,
            }
            group_order.append(key)
        group = groups[key]
        group["count"] += 1
        if start < group["start"]:
            group["start"] = start
            group["excerpt"] = excerpt

    for match in find_prohibited_words(cleaned, zh_rating, case_insensitive=False):
        add("rating", match["word"], match["start"], match["excerpt"])
    for match in find_prohibited_words(cleaned, en_rating, case_insensitive=True):
        add("rating", match["word"], match["start"], match["excerpt"])
    for match in _find_contextual_rating(cleaned):
        add("rating", match["word"], match["start"], match["excerpt"])

    for match in find_prohibited_words(cleaned, GUARANTEE_WORDS_ZH, case_insensitive=False):
        add("guarantee", match["word"], match["start"], match["excerpt"])
    for match in find_prohibited_words(cleaned, GUARANTEE_WORDS_EN, case_insensitive=True):
        add("guarantee", match["word"], match["start"], match["excerpt"])

    for match in _find_personalized(cleaned):
        add("personalized", match["word"], match["start"], match["excerpt"])

    for match in re.finditer(_CATALYST_ZH, cleaned):
        add("catalyst", _CATALYST_ZH, match.start(), _excerpt(cleaned, match.start(), match.end()))
    for match in _CATALYST_EN_RE.finditer(cleaned):
        add("catalyst", match.group(0), match.start(), _excerpt(cleaned, match.start(), match.end()))

    locator = _SectionLocator(cleaned)
    findings: list[dict] = []
    for key in sorted(group_order, key=lambda k: (groups[k]["start"], k[0], k[1])):
        group = groups[key]
        kind = group["kind"]
        word = group["word"]
        start = group["start"]
        count = group["count"]
        excerpt = group["excerpt"]
        anchor = locator.anchor_at(start)
        count_note = f"{count} occurrences" if count > 1 else "1 occurrence"

        if kind == "rating":
            findings.append(
                _finding(
                    "CMP_PROHIBITED_RATING",
                    "BLOCKER",
                    "wording",
                    lang,
                    anchor,
                    f"Prohibited rating/recommendation wording '{word}' found ({count_note}): {excerpt}",
                    f"Remove or rephrase '{word}' with neutral factual language; only negated compliance statements (e.g. '不提供买入评级' / 'not a buy rating') are allowed.",
                    "Draft contains no non-negated rating/recommendation wording.",
                )
            )
        elif kind == "guarantee":
            findings.append(
                _finding(
                    "CMP_PROHIBITED_GUARANTEE",
                    "BLOCKER",
                    "wording",
                    lang,
                    anchor,
                    f"Prohibited guarantee/absolute wording '{word}' found ({count_note}): {excerpt}",
                    f"Remove or rephrase '{word}' so that no return is promised, guaranteed or stated as certain.",
                    "Draft contains no non-negated guarantee/absolute wording.",
                )
            )
        elif kind == "personalized":
            findings.append(
                _finding(
                    "CMP_PERSONALIZED_ADVICE",
                    "BLOCKER",
                    "wording",
                    lang,
                    anchor,
                    f"Personalized or directive trading instruction '{word}' found ({count_note}): {excerpt}",
                    "Remove the directive/personalized instruction and state only neutral, cited analysis.",
                    "Draft contains no personalized or directive buy/sell instructions.",
                )
            )
        else:  # catalyst term
            findings.append(
                _finding(
                    "CMP_CATALYST_TERM",
                    "BLOCKER",
                    "wording",
                    lang,
                    anchor,
                    f"Prohibited term/section '{word}' found ({count_note}): {excerpt}",
                    "Remove the catalyst term and any catalyst section or catalyst discussion from the memo.",
                    "Draft contains neither a catalysts section nor any occurrence of '催化剂' / 'catalyst(s)'.",
                )
            )
    return findings


# ---------------------------------------------------------------------------
# check_compliance (G-CMP-01)
# ---------------------------------------------------------------------------


def check_compliance(drafts: dict, config: dict, as_of: str) -> list[dict]:
    """Run deterministic structure / disclosure / wording / target-price checks.

    ``drafts`` maps ``"zh"`` and ``"en"`` to Markdown draft strings.  Returns a
    list of findings; an empty list means the compliance gate passes.
    """

    cfg = config if isinstance(config, dict) else {}
    drafts_in = drafts if isinstance(drafts, dict) else {}

    sections_cfg = cfg.get("sections") if isinstance(cfg.get("sections"), dict) else {}
    required_raw = sections_cfg.get("required")
    if isinstance(required_raw, list) and required_raw:
        required = [key for key in required_raw if isinstance(key, str) and key]
    else:
        required = list(SECTION_KEYS)
    required_set = set(required)

    removed_raw = sections_cfg.get("removed")
    forbidden = set(FORBIDDEN_SECTION_KEYS)
    if isinstance(removed_raw, list):
        forbidden.update(key for key in removed_raw if isinstance(key, str) and key)

    disclaimers = cfg.get("disclaimers") if isinstance(cfg.get("disclaimers"), dict) else {}

    tp_cfg = _target_price_config(cfg)
    tp_allowed = tp_cfg.get("allowed") is True
    tp_figure = _target_price_figure(cfg)
    tp_placeholder = "{{FIG:" + tp_figure + "}}"

    as_of_text = "" if as_of is None else str(as_of)

    findings: list[dict] = []
    section_sequences: dict[str, list[str]] = {}
    tp_presence: dict[str, bool] = {}

    for lang in ("zh", "en"):
        cleaned = _clean_text(drafts_in.get(lang))
        parsed = parse_sections(cleaned)
        sections_present = parsed.get("sections", {}) if isinstance(parsed.get("sections"), dict) else {}
        order = parsed.get("order", []) if isinstance(parsed.get("order"), list) else []

        # --- structure: missing required sections ---------------------------
        for key in required:
            if key not in sections_present:
                findings.append(
                    _finding(
                        "CMP_SECTION_MISSING",
                        "BLOCKER",
                        "structure",
                        lang,
                        f"§{key}",
                        f"Required section '{key}' is missing from draft.{lang}.md.",
                        f"Add a non-empty '## {key}' section in the configured position.",
                        f"draft.{lang}.md contains every required section in the configured order.",
                    )
                )

        # --- structure: duplicate known sections ----------------------------
        duplicates = parsed.get("duplicates", [])
        for key in _dedupe(duplicates if isinstance(duplicates, list) else []):
            findings.append(
                _finding(
                    "CMP_SECTION_DUPLICATE",
                    "MAJOR",
                    "structure",
                    lang,
                    f"§{key}",
                    f"Section '{key}' appears more than once in draft.{lang}.md.",
                    f"Merge the duplicate '{key}' content into a single section.",
                    f"Each known section key appears exactly once in draft.{lang}.md.",
                )
            )

        # --- structure: empty required sections -----------------------------
        for key in required:
            if key not in sections_present:
                continue
            body = sections_present.get(key)
            if not isinstance(body, str) or not body.strip():
                findings.append(
                    _finding(
                        "CMP_SECTION_EMPTY",
                        "MAJOR",
                        "structure",
                        lang,
                        f"§{key}",
                        f"Required section '{key}' is empty in draft.{lang}.md.",
                        f"Fill section '{key}' with cited content or approved disclosure text.",
                        f"Section '{key}' in draft.{lang}.md has a non-empty body.",
                    )
                )

        # --- structure: forbidden sections (catalysts, config removed) ------
        seen_forbidden: set[str] = set()
        ordered_keys = list(order) + [key for key in sections_present if key not in order]
        for key in ordered_keys:
            if key not in forbidden or key in seen_forbidden:
                continue
            seen_forbidden.add(key)
            findings.append(
                _finding(
                    "CMP_FORBIDDEN_SECTION",
                    "BLOCKER",
                    "structure",
                    lang,
                    f"§{key}",
                    f"Forbidden section '{key}' is present in draft.{lang}.md; the memo must not contain it.",
                    f"Delete the '{key}' section entirely, including any heading or table-of-contents entry.",
                    f"draft.{lang}.md contains no '{key}' section.",
                )
            )

        # --- structure: unknown H2 sections (or removed keys outside docparse's known set) ---
        unknown = parsed.get("unknown", [])
        for raw in _dedupe(unknown if isinstance(unknown, list) else []):
            raw_text = raw if isinstance(raw, str) else str(raw)
            if raw_text.lower() in forbidden:
                if raw_text.lower() in seen_forbidden:
                    continue
                seen_forbidden.add(raw_text.lower())
                findings.append(
                    _finding(
                        "CMP_FORBIDDEN_SECTION",
                        "BLOCKER",
                        "structure",
                        lang,
                        f"§{raw_text}",
                        f"Forbidden section '{raw_text}' is present in draft.{lang}.md; the memo must not contain it.",
                        f"Delete the '{raw_text}' section entirely, including any heading or table-of-contents entry.",
                        f"draft.{lang}.md contains no '{raw_text}' section.",
                    )
                )
                continue
            findings.append(
                _finding(
                    "CMP_UNKNOWN_SECTION",
                    "MAJOR",
                    "structure",
                    lang,
                    f"§{raw_text}",
                    f"Unknown H2 section '{raw_text}' in draft.{lang}.md is not part of the approved section set.",
                    "Remove the unknown section or merge its content into an approved required section.",
                    "Every H2 heading in the draft maps to an approved section key.",
                )
            )

        # --- structure: required section order -------------------------------
        present_seq = _dedupe([key for key in order if key in required_set])
        expected_seq = [key for key in required if key in set(present_seq)]
        section_sequences[lang] = present_seq
        if present_seq != expected_seq:
            findings.append(
                _finding(
                    "CMP_SECTION_ORDER",
                    "MAJOR",
                    "structure",
                    lang,
                    "document",
                    f"Required sections appear in order {present_seq}; expected {expected_seq}.",
                    "Reorder the required sections to match the configured order.",
                    "Present required sections in the draft follow the configured order.",
                )
            )

        # --- disclosures -----------------------------------------------------
        expected_disclaimer = disclaimers.get(lang)
        if (
            not isinstance(expected_disclaimer, str)
            or not expected_disclaimer.strip()
            or expected_disclaimer not in cleaned
        ):
            findings.append(
                _finding(
                    "CMP_DISCLAIMER_MISSING",
                    "BLOCKER",
                    "compliance",
                    lang,
                    "document",
                    f"Approved D-10 disclaimer for '{lang}' is missing verbatim from draft.{lang}.md.",
                    f"Include the exact approved '{lang}' disclaimer text from config.disclaimers.{lang}.",
                    f"draft.{lang}.md contains the exact approved '{lang}' disclaimer.",
                )
            )

        if as_of_text.strip() and as_of_text not in cleaned:
            findings.append(
                _finding(
                    "CMP_AS_OF_MISSING",
                    "BLOCKER",
                    "compliance",
                    lang,
                    "document",
                    f"as_of date '{as_of_text}' does not appear in draft.{lang}.md.",
                    f"State the as_of date '{as_of_text}' explicitly in the disclosure/appendix text.",
                    f"draft.{lang}.md contains the literal as_of date '{as_of_text}'.",
                )
            )

        has_source = ("来源" in cleaned) if lang == "zh" else ("source" in cleaned.lower())
        if not has_source:
            findings.append(
                _finding(
                    "CMP_SOURCE_NOTE_MISSING",
                    "MAJOR",
                    "compliance",
                    lang,
                    "document",
                    f"Source note is missing from draft.{lang}.md.",
                    "Add a public-source note (Chinese must contain '来源'; English must contain 'source').",
                    "The draft contains an explicit source note.",
                )
            )

        has_limits = (
            ("已知限制" in cleaned) if lang == "zh" else ("known limitations" in cleaned.lower())
        )
        if not has_limits:
            findings.append(
                _finding(
                    "CMP_KNOWN_LIMITATIONS_MISSING",
                    "MAJOR",
                    "compliance",
                    lang,
                    "document",
                    f"Known-limitations disclosure is missing from draft.{lang}.md.",
                    "Add a known-limitations note (Chinese must contain '已知限制'; English must contain 'known limitations').",
                    "The draft contains an explicit known-limitations statement.",
                )
            )

        # --- prohibited wording ----------------------------------------------
        findings.extend(_check_wording(cleaned, lang, cfg))

        # --- target price binding + illustrative label proximity -------------
        val_body = sections_present.get("valuation")
        val_clean = strip_html_comments(val_body) if isinstance(val_body, str) else ""
        tp_presence[lang] = tp_placeholder in val_clean

        if tp_allowed:
            label = tp_cfg.get("label_zh" if lang == "zh" else "label_en")
            if not isinstance(label, str) or not label.strip():
                label = _DEFAULT_TP_LABELS[lang]

            if not tp_presence[lang]:
                findings.append(
                    _finding(
                        "CMP_TARGET_PRICE_UNBOUND",
                        "BLOCKER",
                        "target_price",
                        lang,
                        "§valuation",
                        f"Valuation section does not bind the target price placeholder {tp_placeholder} in draft.{lang}.md.",
                        f"Insert {tp_placeholder} in the valuation section next to the approved illustrative label.",
                        f"Section 'valuation' in draft.{lang}.md contains {tp_placeholder}.",
                    )
                )

            label_positions = _find_all(cleaned, label)
            locator = _SectionLocator(cleaned)
            for occ in _find_all(cleaned, tp_placeholder):
                window_start = max(0, occ - 200)
                window_end = min(len(cleaned), occ + len(tp_placeholder) + 200)
                if any(
                    window_start <= label_pos <= window_end - len(label)
                    for label_pos in label_positions
                ):
                    continue
                findings.append(
                    _finding(
                        "CMP_TARGET_PRICE_LABEL_MISSING",
                        "BLOCKER",
                        "target_price",
                        lang,
                        locator.anchor_at(occ),
                        (
                            f"Target price placeholder at offset {occ} in draft.{lang}.md lacks the approved "
                            f"illustrative label '{label}' within 200 characters."
                        ),
                        f"Place the exact label '{label}' within 200 characters of every {tp_placeholder} occurrence.",
                        f"Every {tp_placeholder} occurrence has '{label}' within +/- 200 characters.",
                    )
                )

    # --- bilingual consistency ------------------------------------------------
    seq_zh = section_sequences.get("zh", [])
    seq_en = section_sequences.get("en", [])
    if seq_zh != seq_en:
        findings.append(
            _finding(
                "CMP_BILINGUAL_SECTIONS_MISMATCH",
                "BLOCKER",
                "bilingual",
                "both",
                "document",
                f"Required sections present differ between zh ({seq_zh}) and en ({seq_en}).",
                "Ensure both drafts contain the same required sections in the same order.",
                "The ordered list of required sections present is identical in draft.zh.md and draft.en.md.",
            )
        )

    if tp_presence.get("zh", False) != tp_presence.get("en", False):
        findings.append(
            _finding(
                "CMP_BILINGUAL_TARGET_PRICE_MISMATCH",
                "BLOCKER",
                "bilingual",
                "both",
                "§valuation",
                (
                    f"Target price placeholder {tp_placeholder} presence in 'valuation' differs between zh "
                    f"({tp_presence.get('zh', False)}) and en ({tp_presence.get('en', False)})."
                ),
                f"Bind {tp_placeholder} in both valuation sections, or remove it from both.",
                f"Both drafts either bind {tp_placeholder} in 'valuation' or neither does.",
            )
        )

    return findings
