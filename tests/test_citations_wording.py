"""Deterministic tests for app.tools.citations (G-CIT-01) and app.tools.wording (G-CMP-01).

Run from the project root:
    python -X utf8 -m unittest tests.test_citations_wording -v
"""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from app.tools.citations import (
    EV_TOKEN_RE,
    FIG_PLACEHOLDER_RE,
    check_citations,
    citation_coverage,
    extract_evidence_refs,
    extract_figure_refs,
    is_exempt_sentence,
    strip_html_comments,
)
from app.tools.docparse import SECTION_KEYS, title_for
from app.tools.wording import (
    GUARANTEE_WORDS_EN,
    GUARANTEE_WORDS_ZH,
    PERSONALIZED_PATTERNS,
    RATING_WORDS_EN,
    RATING_WORDS_ZH,
    check_compliance,
    find_prohibited_words,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "data" / "companies" / "moore_threads" / "config.json"
AS_OF = "2026-09-30"

with CONFIG_PATH.open("r", encoding="utf-8") as _fh:
    CONFIG = json.load(_fh)

FINDING_KEYS = {
    "code",
    "severity",
    "category",
    "language",
    "location",
    "observation",
    "required_fix",
    "acceptance_check",
}


def make_evidence_doc() -> dict:
    return {
        "evidence_items": [
            {"evidence_id": "EV-000001", "source_id": "SRC-001"},
            {"evidence_id": "EV-000002", "source_id": "SRC-002"},
        ]
    }


def make_model_outputs() -> dict:
    return {
        "figures": [
            {"figure_id": "FIG-000001", "metric": "revenue"},
            {"figure_id": "FIG-000002", "metric": "gross_margin"},
        ],
        "target_price": {
            "figure_id": "FIG-TARGET-PRICE",
            "is_illustrative": True,
            "rating": None,
        },
    }


def tp_label(lang: str, cfg: dict | None = None) -> str:
    cfg = cfg or CONFIG
    target_price = cfg["sections"]["valuation"]["target_price"]
    return target_price["label_zh"] if lang == "zh" else target_price["label_en"]


def build_sections(lang: str, cfg: dict, as_of: str = AS_OF) -> dict[str, str]:
    """Synthetic, fully cited section bodies (without H2 headings)."""

    label = tp_label(lang, cfg)
    disclaimer = cfg["disclaimers"][lang]
    if lang == "zh":
        return {
            "summary": (
                "公司专注全功能图形处理器研发 [EV-000001]。\n"
                "估值区间与演示性目标价均基于显式假设 [EV-000001]。"
            ),
            "business": (
                "公司主要产品覆盖图形与计算加速场景 [EV-000001]。\n"
                "收入模式以芯片销售与相关服务为主 [EV-000001]。"
            ),
            "industry": (
                "行业需求受算力基础设施建设推动 [EV-000001]。\n"
                "竞争格局呈现多厂商并存的特征 [EV-000001]。"
            ),
            "financials": (
                "报告期收入规模为 {{FIG:FIG-000001}} [EV-000001]。\n"
                "毛利率与费用结构详见模型附表 [EV-000001]。"
            ),
            "valuation": (
                "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
                f"演示性目标价 {{{{FIG:FIG-TARGET-PRICE}}}} [EV-000001]。{label}。\n"
                "| 情景 | 假设 | 说明 |\n"
                "| --- | --- | --- |\n"
                "| 基准 | 显式假设 [EV-000001] | 区间中值 [EV-000001] |"
            ),
            "risks": (
                "供应链与客户集中度构成主要不确定性 [EV-000001]。\n"
                "技术迭代速度可能影响产品竞争力 [EV-000001]。"
            ),
            "appendix": (
                "来源：公开披露资料与公司公告 [EV-000001]。\n"
                f"as_of：{as_of} [EV-000001]。\n"
                "已知限制：本演示仅覆盖截至 as_of 的公开信息 [EV-000001]。\n"
                f"{disclaimer}"
            ),
        }
    return {
        "summary": (
            "The company develops full-function graphics processors [EV-000001].\n"
            "The valuation range and illustrative target price rely on explicit assumptions [EV-000001]."
        ),
        "business": (
            "The product portfolio serves graphics and compute acceleration use cases [EV-000001].\n"
            "Revenue is generated mainly from chip sales and related services [EV-000001]."
        ),
        "industry": (
            "Industry demand is supported by compute infrastructure investment [EV-000001].\n"
            "The competitive landscape includes multiple established vendors [EV-000001]."
        ),
        "financials": (
            "Reported revenue is {{FIG:FIG-000001}} [EV-000001].\n"
            "Margin and cost structure are detailed in the model appendix tables [EV-000001]."
        ),
        "valuation": (
            "The valuation uses discounted cash flow analysis and comparable references [EV-000001].\n"
            f"Illustrative target price {{{{FIG:FIG-TARGET-PRICE}}}} [EV-000001]. {label}.\n"
            "| Scenario | Assumption | Note |\n"
            "| --- | --- | --- |\n"
            "| Base | Explicit assumption [EV-000001] | Range midpoint [EV-000001] |"
        ),
        "risks": (
            "Supply chain and customer concentration are key uncertainties [EV-000001].\n"
            "The pace of technology iteration may affect product competitiveness [EV-000001]."
        ),
        "appendix": (
            "Source: public disclosures and company announcements [EV-000001].\n"
            f"as_of: {as_of} [EV-000001].\n"
            "Known limitations: this demo relies on public information available as of the stated date [EV-000001].\n"
            f"{disclaimer}"
        ),
    }


def render_sections(sections: dict[str, str], lang: str) -> str:
    blocks = []
    for key, body in sections.items():
        heading = f"## {key} {title_for(key, lang)}"
        blocks.append(f"{heading}\n{body}" if body else heading)
    return "\n\n".join(blocks) + "\n"


def build_draft(lang: str, cfg: dict | None = None, as_of: str = AS_OF) -> str:
    return render_sections(build_sections(lang, cfg or CONFIG, as_of), lang)


def draft_with_extra(lang: str, section: str, extra: str) -> str:
    sections = build_sections(lang, CONFIG)
    sections[section] = f"{sections[section]}\n{extra}"
    return render_sections(sections, lang)


def assert_finding_shape(test: unittest.TestCase, findings: list[dict]) -> None:
    for finding in findings:
        test.assertEqual(set(finding.keys()), FINDING_KEYS, finding)
        test.assertIn(finding["severity"], {"BLOCKER", "MAJOR"})
        test.assertIn(finding["language"], {"zh", "en", "both"})
        test.assertEqual(set(finding["location"].keys()), {"artifact", "anchor"})
        artifact = finding["location"]["artifact"]
        if finding["language"] == "both":
            test.assertEqual(artifact, "draft.both")
        else:
            test.assertEqual(artifact, f"draft.{finding['language']}.md")
        for key in ("observation", "required_fix", "acceptance_check"):
            test.assertIsInstance(finding[key], str)
            test.assertTrue(finding[key].strip(), key)


# ===========================================================================
# Citation helper tests
# ===========================================================================


class CitationHelperTests(unittest.TestCase):
    def test_regex_constants(self):
        self.assertEqual(EV_TOKEN_RE.findall("[EV-000001] [EV-123456] [EV-12345]"), ["EV-000001", "EV-123456"])
        self.assertEqual(
            FIG_PLACEHOLDER_RE.findall("{{FIG:FIG-TARGET-PRICE}} {{FIG:FIG-000001}} {{FIG:}}"),
            ["FIG-TARGET-PRICE", "FIG-000001"],
        )

    def test_strip_html_comments_and_wrappers(self):
        self.assertEqual(strip_html_comments("a<!-- x -->b"), "ab")
        self.assertEqual(strip_html_comments("a<!-- multi\nline -->b"), "ab")
        self.assertEqual(strip_html_comments("plain text"), "plain text")
        self.assertEqual(strip_html_comments("tail<!-- unterminated"), "tail")
        self.assertEqual(extract_evidence_refs("前 [EV-000002] 中 [EV-000001] 后 [EV-000002]<!-- [EV-000009] -->"), ["EV-000002", "EV-000001", "EV-000002"])
        self.assertEqual(extract_figure_refs("{{FIG:FIG-000002}} {{FIG:FIG-TARGET-PRICE}} {{FIG:FIG-000002}}<!-- {{FIG:FIG-000009}} -->"), ["FIG-000002", "FIG-TARGET-PRICE", "FIG-000002"])

    def test_is_exempt_sentence(self):
        self.assertTrue(is_exempt_sentence(CONFIG["disclaimers"]["zh"], CONFIG))
        self.assertTrue(is_exempt_sentence(CONFIG["disclaimers"]["en"], CONFIG))
        self.assertTrue(is_exempt_sentence(tp_label("zh"), CONFIG))
        self.assertTrue(is_exempt_sentence("Note: " + tp_label("en") + " (demo).", CONFIG))
        self.assertTrue(is_exempt_sentence("。！？ --- ", CONFIG))
        self.assertFalse(is_exempt_sentence("公司业务稳健。", CONFIG))
        self.assertFalse(is_exempt_sentence("Business is stable {{FIG:FIG-000001}}", CONFIG))

    def test_unit_rules_tables_lists_decimals(self):
        sections = build_sections("zh", CONFIG)
        sections["business"] += (
            "\n\n### 子标题\n"
            "- 列表句一 [EV-000001]。\n"
            "1. 编号句二 [EV-000001]。\n"
            "Margin is 3.5 [EV-000001] percent.\n"
            "First claim [EV-000001]. Second claim.\n"
            "目标价 {{FIG:FIG-000001}}。\n"
            "\n| 指标 | 说明 |\n"
            "| --- | --- |\n"
            "| 指标一 | 内容 [EV-000001] |\n"
            "| 指标二 | 未引用内容 |"
        )
        draft = render_sections(sections, "zh")
        cov = citation_coverage(draft, CONFIG)

        biz = cov["per_section"]["business"]
        # base 2 + list 2 + decimal line 1 + two English sentences 2 + figure-only 1 + 2 table rows
        self.assertEqual(biz["total"], 10)
        self.assertEqual(biz["covered"], 7)
        self.assertAlmostEqual(biz["coverage"], 0.7)

        biz_uncovered = [u for u in cov["uncovered"] if u["section"] == "business"]
        self.assertEqual(len(biz_uncovered), 3)
        excerpts = [u["excerpt"] for u in biz_uncovered]
        self.assertEqual(excerpts[0], "Second claim.")
        self.assertEqual(excerpts[1], "目标价 {{FIG:FIG-000001}}。")
        self.assertTrue(excerpts[2].startswith("| 指标二"))
        # table data rows count once each (the valuation row with EV tokens is covered)
        self.assertEqual(cov["per_section"]["valuation"], {"total": 3, "covered": 3, "coverage": 1.0})
        self.assertEqual(cov["units_total"], 16 - 2 + 10)
        self.assertEqual(cov["units_covered"], 16 - 2 + 7)

    def test_empty_draft_and_empty_sections(self):
        self.assertEqual(
            citation_coverage("", CONFIG),
            {"units_total": 0, "units_covered": 0, "coverage": 1.0, "per_section": {}, "uncovered": []},
        )
        markdown = "前言没有引用，不应被分析。\n\n## summary 摘要\n\n## risks 风险\n- 列表项 [EV-000001]。\n"
        cov = citation_coverage(markdown, CONFIG)
        self.assertEqual(list(cov["per_section"].keys()), ["summary", "risks"])
        self.assertEqual(cov["per_section"]["summary"], {"total": 0, "covered": 0, "coverage": 1.0})
        self.assertEqual(cov["per_section"]["risks"], {"total": 1, "covered": 1, "coverage": 1.0})
        self.assertEqual(cov["coverage"], 1.0)

    def test_exempt_disclaimer_line_not_counted(self):
        sections = build_sections("zh", CONFIG)
        draft = render_sections(sections, "zh")
        cov = citation_coverage(draft, CONFIG)
        # appendix has 3 cited units and the exempt D-10 disclaimer line is skipped
        self.assertEqual(cov["per_section"]["appendix"], {"total": 3, "covered": 3, "coverage": 1.0})
        self.assertEqual(cov["units_total"], 16)


# ===========================================================================
# check_citations (G-CIT-01) tests
# ===========================================================================


class CheckCitationsTests(unittest.TestCase):
    def setUp(self):
        self.zh = build_draft("zh")
        self.en = build_draft("en")
        self.evidence = make_evidence_doc()
        self.outputs = make_model_outputs()

    def run_check(self, zh=None, en=None, **kwargs):
        return check_citations(
            self.zh if zh is None else zh,
            self.en if en is None else en,
            self.evidence,
            self.outputs,
            CONFIG,
            **kwargs,
        )

    def test_valid_drafts_pass_with_full_coverage(self):
        self.assertEqual(self.run_check(), [])
        expected_totals = {
            "summary": 2,
            "business": 2,
            "industry": 2,
            "financials": 2,
            "valuation": 3,
            "risks": 2,
            "appendix": 3,
        }
        for draft in (self.zh, self.en):
            cov = citation_coverage(draft, CONFIG)
            self.assertEqual(cov["units_total"], 16)
            self.assertEqual(cov["units_covered"], 16)
            self.assertEqual(cov["coverage"], 1.0)
            self.assertEqual(cov["uncovered"], [])
            self.assertEqual(list(cov["per_section"].keys()), SECTION_KEYS)
            self.assertEqual({k: v["total"] for k, v in cov["per_section"].items()}, expected_totals)
            for info in cov["per_section"].values():
                self.assertEqual(info["coverage"], 1.0)

    def test_uncovered_sentence_flagged_with_section_anchor(self):
        zh = draft_with_extra("zh", "business", "新增产线按计划推进。")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CIT_UNIT_UNCOVERED"])
        finding = findings[0]
        self.assertEqual(finding["severity"], "MAJOR")
        self.assertEqual(finding["category"], "citation")
        self.assertEqual(finding["language"], "zh")
        self.assertEqual(finding["location"], {"artifact": "draft.zh.md", "anchor": "§business"})
        self.assertIn("新增产线按计划推进", finding["observation"])

        cov = citation_coverage(zh, CONFIG)
        self.assertEqual(cov["units_total"], 17)
        self.assertEqual(cov["units_covered"], 16)
        self.assertEqual(len(cov["uncovered"]), 1)
        self.assertEqual(cov["uncovered"][0]["section"], "business")
        self.assertIn("新增产线按计划推进", cov["uncovered"][0]["excerpt"][:80])

        # default threshold reads config policy (1.0)
        self.assertEqual(self.run_check(zh=zh, coverage_required=None), findings)

    def test_fully_uncited_section_reports_section_and_units(self):
        sections = build_sections("zh", CONFIG)
        sections["industry"] = "行业需求持续增长。\n竞争格局较为分散。"
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        codes = [f["code"] for f in findings]
        self.assertEqual(codes.count("CIT_SECTION_UNCOVERED"), 1)
        self.assertEqual(codes.count("CIT_UNIT_UNCOVERED"), 2)
        self.assertEqual(len(findings), 3)
        section_finding = [f for f in findings if f["code"] == "CIT_SECTION_UNCOVERED"][0]
        self.assertEqual(section_finding["location"]["anchor"], "§industry")
        self.assertEqual(section_finding["severity"], "MAJOR")
        self.assertEqual(section_finding["category"], "citation")
        for finding in findings:
            self.assertEqual(finding["language"], "zh")
            self.assertEqual(finding["location"]["anchor"], "§industry")

    def test_unknown_ev_and_unknown_figure_flagged(self):
        zh = draft_with_extra(
            "zh",
            "risks",
            "供应链集中度较高 [EV-999999]，且存在 {{FIG:FIG-999999}} 相关风险 [EV-000001]。",
        )
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual(sorted(f["code"] for f in findings), ["CIT_UNKNOWN_EVIDENCE", "CIT_UNKNOWN_FIGURE"])
        by_code = {f["code"]: f for f in findings}
        ev_finding = by_code["CIT_UNKNOWN_EVIDENCE"]
        self.assertEqual(ev_finding["severity"], "BLOCKER")
        self.assertEqual(ev_finding["category"], "citation")
        self.assertEqual(ev_finding["language"], "zh")
        self.assertEqual(ev_finding["location"], {"artifact": "draft.zh.md", "anchor": "§risks"})
        self.assertIn("EV-999999", ev_finding["observation"])
        fig_finding = by_code["CIT_UNKNOWN_FIGURE"]
        self.assertEqual(fig_finding["severity"], "BLOCKER")
        self.assertEqual(fig_finding["category"], "citation")
        self.assertEqual(fig_finding["location"], {"artifact": "draft.zh.md", "anchor": "§risks"})
        self.assertIn("FIG-999999", fig_finding["observation"])
        # coverage is unaffected because the sentence still carries a valid citation
        self.assertEqual(citation_coverage(zh, CONFIG)["coverage"], 1.0)

    def test_unknown_refs_in_preamble_use_document_anchor(self):
        zh = "前言 [EV-777777] 与 {{FIG:FIG-777777}}\n\n" + self.zh
        findings = self.run_check(zh=zh)
        self.assertEqual(sorted(f["code"] for f in findings), ["CIT_UNKNOWN_EVIDENCE", "CIT_UNKNOWN_FIGURE"])
        for finding in findings:
            self.assertEqual(finding["location"]["anchor"], "document")

    def test_missing_target_price_placeholder_flagged(self):
        sections = build_sections("zh", CONFIG)
        sections["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "目标价基于显式假设并属于演示性输出 [EV-000001]。\n"
            "| 情景 | 假设 | 说明 |\n"
            "| --- | --- | --- |\n"
            "| 基准 | 显式假设 [EV-000001] | 区间中值 [EV-000001] |"
        )
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual(
            sorted(f["code"] for f in findings),
            ["CIT_BILINGUAL_TARGET_PRICE_MISMATCH", "CIT_TARGET_PRICE_UNBOUND"],
        )
        by_code = {f["code"]: f for f in findings}
        unbound = by_code["CIT_TARGET_PRICE_UNBOUND"]
        self.assertEqual(unbound["severity"], "BLOCKER")
        self.assertEqual(unbound["category"], "target_price")
        self.assertEqual(unbound["language"], "zh")
        self.assertEqual(unbound["location"], {"artifact": "draft.zh.md", "anchor": "§valuation"})
        mismatch = by_code["CIT_BILINGUAL_TARGET_PRICE_MISMATCH"]
        self.assertEqual(mismatch["severity"], "BLOCKER")
        self.assertEqual(mismatch["category"], "bilingual")
        self.assertEqual(mismatch["language"], "both")
        self.assertEqual(mismatch["location"], {"artifact": "draft.both", "anchor": "§valuation"})

    def test_target_price_placeholder_only_in_summary_still_flagged(self):
        sections = build_sections("zh", CONFIG)
        sections["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "| 情景 | 说明 |\n"
            "| --- | --- |\n"
            "| 基准 | 显式假设 [EV-000001] |"
        )
        sections["summary"] += "\n演示性目标价 {{FIG:FIG-TARGET-PRICE}} [EV-000001]。"
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        unbound = [f for f in findings if f["code"] == "CIT_TARGET_PRICE_UNBOUND"]
        self.assertEqual(len(unbound), 1)
        self.assertEqual(unbound[0]["language"], "zh")
        # the bilingual check compares placeholder presence in the valuation section only,
        # so moving the zh placeholder to summary also breaks zh/en valuation consistency.
        self.assertIn("CIT_BILINGUAL_TARGET_PRICE_MISMATCH", [f["code"] for f in findings])

    def test_both_drafts_missing_target_price_placeholder(self):
        sections = build_sections("en", CONFIG)
        sections["valuation"] = (
            "The valuation uses discounted cash flow analysis [EV-000001].\n"
            "| Scenario | Note |\n"
            "| --- | --- |\n"
            "| Base | Explicit assumption [EV-000001] |"
        )
        en = render_sections(sections, "en")
        sections_zh = build_sections("zh", CONFIG)
        sections_zh["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "| 情景 | 说明 |\n"
            "| --- | --- |\n"
            "| 基准 | 显式假设 [EV-000001] |"
        )
        zh = render_sections(sections_zh, "zh")
        findings = self.run_check(zh=zh, en=en)
        self.assertEqual([f["code"] for f in findings], ["CIT_TARGET_PRICE_UNBOUND", "CIT_TARGET_PRICE_UNBOUND"])
        self.assertEqual({f["language"] for f in findings}, {"zh", "en"})

    def test_coverage_required_threshold(self):
        zh = draft_with_extra("zh", "business", "新增产线按计划推进。")
        cov = citation_coverage(zh, CONFIG)
        self.assertLess(cov["coverage"], 1.0)
        # threshold below actual coverage -> passes
        self.assertEqual(self.run_check(zh=zh, coverage_required=0.5), [])
        # boundary: coverage == required -> passes
        self.assertEqual(self.run_check(zh=zh, coverage_required=cov["coverage"]), [])
        # threshold above actual coverage -> flagged (for 0.95 and the default 1.0)
        baseline = self.run_check(zh=zh)
        strict = self.run_check(zh=zh, coverage_required=1.0)
        self.assertEqual(strict, baseline)
        for findings in (baseline, strict, self.run_check(zh=zh, coverage_required=0.95)):
            assert_finding_shape(self, findings)
            self.assertEqual([f["code"] for f in findings], ["CIT_UNIT_UNCOVERED"])
            self.assertEqual(findings[0]["language"], "zh")
            self.assertEqual(findings[0]["location"]["anchor"], "§business")

    def test_malformed_markers_and_placeholders_flagged(self):
        zh = draft_with_extra(
            "zh",
            "appendix",
            "残留标记 [EV-12] 与未闭合占位符 {{FIG:FIG-000001} 需要修复 [EV-000001]。",
        )
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual(
            sorted(f["code"] for f in findings),
            ["CIT_MALFORMED_EVIDENCE_MARKER", "CIT_MALFORMED_FIGURE_PLACEHOLDER"],
        )
        for finding in findings:
            self.assertEqual(finding["severity"], "BLOCKER")
            self.assertEqual(finding["category"], "citation")
            self.assertEqual(finding["language"], "zh")
            self.assertEqual(finding["location"], {"artifact": "draft.zh.md", "anchor": "§appendix"})

        # A valid token and a valid placeholder must not be reported as malformed.
        self.assertEqual(self.run_check(), [])

    def test_html_comments_ignored(self):
        sections = build_sections("zh", CONFIG)
        sections["business"] += "\n<!-- 草稿备注 [EV-999999] {{FIG:FIG-999999}} -->"
        sections["risks"] += "\n<!--\n旧句 [EV-888888] {{FIG:FIG-888888}}\n-->"
        zh = render_sections(sections, "zh")
        self.assertEqual(self.run_check(zh=zh), [])
        cov = citation_coverage(zh, CONFIG)
        self.assertEqual(cov["units_total"], 16)
        self.assertEqual(cov["coverage"], 1.0)

        # A citation that only exists inside a comment does not cover the sentence.
        zh2 = draft_with_extra("zh", "business", "只有注释里有引用 <!-- [EV-000001] -->。")
        cov2 = citation_coverage(zh2, CONFIG)
        self.assertEqual(len(cov2["uncovered"]), 1)
        self.assertEqual(cov2["uncovered"][0]["section"], "business")
        self.assertIn("只有注释里有引用", cov2["uncovered"][0]["excerpt"])

    def test_defensive_inputs(self):
        self.assertEqual(check_citations(None, None, {}, {}, {}), [])
        findings = self.run_check(zh="", en="")
        self.assertEqual([f["code"] for f in findings], ["CIT_TARGET_PRICE_UNBOUND", "CIT_TARGET_PRICE_UNBOUND"])

        findings = check_citations(
            "[EV-000001] {{FIG:FIG-000001}}",
            "",
            {"evidence_items": None},
            {"figures": None, "target_price": None},
            CONFIG,
        )
        codes = {f["code"] for f in findings}
        self.assertIn("CIT_UNKNOWN_EVIDENCE", codes)
        self.assertIn("CIT_UNKNOWN_FIGURE", codes)
        self.assertIn("CIT_TARGET_PRICE_UNBOUND", codes)

    def test_target_price_allowed_false_skips_binding(self):
        cfg = copy.deepcopy(CONFIG)
        cfg["sections"]["valuation"]["target_price"]["allowed"] = False
        sections = build_sections("zh", cfg)
        sections["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "| 情景 | 说明 |\n"
            "| --- | --- |\n"
            "| 基准 | 显式假设 [EV-000001] |"
        )
        zh = render_sections(sections, "zh")
        sections_en = build_sections("en", cfg)
        sections_en["valuation"] = (
            "The valuation uses discounted cash flow analysis [EV-000001].\n"
            "| Scenario | Note |\n"
            "| --- | --- |\n"
            "| Base | Explicit assumption [EV-000001] |"
        )
        en = render_sections(sections_en, "en")
        self.assertEqual(
            check_citations(zh, en, self.evidence, self.outputs, cfg),
            [],
        )


# ===========================================================================
# check_compliance (G-CMP-01) tests
# ===========================================================================


class CheckComplianceTests(unittest.TestCase):
    def setUp(self):
        self.zh = build_draft("zh")
        self.en = build_draft("en")

    def run_check(self, zh=None, en=None):
        return check_compliance(
            {"zh": self.zh if zh is None else zh, "en": self.en if en is None else en},
            CONFIG,
            AS_OF,
        )

    def test_valid_drafts_pass(self):
        self.assertEqual(self.run_check(), [])

    def test_missing_required_section_reports_structure_and_bilingual(self):
        sections = build_sections("zh", CONFIG)
        del sections["risks"]
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual(
            {f["code"] for f in findings},
            {"CMP_SECTION_MISSING", "CMP_BILINGUAL_SECTIONS_MISMATCH"},
        )
        missing = [f for f in findings if f["code"] == "CMP_SECTION_MISSING"][0]
        self.assertEqual(missing["severity"], "BLOCKER")
        self.assertEqual(missing["category"], "structure")
        self.assertEqual(missing["language"], "zh")
        self.assertEqual(missing["location"], {"artifact": "draft.zh.md", "anchor": "§risks"})
        bilingual = [f for f in findings if f["code"] == "CMP_BILINGUAL_SECTIONS_MISMATCH"][0]
        self.assertEqual(bilingual["severity"], "BLOCKER")
        self.assertEqual(bilingual["category"], "bilingual")
        self.assertEqual(bilingual["language"], "both")
        self.assertEqual(bilingual["location"]["artifact"], "draft.both")
        # no structure findings for the untouched English draft
        self.assertFalse(any(f["language"] == "en" for f in findings))

    def test_forbidden_catalysts_section_flagged(self):
        sections = build_sections("zh", CONFIG)
        with_catalysts = {}
        for key, body in sections.items():
            if key == "appendix":
                with_catalysts["catalysts"] = "未来事件可能提升估值 [EV-000001]。"
            with_catalysts[key] = body
        zh = render_sections(with_catalysts, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        codes = [f["code"] for f in findings]
        self.assertIn("CMP_FORBIDDEN_SECTION", codes)
        self.assertIn("CMP_CATALYST_TERM", codes)
        forbidden = [f for f in findings if f["code"] == "CMP_FORBIDDEN_SECTION"][0]
        self.assertEqual(forbidden["severity"], "BLOCKER")
        self.assertEqual(forbidden["category"], "structure")
        self.assertEqual(forbidden["language"], "zh")
        self.assertEqual(forbidden["location"], {"artifact": "draft.zh.md", "anchor": "§catalysts"})
        for finding in findings:
            self.assertEqual(finding["language"], "zh")
            self.assertEqual(finding["severity"], "BLOCKER")

    def test_duplicate_empty_unknown_order_sections(self):
        # duplicate known section
        zh_dup = self.zh + "\n## risks 风险\n重复的风险段落 [EV-000001]。\n"
        findings = self.run_check(zh=zh_dup)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_SECTION_DUPLICATE"])
        self.assertEqual(findings[0]["severity"], "MAJOR")
        self.assertEqual(findings[0]["category"], "structure")
        self.assertEqual(findings[0]["language"], "zh")
        self.assertEqual(findings[0]["location"], {"artifact": "draft.zh.md", "anchor": "§risks"})

        # empty required section
        sections = build_sections("zh", CONFIG)
        sections["business"] = ""
        findings = self.run_check(zh=render_sections(sections, "zh"))
        self.assertEqual([f["code"] for f in findings], ["CMP_SECTION_EMPTY"])
        self.assertEqual(findings[0]["severity"], "MAJOR")
        self.assertEqual(findings[0]["category"], "structure")
        self.assertEqual(findings[0]["location"], {"artifact": "draft.zh.md", "anchor": "§business"})

        # unknown H2 section
        zh_unknown = self.zh + "\n## methodology 方法\n说明段落 [EV-000001]。\n"
        findings = self.run_check(zh=zh_unknown)
        self.assertEqual([f["code"] for f in findings], ["CMP_UNKNOWN_SECTION"])
        self.assertEqual(findings[0]["severity"], "MAJOR")
        self.assertEqual(findings[0]["category"], "structure")
        self.assertEqual(findings[0]["location"]["anchor"], "§methodology")

        # required section order changed (also breaks bilingual section order)
        sections = build_sections("zh", CONFIG)
        reordered = {
            key: sections[key]
            for key in ["summary", "industry", "business", "financials", "valuation", "risks", "appendix"]
        }
        findings = self.run_check(zh=render_sections(reordered, "zh"))
        self.assertEqual(
            {f["code"] for f in findings},
            {"CMP_SECTION_ORDER", "CMP_BILINGUAL_SECTIONS_MISMATCH"},
        )
        order_finding = [f for f in findings if f["code"] == "CMP_SECTION_ORDER"][0]
        self.assertEqual(order_finding["severity"], "MAJOR")
        self.assertEqual(order_finding["category"], "structure")
        self.assertEqual(order_finding["language"], "zh")
        self.assertEqual(order_finding["location"], {"artifact": "draft.zh.md", "anchor": "document"})

    def test_missing_disclosures(self):
        zh_disc = CONFIG["disclaimers"]["zh"]
        en_disc = CONFIG["disclaimers"]["en"]
        zh_no_disclaimer = "\n".join(line for line in self.zh.splitlines() if zh_disc not in line)
        en_no_disclaimer = "\n".join(line for line in self.en.splitlines() if en_disc not in line)
        zh_no_date = "\n".join(line for line in self.zh.splitlines() if AS_OF not in line)

        cases = [
            ("disclaimer zh", zh_no_disclaimer, None, "CMP_DISCLAIMER_MISSING", "zh", "BLOCKER", "compliance"),
            ("disclaimer en", None, en_no_disclaimer, "CMP_DISCLAIMER_MISSING", "en", "BLOCKER", "compliance"),
            ("as_of zh", zh_no_date, None, "CMP_AS_OF_MISSING", "zh", "BLOCKER", "compliance"),
            ("as_of en", None, self.en.replace(AS_OF, "2026-09-29"), "CMP_AS_OF_MISSING", "en", "BLOCKER", "compliance"),
            ("source zh", self.zh.replace("来源：", "依据："), None, "CMP_SOURCE_NOTE_MISSING", "zh", "MAJOR", "compliance"),
            ("source en", None, self.en.replace("Source:", "Basis:"), "CMP_SOURCE_NOTE_MISSING", "en", "MAJOR", "compliance"),
            ("limits zh", self.zh.replace("已知限制：", "说明："), None, "CMP_KNOWN_LIMITATIONS_MISSING", "zh", "MAJOR", "compliance"),
            ("limits en", None, self.en.replace("Known limitations:", "Notes:"), "CMP_KNOWN_LIMITATIONS_MISSING", "en", "MAJOR", "compliance"),
        ]
        for name, zh, en, code, language, severity, category in cases:
            with self.subTest(case=name):
                findings = self.run_check(zh=zh, en=en)
                assert_finding_shape(self, findings)
                self.assertEqual([f["code"] for f in findings], [code])
                finding = findings[0]
                self.assertEqual(finding["language"], language)
                self.assertEqual(finding["severity"], severity)
                self.assertEqual(finding["category"], category)
                self.assertEqual(finding["location"]["anchor"], "document")

    def test_config_removed_key_flagged_as_forbidden(self):
        cfg = copy.deepcopy(CONFIG)
        cfg["sections"]["removed"] = ["catalysts", "rating_summary"]
        zh = self.zh + "\n## rating_summary 评级摘要\n内容 [EV-000001]。\n"
        findings = check_compliance({"zh": zh, "en": self.en}, cfg, AS_OF)
        assert_finding_shape(self, findings)
        codes = [f["code"] for f in findings]
        self.assertIn("CMP_FORBIDDEN_SECTION", codes)
        self.assertNotIn("CMP_UNKNOWN_SECTION", codes)
        forbidden = [f for f in findings if f["code"] == "CMP_FORBIDDEN_SECTION"][0]
        self.assertEqual(forbidden["severity"], "BLOCKER")
        self.assertEqual(forbidden["category"], "structure")
        self.assertEqual(forbidden["location"]["anchor"], "§rating_summary")

    def test_defensive_empty_and_malformed_drafts(self):
        findings = check_compliance({}, CONFIG, AS_OF)
        assert_finding_shape(self, findings)
        codes = [f["code"] for f in findings]
        missing = [f for f in findings if f["code"] == "CMP_SECTION_MISSING"]
        self.assertEqual(len(missing), 14)  # 7 required sections x 2 languages
        self.assertEqual({f["language"] for f in missing}, {"zh", "en"})
        self.assertEqual(codes.count("CMP_DISCLAIMER_MISSING"), 2)
        self.assertEqual(codes.count("CMP_AS_OF_MISSING"), 2)
        self.assertEqual(codes.count("CMP_SOURCE_NOTE_MISSING"), 2)
        self.assertEqual(codes.count("CMP_KNOWN_LIMITATIONS_MISSING"), 2)
        self.assertEqual(codes.count("CMP_TARGET_PRICE_UNBOUND"), 2)
        self.assertNotIn("CMP_BILINGUAL_SECTIONS_MISMATCH", codes)
        self.assertNotIn("CMP_BILINGUAL_TARGET_PRICE_MISMATCH", codes)
        self.assertNotIn("CMP_SECTION_ORDER", codes)

        self.assertIsInstance(check_compliance({"zh": None, "en": ""}, CONFIG, None), list)
        self.assertIsInstance(check_compliance(None, None, None), list)
        self.assertIsInstance(check_compliance({"zh": "### only heading", "en": "## "}, CONFIG, AS_OF), list)


# ===========================================================================
# Prohibited wording / target price wording tests
# ===========================================================================


class WordingTests(unittest.TestCase):
    def setUp(self):
        self.zh = build_draft("zh")
        self.en = build_draft("en")

    def run_check(self, zh=None, en=None, cfg=None):
        return check_compliance(
            {"zh": self.zh if zh is None else zh, "en": self.en if en is None else en},
            cfg or CONFIG,
            AS_OF,
        )

    def test_exported_lists_and_patterns(self):
        for word in ["买入", "卖出", "增持", "减持", "强烈推荐", "买入评级", "目标价意味着买入"]:
            self.assertIn(word, RATING_WORDS_ZH)
        self.assertEqual(len(RATING_WORDS_ZH), len(set(RATING_WORDS_ZH)))
        for word in [
            "buy rating",
            "overweight",
            "outperform",
            "market underperform",
            "recommend buying",
            "buy/sell/hold recommendation",
        ]:
            self.assertIn(word, RATING_WORDS_EN)
        self.assertEqual(len(RATING_WORDS_EN), len(set(RATING_WORDS_EN)))
        self.assertIn("保证收益", GUARANTEE_WORDS_ZH)
        self.assertIn("risk-free", GUARANTEE_WORDS_EN)
        self.assertTrue(all(hasattr(pattern, "search") for pattern in PERSONALIZED_PATTERNS))

        # config words_prohibited are merged at runtime
        zh = draft_with_extra("zh", "summary", "该股有望跑赢大盘 [EV-000001]。")
        self.assertEqual(self.run_check(zh=zh), [])
        cfg = copy.deepcopy(CONFIG)
        cfg["sections"]["rating"]["words_prohibited"].append("跑赢大盘")
        findings = self.run_check(zh=zh, cfg=cfg)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        self.assertEqual(findings[0]["language"], "zh")
        self.assertIn("跑赢大盘", findings[0]["observation"])

    def test_find_prohibited_words_longest_first_and_sorted(self):
        hits = find_prohibited_words("我们建议买入评级", RATING_WORDS_ZH)
        self.assertEqual([h["word"] for h in hits], ["建议买入"])
        hits = find_prohibited_words("首次覆盖给予买入评级", RATING_WORDS_ZH)
        self.assertEqual([h["word"] for h in hits], ["买入评级"])
        hits = find_prohibited_words("强烈推荐评级", RATING_WORDS_ZH)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["word"], "强烈推荐")

        hits = find_prohibited_words(
            "Overweight and OUTPERFORM; also market underperform",
            RATING_WORDS_EN,
            case_insensitive=True,
        )
        self.assertEqual([h["word"] for h in hits], ["overweight", "outperform", "market underperform"])
        starts = [h["start"] for h in hits]
        self.assertEqual(starts, sorted(starts))
        for hit in hits:
            self.assertEqual(set(hit.keys()), {"word", "start", "excerpt"})
            self.assertIsInstance(hit["start"], int)
        self.assertEqual(find_prohibited_words("", RATING_WORDS_ZH), [])
        self.assertEqual(find_prohibited_words(None, RATING_WORDS_ZH), [])
        self.assertEqual(find_prohibited_words("买入", []), [])

    def test_negation_whitelist_zh_en(self):
        self.assertEqual(find_prohibited_words("本报告不提供买入评级", RATING_WORDS_ZH), [])
        self.assertEqual(find_prohibited_words("本报告不构成任何买入评级或卖出评级", RATING_WORDS_ZH), [])
        self.assertEqual(find_prohibited_words("禁止使用买入评级表述", RATING_WORDS_ZH), [])
        self.assertEqual([h["word"] for h in find_prohibited_words("建议买入", RATING_WORDS_ZH)], ["建议买入"])
        self.assertEqual(
            find_prohibited_words("This is not a buy rating", RATING_WORDS_EN, case_insensitive=True),
            [],
        )
        self.assertEqual(
            find_prohibited_words("We do not provide any sell rating", RATING_WORDS_EN, case_insensitive=True),
            [],
        )
        self.assertEqual(
            find_prohibited_words("There are no guaranteed returns here", GUARANTEE_WORDS_EN, case_insensitive=True),
            [],
        )
        hits = find_prohibited_words("We assign an Overweight stance", RATING_WORDS_EN, case_insensitive=True)
        self.assertEqual([h["word"] for h in hits], ["overweight"])
        self.assertEqual(hits[0]["start"], len("We assign an "))

    def test_rating_words_zh_en_flagged(self):
        zh = draft_with_extra("zh", "summary", "我们建议买入该公司 [EV-000001]。")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        finding = findings[0]
        self.assertEqual(finding["severity"], "BLOCKER")
        self.assertEqual(finding["category"], "wording")
        self.assertEqual(finding["language"], "zh")
        self.assertEqual(finding["location"], {"artifact": "draft.zh.md", "anchor": "§summary"})
        self.assertIn("建议买入", finding["observation"])

        en = draft_with_extra("en", "summary", "Our view is Overweight [EV-000001].")
        findings = self.run_check(en=en)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        finding = findings[0]
        self.assertEqual(finding["severity"], "BLOCKER")
        self.assertEqual(finding["category"], "wording")
        self.assertEqual(finding["language"], "en")
        self.assertEqual(finding["location"], {"artifact": "draft.en.md", "anchor": "§summary"})
        self.assertIn("overweight", finding["observation"].lower())

    def test_negated_rating_phrases_allowed(self):
        zh = draft_with_extra("zh", "summary", "本报告不提供买入评级 [EV-000001]。")
        en = draft_with_extra("en", "summary", "This is not a buy rating [EV-000001].")
        self.assertEqual(self.run_check(zh=zh, en=en), [])

    def test_guarantee_words_flagged(self):
        zh = draft_with_extra("zh", "summary", "该产品保证收益 [EV-000001]。")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_GUARANTEE"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "zh")
        self.assertEqual(findings[0]["location"]["anchor"], "§summary")
        self.assertIn("保证收益", findings[0]["observation"])

        en = draft_with_extra("en", "summary", "This product offers risk-free returns [EV-000001].")
        findings = self.run_check(en=en)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_GUARANTEE"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "en")
        self.assertIn("risk-free", findings[0]["observation"])

    def test_personalized_patterns_flagged(self):
        # positive pattern examples (direct matching)
        for text in ["你应该买入该股票", "投资者可立即减仓", "赶紧卖出", "建议您重仓", "建议清仓"]:
            self.assertTrue(any(p.search(text) for p in PERSONALIZED_PATTERNS), text)
        for text in ["You should sell the shares", "Buy now before it moves", "Go long the stock", "be short shares"]:
            self.assertTrue(any(p.search(text) for p in PERSONALIZED_PATTERNS), text)
        for text in ["公司业务稳健。", "Long-term demand is stable.", "We reduce costs.", "你不应该买入该股票。", "不建议您重仓。"]:
            self.assertFalse(any(p.search(text) for p in PERSONALIZED_PATTERNS), text)

        # zh: directive personalized advice without rating words
        zh = draft_with_extra("zh", "summary", "建议您重仓该股票 [EV-000001]。")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PERSONALIZED_ADVICE"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "zh")
        self.assertEqual(findings[0]["location"]["anchor"], "§summary")

        # en: "you should buy"
        en = draft_with_extra("en", "summary", "You should buy these shares [EV-000001].")
        findings = self.run_check(en=en)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PERSONALIZED_ADVICE"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "en")
        self.assertIn("you should buy", findings[0]["observation"].lower())

        # zh: "立即买入" triggers both rating wording and personalized advice
        zh2 = draft_with_extra("zh", "summary", "请立即买入 [EV-000001]。")
        findings = self.run_check(zh=zh2)
        self.assertEqual(
            {f["code"] for f in findings},
            {"CMP_PROHIBITED_RATING", "CMP_PERSONALIZED_ADVICE"},
        )
        self.assertTrue(all(f["language"] == "zh" and f["severity"] == "BLOCKER" for f in findings))

    def test_accumulate_reduce_context(self):
        # "reduce costs" is not rating wording
        en = draft_with_extra("en", "summary", "We reduce costs through scale [EV-000001].")
        self.assertEqual(self.run_check(en=en), [])

        # "reduce rating" is rating wording
        en = draft_with_extra("en", "summary", "We have a reduce rating on the shares [EV-000001].")
        findings = self.run_check(en=en)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        self.assertEqual(findings[0]["language"], "en")
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertIn("reduce", findings[0]["observation"].lower())

        # "Rating: Accumulate" is rating wording
        en = draft_with_extra("en", "summary", "Rating: Accumulate [EV-000001].")
        findings = self.run_check(en=en)
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        self.assertEqual(findings[0]["language"], "en")
        self.assertIn("accumulate", findings[0]["observation"].lower())

    def test_catalyst_term_anywhere(self):
        zh = draft_with_extra("zh", "business", "产品发布可能成为催化剂 [EV-000001]。")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_CATALYST_TERM"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "zh")
        self.assertEqual(findings[0]["location"], {"artifact": "draft.zh.md", "anchor": "§business"})

        en = draft_with_extra("en", "business", "Product launches are potential Catalysts [EV-000001].")
        findings = self.run_check(en=en)
        self.assertEqual([f["code"] for f in findings], ["CMP_CATALYST_TERM"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "wording")
        self.assertEqual(findings[0]["language"], "en")
        self.assertEqual(findings[0]["location"], {"artifact": "draft.en.md", "anchor": "§business"})

        # singular "catalyst" is caught as well
        en2 = draft_with_extra("en", "industry", "A single catalyst could change demand [EV-000001].")
        findings = self.run_check(en=en2)
        self.assertEqual([f["code"] for f in findings], ["CMP_CATALYST_TERM"])

    def test_personalized_negation_not_flagged(self):
        zh = draft_with_extra("zh", "summary", "本报告不建议您重仓 [EV-000001]。")
        en = draft_with_extra("en", "summary", "We do not think you should buy these shares [EV-000001].")
        self.assertEqual(self.run_check(zh=zh, en=en), [])

    def test_negation_does_not_leak_across_sentences(self):
        self.assertEqual(
            [h["word"] for h in find_prohibited_words("不构成投资建议。建议买入", RATING_WORDS_ZH)],
            ["建议买入"],
        )
        self.assertEqual(
            [h["word"] for h in find_prohibited_words("Not investment advice. Overweight.", RATING_WORDS_EN, case_insensitive=True)],
            ["overweight"],
        )
        # a rating sentence right after the zh disclaimer must still be flagged
        sections = build_sections("zh", CONFIG)
        sections["appendix"] += "\n建议买入该公司 [EV-000001]。"
        findings = self.run_check(zh=render_sections(sections, "zh"))
        self.assertEqual([f["code"] for f in findings], ["CMP_PROHIBITED_RATING"])
        self.assertEqual(findings[0]["language"], "zh")

    def test_target_price_label_missing_flagged(self):
        sections = build_sections("zh", CONFIG)
        sections["valuation"] = sections["valuation"].replace(f"{tp_label('zh')}。", "")
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_TARGET_PRICE_LABEL_MISSING"])
        finding = findings[0]
        self.assertEqual(finding["severity"], "BLOCKER")
        self.assertEqual(finding["category"], "target_price")
        self.assertEqual(finding["language"], "zh")
        self.assertEqual(finding["location"], {"artifact": "draft.zh.md", "anchor": "§valuation"})

    def test_target_price_label_far_flagged(self):
        sections = build_sections("zh", CONFIG)
        filler = "\n".join(["估值区间需要结合多种显式假设进行交叉验证 [EV-000001]。"] * 10)
        sections["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "演示性目标价 {{FIG:FIG-TARGET-PRICE}} [EV-000001]。\n"
            f"{filler}\n"
            f"{tp_label('zh')}。"
        )
        zh = render_sections(sections, "zh")
        occ = zh.find("{{FIG:FIG-TARGET-PRICE}}")
        label_pos = zh.find(tp_label("zh"))
        self.assertGreater(label_pos - occ, 250)

        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual([f["code"] for f in findings], ["CMP_TARGET_PRICE_LABEL_MISSING"])
        self.assertEqual(findings[0]["severity"], "BLOCKER")
        self.assertEqual(findings[0]["category"], "target_price")
        self.assertEqual(findings[0]["language"], "zh")
        self.assertEqual(findings[0]["location"]["anchor"], "§valuation")

    def test_target_price_placeholder_missing_in_valuation_flagged(self):
        sections = build_sections("zh", CONFIG)
        sections["valuation"] = (
            "估值方法采用现金流折现与可比参照 [EV-000001]。\n"
            "| 情景 | 假设 | 说明 |\n"
            "| --- | --- | --- |\n"
            "| 基准 | 显式假设 [EV-000001] | 区间中值 [EV-000001] |"
        )
        zh = render_sections(sections, "zh")
        findings = self.run_check(zh=zh)
        assert_finding_shape(self, findings)
        self.assertEqual(
            sorted(f["code"] for f in findings),
            ["CMP_BILINGUAL_TARGET_PRICE_MISMATCH", "CMP_TARGET_PRICE_UNBOUND"],
        )
        by_code = {f["code"]: f for f in findings}
        unbound = by_code["CMP_TARGET_PRICE_UNBOUND"]
        self.assertEqual(unbound["severity"], "BLOCKER")
        self.assertEqual(unbound["category"], "target_price")
        self.assertEqual(unbound["language"], "zh")
        self.assertEqual(unbound["location"], {"artifact": "draft.zh.md", "anchor": "§valuation"})
        bilingual = by_code["CMP_BILINGUAL_TARGET_PRICE_MISMATCH"]
        self.assertEqual(bilingual["severity"], "BLOCKER")
        self.assertEqual(bilingual["category"], "bilingual")
        self.assertEqual(bilingual["language"], "both")
        self.assertEqual(bilingual["location"]["artifact"], "draft.both")


if __name__ == "__main__":
    unittest.main(verbosity=2)
