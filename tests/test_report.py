"""Deterministic tests for ``app.tools.report`` (bilingual zh/en renderer).

Run from the project root:

    python -X utf8 -m unittest tests.test_report -v

All fixtures below are synthetic demo data (not live evidence).
"""

from __future__ import annotations

import html
import unittest

from app.tools.docparse import SECTION_KEYS, title_for
from app.tools.report import (
    display_evidence_labels_html,
    format_evidence_display,
    render_markdown_body,
    render_memo_html,
)

# ---------------------------------------------------------------------------
# Synthetic fixtures
# ---------------------------------------------------------------------------

FIGURES = {
    "FIG-REV": {
        "figure_id": "FIG-REV",
        "display": "1,234.5 万元（演示）",
        "value": 1234.5,
        "unit": "万元",
    },
    "FIG-TARGET-PRICE": {
        "figure_id": "FIG-TARGET-PRICE",
        "display": "88.00 元（演示性）",
        "value": 88.0,
        "unit": "元",
    },
}

CIT1 = '<a class="citation" href="#ev-000001" data-evidence-id="EV-000001">[EV-001]</a>'
CIT2 = '<a class="citation" href="#ev-000002" data-evidence-id="EV-000002">[EV-002]</a>'
REV_SPAN = '<span class="figure" data-figure-id="FIG-REV">1,234.5 万元（演示）</span>'
TP_SPAN = (
    '<span class="figure" data-figure-id="FIG-TARGET-PRICE">88.00 元（演示性）</span>'
)

ZH_DISCLAIMER = (
    "仅用于课程/研究演示，不构成投资建议、买卖要约或任何保证；"
    "与示例公司无关联、未受其委托；基于截至 as_of 的公开信息。"
)
EN_DISCLAIMER = (
    "For course/research demonstration only. Not investment advice or an offer. "
    "Not affiliated with or commissioned by Example Corp."
)
CONFIG = {"disclaimers": {"zh": ZH_DISCLAIMER, "en": EN_DISCLAIMER}}

ZH_MD = """\
<!-- template anchor: summary (must not be rendered) -->
## summary 摘要
示例公司提供全功能 GPU [EV-000001]，**核心模式**为芯片与软件栈 [EV-000002]。
{{FIG:FIG-REV}} 为演示性收入读数 [EV-000001]。
<script>alert("zh")</script>

## business 商业模式与产品
- MUSA 架构
- 全功能 GPU
* 软件栈

## industry 行业与竞争
> 需求受国产替代推动 [EV-000002]。

## financials 财务分析
{{FIG:FIG-REV}} 为报告期收入（演示口径）。

| 指标 | 数值 |
|---|---|
| 收入 | {{FIG:FIG-REV}} |
| 毛利率 | **45.0%** |

## valuation 估值与目标价
演示性目标价为 {{FIG:FIG-TARGET-PRICE}}，课程演示性模型输出，不构成投资建议 [EV-000001]。
1. 熊市情景
2. 基准情景
3. 牛市情景

### 敏感性
`raw **code**` 保持代码样式。<!-- trailing comment must vanish -->

## risks 风险与反方观点
风险包括研发投入与供应链不确定性 [EV-000002]。

## appendix 附录
来源：公开披露 [EV-000001]。
"""

EN_MD = """\
<!-- template anchor: summary (must not be rendered) -->
## summary Summary
Example Corp designs full-function GPUs [EV-000001], with a **software stack** as a core pillar [EV-000002].
{{FIG:FIG-REV}} is an illustrative revenue figure [EV-000001].
<script>alert("en")</script>

## business Business & Products
- MUSA architecture
- Full-function GPU
* Software stack

## industry Industry & Competition
> Demand benefits from localisation [EV-000002].

## financials Financial Analysis
{{FIG:FIG-REV}} is the illustrative reported revenue.

| Metric | Value |
|---|---|
| Revenue | {{FIG:FIG-REV}} |
| Gross margin | **45.0%** |

## valuation Valuation & Target Price
The illustrative target price is {{FIG:FIG-TARGET-PRICE}}, an illustrative model output for course demonstration only; not investment advice [EV-000002].
1. Bear scenario
2. Base scenario
3. Bull scenario

### Sensitivity
`raw **code**` stays literal in code.<!-- trailing comment must vanish -->

## risks Risks & Counterarguments
Risks include R&D intensity and supply-chain uncertainty [EV-000001].

## appendix Appendix
Sources: public disclosures [EV-000002].
"""


def sample_evidence_index() -> dict:
    return {
        "evidence_items": [
            {
                "evidence_id": "EV-000001",
                "quote": "收入 <b>增长</b> & 毛利改善",
                "source_id": "SRC-001",
                "locator": {"page": 12, "note": "MD&A"},
                "available_at": "2026-09-30",
                "published_at": "2026-09-29",
                "source_url": "https://example.com/report?a=1&b=2",
            },
            {
                "evidence_id": "EV-000002",
                "quote": 'Second "quote" with <script>alert(1)</script>',
                "source_id": "SRC-002",
                "locator": "p. 3",
                "available_at": "2026-09-28",
                "source_url": "javascript:alert(1)",
            },
            {
                "evidence_id": "EV-000003",
                "quote": "Invalid URL evidence",
                "source_id": "SRC-003",
                "locator": {"page": 4},
                "available_at": "2026-09-27",
                "source_url": "data:text/html,<script>alert(1)</script>",
            },
        ]
    }


def _evidence_item(html_doc: str, ev_id: str) -> str:
    start = html_doc.index(f'<li id="{ev_id.lower()}">')
    end = html_doc.index("</li>", start)
    return html_doc[start:end]


# ---------------------------------------------------------------------------
# render_markdown_body
# ---------------------------------------------------------------------------


class TestRenderMarkdownBody(unittest.TestCase):
    def test_zh_sample_structure_and_inline_rendering(self):
        body = render_markdown_body(ZH_MD, lang="zh", figures_by_id=FIGURES)

        # Body fragment only (no document wrapper).
        self.assertNotIn("<!DOCTYPE", body)
        self.assertNotIn("<html", body)
        self.assertNotIn("<head", body)
        self.assertNotIn("<body", body)

        # HTML comments are stripped; source HTML is escaped.
        self.assertNotIn("template anchor", body)
        self.assertNotIn("trailing comment", body)
        self.assertNotIn("<!--", body)
        self.assertIn('&lt;script&gt;alert("zh")&lt;/script&gt;', body)
        self.assertNotIn("<script", body)
        self.assertNotIn("</script>", body)

        # All 7 required sections appear in fixed order and are closed.
        self.assertEqual(body.count('<section class="memo-section"'), len(SECTION_KEYS))
        self.assertEqual(body.count("</section>"), len(SECTION_KEYS))
        positions = [
            body.index(f'<section class="memo-section" id="{key}">')
            for key in SECTION_KEYS
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertIn(
            '<section class="memo-section" id="summary"><h2>摘要</h2>', body
        )
        self.assertIn(
            '<section class="memo-section" id="business"><h2>商业模式与产品</h2>',
            body,
        )
        self.assertIn(
            "</section>\n<section class=\"memo-section\" id=\"industry\">", body
        )
        self.assertTrue(body.endswith("</section>"))

        # Figure placeholders resolved to display spans (paragraph + table).
        self.assertIn(REV_SPAN, body)
        self.assertIn(TP_SPAN, body)
        self.assertEqual(body.count('data-figure-id="FIG-REV"'), 3)
        self.assertEqual(body.count('data-figure-id="FIG-TARGET-PRICE"'), 1)

        # Citations rendered as anchors with lowercase fragment ids.
        self.assertIn(CIT1, body)
        self.assertIn(CIT2, body)
        self.assertEqual(body.count(CIT1), 4)
        self.assertEqual(body.count(CIT2), 3)

        # No unresolved placeholders / raw tokens outside generated anchors.
        stripped = (
            body.replace(CIT1, "")
            .replace(CIT2, "")
            .replace("<code>raw **code**</code>", "")
        )
        self.assertNotIn("{{FIG", body)
        self.assertNotIn("{{", body)
        self.assertNotIn("[EV-", stripped)
        self.assertNotIn("**", stripped)

        # Inline bold, list groups, blockquote, headings, code spans.
        self.assertIn("<strong>核心模式</strong>", body)
        self.assertIn("<ul><li>MUSA 架构</li><li>全功能 GPU</li><li>软件栈</li></ul>", body)
        self.assertIn(
            "<ol><li>熊市情景</li><li>基准情景</li><li>牛市情景</li></ol>", body
        )
        self.assertIn(
            f"<blockquote><p>需求受国产替代推动 {CIT2}。</p></blockquote>", body
        )
        self.assertIn("<h3>敏感性</h3>", body)
        self.assertIn("<code>raw **code**</code>", body)
        self.assertNotIn("<strong>code</strong>", body)
        self.assertNotIn("<p>###", body)

        # GFM pipe table.
        self.assertIn(
            '<table class="figure-table"><thead><tr><th>指标</th><th>数值</th></tr></thead><tbody>',
            body,
        )
        self.assertIn(f"<tr><td>收入</td><td>{REV_SPAN}</td></tr>", body)
        self.assertIn(
            "<tr><td>毛利率</td><td><strong>45.0%</strong></td></tr>", body
        )
        self.assertIn("</tbody></table>", body)

        # No evidence index unless supplied.
        self.assertNotIn("evidence-index", body)

    def test_en_sample_structure_and_inline_rendering(self):
        body = render_markdown_body(EN_MD, lang="en", figures_by_id=FIGURES)

        self.assertEqual(body.count('<section class="memo-section"'), len(SECTION_KEYS))
        self.assertEqual(body.count("</section>"), len(SECTION_KEYS))
        positions = [
            body.index(f'<section class="memo-section" id="{key}">')
            for key in SECTION_KEYS
        ]
        self.assertEqual(positions, sorted(positions))

        self.assertIn('<section class="memo-section" id="summary"><h2>Summary</h2>', body)
        self.assertIn(
            '<section class="memo-section" id="business"><h2>Business &amp; Products</h2>',
            body,
        )
        self.assertIn(
            '<section class="memo-section" id="valuation"><h2>Valuation &amp; Target Price</h2>',
            body,
        )
        self.assertIn(
            '<section class="memo-section" id="risks"><h2>Risks &amp; Counterarguments</h2>',
            body,
        )

        self.assertIn(REV_SPAN, body)
        self.assertIn(TP_SPAN, body)
        self.assertIn(CIT1, body)
        self.assertIn(CIT2, body)
        self.assertIn("<strong>software stack</strong>", body)
        self.assertIn("<strong>45.0%</strong>", body)
        self.assertIn(
            "<ul><li>MUSA architecture</li><li>Full-function GPU</li><li>Software stack</li></ul>",
            body,
        )
        self.assertIn(
            "<ol><li>Bear scenario</li><li>Base scenario</li><li>Bull scenario</li></ol>",
            body,
        )
        self.assertIn(
            f"<blockquote><p>Demand benefits from localisation {CIT2}.</p></blockquote>",
            body,
        )
        self.assertIn(
            '<table class="figure-table"><thead><tr><th>Metric</th><th>Value</th></tr></thead><tbody>',
            body,
        )
        self.assertIn("<code>raw **code**</code>", body)
        self.assertNotIn("<strong>code</strong>", body)
        self.assertIn('&lt;script&gt;alert("en")&lt;/script&gt;', body)
        self.assertNotIn("<script", body)
        self.assertNotIn("trailing comment", body)
        self.assertNotIn("{{FIG", body)
        stripped = (
            body.replace(CIT1, "")
            .replace(CIT2, "")
            .replace("<code>raw **code**</code>", "")
        )
        self.assertNotIn("[EV-", stripped)
        self.assertNotIn("**", stripped)

    def test_default_localized_titles_when_omitted(self):
        md_zh = (
            "## summary\n\n正文 [EV-000001]。\n\n"
            "## valuation\n\n目标价 {{FIG:FIG-TARGET-PRICE}}。\n\n"
            "## appendix\n\n附录。\n"
        )
        body_zh = render_markdown_body(md_zh, lang="zh", figures_by_id=FIGURES)
        self.assertIn(
            '<section class="memo-section" id="summary"><h2>摘要</h2>', body_zh
        )
        self.assertIn(
            '<section class="memo-section" id="valuation"><h2>估值与目标价</h2>',
            body_zh,
        )
        self.assertIn(
            '<section class="memo-section" id="appendix"><h2>附录</h2>', body_zh
        )

        md_en = (
            "## summary\n\nBody [EV-000001].\n\n"
            "## valuation\n\nTarget {{FIG:FIG-TARGET-PRICE}}.\n\n"
            "## appendix\n\nNotes.\n"
        )
        body_en = render_markdown_body(md_en, lang="en", figures_by_id=FIGURES)
        for key in ("summary", "valuation", "appendix"):
            expected = html.escape(title_for(key, "en"), quote=False)
            self.assertIn(
                f'<section class="memo-section" id="{key}"><h2>{expected}</h2>',
                body_en,
            )
        self.assertIn("<h2>Summary</h2>", body_en)
        self.assertIn("Valuation &amp; Target Price", body_en)

        # Explicit title after the key is preserved (leading separators trimmed).
        md_title = "## summary - Key Takeaways\n\nText.\n"
        body_title = render_markdown_body(md_title, lang="en", figures_by_id={})
        self.assertIn(
            '<section class="memo-section" id="summary"><h2>Key Takeaways</h2>',
            body_title,
        )
        md_title_zh = "## business：核心业务\n\n正文。\n"
        body_title_zh = render_markdown_body(md_title_zh, lang="zh", figures_by_id={})
        self.assertIn(
            '<section class="memo-section" id="business"><h2>核心业务</h2>',
            body_title_zh,
        )

    def test_h1_closes_section_and_h3_stays_inside_section(self):
        md = (
            "## summary\n\nA [EV-000001].\n\n"
            "# Top Title\n\nAfter.\n\n"
            "## business 商业模式\n\nB.\n\n### Sub Heading\n\nC.\n"
        )
        body = render_markdown_body(md, lang="zh", figures_by_id=FIGURES)
        self.assertEqual(body.count('<section class="memo-section"'), 2)
        self.assertEqual(body.count("</section>"), 2)
        self.assertIn("</section>\n<h1>Top Title</h1>\n<p>After.</p>", body)
        biz_start = body.index('<section class="memo-section" id="business">')
        h3_pos = body.index("<h3>Sub Heading</h3>")
        self.assertLess(biz_start, h3_pos)
        # business section is the last one and closes after the h3 + paragraph
        self.assertLess(h3_pos, body.rindex("</section>"))
        self.assertTrue(body.endswith("</section>"))

    def test_paragraphs_are_joined_and_protected_tokens_work_with_bold(self):
        md = (
            "## summary\n\n"
            "line one [EV-000001]\n"
            "line two\n"
            "line three {{FIG:FIG-REV}}\n\n"
            "second para\n\n"
            "**Fact [EV-000001]** in bold\n"
        )
        body = render_markdown_body(md, lang="en", figures_by_id=FIGURES)
        self.assertIn(
            f"<p>line one {CIT1} line two line three {REV_SPAN}</p>", body
        )
        self.assertIn("<p>second para</p>", body)
        self.assertIn(f"<p><strong>Fact {CIT1}</strong> in bold</p>", body)

        # Figure placeholder inside an H2 title resolves to a display span.
        md_heading = "## valuation 目标价 {{FIG:FIG-TARGET-PRICE}}\n\ntext\n"
        body_heading = render_markdown_body(
            md_heading, lang="zh", figures_by_id=FIGURES
        )
        self.assertIn(
            '<section class="memo-section" id="valuation"><h2>目标价 '
            + TP_SPAN
            + "</h2>",
            body_heading,
        )

        # Lowercase citation tags are normalised to canonical uppercase ids.
        body_lower = render_markdown_body(
            "## summary\n\nText [ev-000009].\n", lang="en", figures_by_id={}
        )
        self.assertIn(
            '<a class="citation" href="#ev-000009" data-evidence-id="EV-000009">[EV-009]</a>',
            body_lower,
        )

    def test_table_pipe_escaping_and_non_table_pipe_text(self):
        md = (
            "## financials\n\n"
            "| Col | Note |\n"
            "| --- | --- |\n"
            "| A | x \\| y |\n"
            "| B | a \\| b |\n\n"
            "No table: a | b | c\n"
        )
        body = render_markdown_body(md, lang="en", figures_by_id=FIGURES)
        self.assertEqual(body.count("<table"), 1)
        self.assertIn(
            "<thead><tr><th>Col</th><th>Note</th></tr></thead><tbody>", body
        )
        self.assertIn("<tr><td>A</td><td>x | y</td></tr>", body)
        self.assertIn("<tr><td>B</td><td>a | b</td></tr>", body)
        self.assertIn("</tbody></table>", body)
        self.assertIn("<p>No table: a | b | c</p>", body)

        # Colon alignment markers are accepted; rows with fewer cells are padded.
        md_align = "| Metric | Value |\n|:---|---:|\n| Revenue | {{FIG:FIG-REV}} |\n"
        body_align = render_markdown_body(
            "## financials\n\n" + md_align, lang="zh", figures_by_id=FIGURES
        )
        self.assertIn(
            '<table class="figure-table"><thead><tr><th>Metric</th><th>Value</th></tr></thead>',
            body_align,
        )
        self.assertIn(f"<tr><td>Revenue</td><td>{REV_SPAN}</td></tr>", body_align)

    def test_fenced_code_block_is_escaped_without_inline_processing(self):
        md = (
            "## appendix 附录\n\n"
            "```html\n"
            "<script>alert(1)</script>\n"
            "**bold** stays literal\n"
            "```\n\n"
            "After.\n"
        )
        body = render_markdown_body(md, lang="zh", figures_by_id=FIGURES)
        self.assertIn(
            "<pre><code>&lt;script&gt;alert(1)&lt;/script&gt;\n**bold** stays literal</code></pre>",
            body,
        )
        self.assertNotIn("<script>", body)
        self.assertNotIn("<strong>bold</strong>", body)
        self.assertIn("</code></pre>\n<p>After.</p>", body)

    def test_unknown_figure_raises_value_error(self):
        with self.assertRaises(ValueError) as ctx:
            render_markdown_body(
                "## summary\n\n值 {{FIG:FIG-MISSING}}。\n",
                lang="zh",
                figures_by_id=FIGURES,
            )
        self.assertIn("unknown figure: FIG-MISSING", str(ctx.exception))

        with self.assertRaisesRegex(ValueError, r"unknown figure: FIG-NOPE"):
            render_markdown_body(
                "| A | B |\n|---|---|\n| x | {{FIG:FIG-NOPE}} |\n",
                lang="en",
                figures_by_id=FIGURES,
            )

        with self.assertRaisesRegex(ValueError, r"unknown figure: FIG-HEAD"):
            render_markdown_body(
                "## valuation 目标 {{FIG:FIG-HEAD}}\n\ntext\n",
                lang="zh",
                figures_by_id=FIGURES,
            )

    def test_malformed_placeholders_and_citation_tokens_raise(self):
        bad_markdowns = [
            "## summary\n\n{{FIG:}}\n",
            "## summary\n\n{{FIG:FIG-REV\n",
            "## summary\n\n{{fig:FIG-REV}}\n",
            "## summary\n\n{{FIG-REV}}\n",
            "## summary\n\n前缀 {{ FIG:FIG-REV}} 后缀\n",
            "## summary\n\n`{{FIG:FIG-REV}}`\n",
            "## summary\n\n```\n{{FIG:FIG-REV}}\n```\n",
            "## summary\n\n[EV-000001\n",
            "## summary\n\n[EV-]\n",
        ]
        for md in bad_markdowns:
            with self.subTest(md=md):
                with self.assertRaises(ValueError):
                    render_markdown_body(md, lang="en", figures_by_id=FIGURES)

    def test_figure_input_may_be_dict_list_or_registry_wrapper(self):
        list_figures = [
            {
                "figure_id": "FIG-REV",
                "display": "999 万元（列表）",
                "value": 999,
                "unit": "万元",
            },
            {
                "figure_id": "FIG-TARGET-PRICE",
                "display": "77 元（列表）",
                "value": 77,
                "unit": "元",
            },
        ]
        md = (
            "## financials\n\n收入 {{FIG:FIG-REV}}。\n\n"
            "## valuation\n\n目标价 {{FIG:FIG-TARGET-PRICE}}。\n"
        )
        body = render_markdown_body(md, lang="zh", figures_by_id=list_figures)
        self.assertIn(
            '<span class="figure" data-figure-id="FIG-REV">999 万元（列表）</span>',
            body,
        )
        self.assertIn(
            '<span class="figure" data-figure-id="FIG-TARGET-PRICE">77 元（列表）</span>',
            body,
        )

        body_wrapped = render_markdown_body(
            "## valuation\n\n目标价 {{FIG:FIG-TARGET-PRICE}}。\n",
            lang="zh",
            figures_by_id={"figures": list_figures},
        )
        self.assertIn("77 元（列表）", body_wrapped)

        # Missing display falls back to value + unit.
        body_fallback = render_markdown_body(
            "## financials\n\n占比 {{FIG:FIG-PCT}}。\n",
            lang="zh",
            figures_by_id={"FIG-PCT": {"value": 12.5, "unit": "%"}},
        )
        self.assertIn(
            '<span class="figure" data-figure-id="FIG-PCT">12.5%</span>',
            body_fallback,
        )

    def test_lang_normalization_and_rejection(self):
        body = render_markdown_body("## summary\n\n正文。\n", lang="zh-CN", figures_by_id={})
        self.assertIn("<h2>摘要</h2>", body)
        body_en = render_markdown_body("## summary\n\nText.\n", lang="en-US", figures_by_id={})
        self.assertIn("<h2>Summary</h2>", body_en)

        for bad_lang in ("fr", "", None, 123):
            with self.subTest(lang=bad_lang):
                with self.assertRaises(ValueError):
                    render_markdown_body("## summary\n\nText.\n", lang=bad_lang, figures_by_id={})
                with self.assertRaises(ValueError):
                    render_memo_html(
                        "## summary\n\nText.\n", lang=bad_lang, meta={}, figures_by_id={}
                    )

    def test_evidence_index_appended_after_body(self):
        body = render_markdown_body(
            ZH_MD,
            lang="zh",
            figures_by_id=FIGURES,
            evidence_index=sample_evidence_index(),
        )
        # Draft's open appendix section must be closed before the index section.
        idx_pos = body.index('<section class="evidence-index" id="evidence-index">')
        self.assertTrue(body[:idx_pos].rstrip().endswith("</section>"))
        self.assertGreater(idx_pos, body.index('id="appendix"'))
        self.assertIn(
            '<section class="evidence-index" id="evidence-index"><h2>证据索引（自动生成）</h2><ol>',
            body,
        )
        self.assertIn("</ol></section>", body)
        self.assertTrue(body.endswith("</ol></section>"))

        # Citation targets exist for every cited evidence id.
        for ev_id in ("EV-000001", "EV-000002"):
            self.assertIn(f'<li id="{ev_id.lower()}">', body)

        ev1 = _evidence_item(body, "EV-000001")
        self.assertIn("<strong>[EV-001]</strong>", ev1)
        self.assertIn(
            '<span class="evidence-quote">收入 &lt;b&gt;增长&lt;/b&gt; &amp; 毛利改善</span>',
            ev1,
        )
        self.assertIn("SRC-001", ev1)
        # Compact JSON locator, HTML-escaped.
        self.assertIn('{"page":12,"note":"MD&amp;A"}', ev1)
        self.assertIn("2026-09-30", ev1)
        self.assertIn(
            '<a class="evidence-source" href="https://example.com/report?a=1&amp;b=2" rel="noopener noreferrer">来源链接</a>',
            ev1,
        )

        # Unsafe URLs are omitted entirely (no link, no URL text).
        ev2 = _evidence_item(body, "EV-000002")
        self.assertIn("SRC-002", ev2)
        self.assertIn("p. 3", ev2)
        self.assertIn("2026-09-28", ev2)
        self.assertIn(
            'Second "quote" with &lt;script&gt;alert(1)&lt;/script&gt;', ev2
        )
        self.assertNotIn("<a ", ev2)
        self.assertNotIn("javascript:", body)
        self.assertNotIn("data:text/html", body)
        self.assertNotIn("<script", body)
        ev3 = _evidence_item(body, "EV-000003")
        self.assertNotIn("<a ", ev3)
        self.assertIn('{"page":4}', ev3)

        # English index title / link text.
        body_en = render_markdown_body(
            "## appendix\n\nNotes.\n",
            lang="en",
            figures_by_id={},
            evidence_index=sample_evidence_index(),
        )
        self.assertIn("<h2>Evidence Index (auto-generated)</h2>", body_en)
        self.assertIn(">Source link</a>", body_en)
        self.assertIn('<li id="ev-000001"><strong>[EV-001]</strong>', body_en)

        # None -> no index section at all.
        body_none = render_markdown_body(
            "## appendix\n\nNotes.\n", lang="en", figures_by_id={}, evidence_index=None
        )
        self.assertNotIn("evidence-index", body_none)

        # Visible evidence labels use compact IDs; anchors/data attributes stay canonical.
        self.assertEqual(format_evidence_display("EV-000001"), "EV-001")
        self.assertEqual(format_evidence_display("EV-000123"), "EV-123")
        self.assertEqual(format_evidence_display("EV-123456"), "EV-123456")
        legacy = (
            '<a class="citation" href="#ev-000001" data-evidence-id="EV-000001">[EV-000001]</a>'
            '<li id="ev-000002"><strong>[EV-000002]</strong>'
        )
        fixed = display_evidence_labels_html(legacy)
        self.assertIn('href="#ev-000001" data-evidence-id="EV-000001">[EV-001]</a>', fixed)
        self.assertIn('<li id="ev-000002"><strong>[EV-002]</strong>', fixed)
        self.assertNotIn("[EV-000001]", fixed)


# ---------------------------------------------------------------------------
# render_memo_html
# ---------------------------------------------------------------------------


class TestRenderMemoHtml(unittest.TestCase):
    def test_zh_complete_document_live_mode(self):
        meta = {
            "project": "evident-research",
            "company_name": "摩尔线程",
            "ticker": "688795.SH",
            "as_of": "2026-09-30",
            "mode": "LIVE",
            "round": 2,
            "status": "AWAITING_APPROVAL",
            # Non-whitelisted keys must never reach the rendered document.
            "api_key": "sk-test-secret-must-not-leak",
            "artifact_path": r"C:\secret\path\key.pem",
        }
        doc = render_memo_html(
            ZH_MD,
            lang="zh",
            meta=meta,
            figures_by_id=FIGURES,
            evidence_index=sample_evidence_index(),
            config=CONFIG,
        )

        self.assertTrue(doc.startswith("<!DOCTYPE html>\n<html lang=\"zh-CN\">"))
        self.assertIn('<meta charset="utf-8">', doc)
        self.assertIn('name="viewport"', doc)
        self.assertIn(
            "<title>iAnal 研究备忘录 — 摩尔线程 (688795.SH) — as_of 2026-09-30</title>",
            doc,
        )
        self.assertIn('<h1 class="memo-title">证据锚定公司研究备忘录</h1>', doc)
        self.assertIn('<div class="memo-project">项目：evident-research</div>', doc)
        self.assertIn(
            '<p class="memo-meta">摩尔线程 · 688795.SH · as_of=2026-09-30</p>', doc
        )

        # Badges: language, mandatory disclosure, mode, round, status.
        self.assertIn(
            '<span class="badge badge-disclosure">课程演示 · 不构成投资建议</span>', doc
        )
        self.assertIn('<span class="badge badge-mode badge-mode-live">LIVE</span>', doc)
        self.assertIn("第 2 轮</span>", doc)
        self.assertIn("AWAITING_APPROVAL</span>", doc)

        # Approved config disclaimer appears (header + footer).
        self.assertGreaterEqual(doc.count(ZH_DISCLAIMER), 2)
        self.assertIn('<p class="header-disclaimer">', doc)
        footer = doc.split('<footer class="memo-footer">', 1)[1]
        self.assertIn(ZH_DISCLAIMER, footer)

        # Inline print-friendly CSS.
        style = doc.split("<style>", 1)[1].split("</style>", 1)[0]
        self.assertIn("@media print", style)
        self.assertIn("max-width: 960px", style)
        for selector in (
            ".memo-header",
            ".badge",
            ".figure",
            ".citation",
            ".evidence-index",
            "table.figure-table",
            ".memo-footer",
            "break-inside: avoid",
        ):
            self.assertIn(selector, style)
        self.assertNotIn("display: none", style.replace(" ", ""))

        # Body content + appended evidence index.
        self.assertIn(
            '<section class="memo-section" id="summary"><h2>摘要</h2>', doc
        )
        self.assertIn(REV_SPAN, doc)
        self.assertIn(TP_SPAN, doc)
        self.assertIn(
            '<a class="citation" href="#ev-000001" data-evidence-id="EV-000001">[EV-001]</a>',
            doc,
        )
        self.assertIn(
            '<section class="evidence-index" id="evidence-index"><h2>证据索引（自动生成）</h2><ol>',
            doc,
        )
        self.assertIn('<li id="ev-000001"><strong>[EV-001]</strong>', doc)
        self.assertIn("&lt;script&gt;alert(\"zh\")&lt;/script&gt;", doc)

        # Ordering and closure.
        self.assertLess(doc.index("<header"), doc.index("<main"))
        self.assertLess(doc.index('class="evidence-index"'), doc.index("<footer"))
        self.assertTrue(doc.strip().endswith("</html>"))
        self.assertEqual(doc.count("</html>"), 1)

        # Safety: no raw script, no unresolved placeholders, no leaked meta.
        self.assertNotIn("<script", doc)
        self.assertNotIn("{{FIG:", doc)
        self.assertNotIn("sk-test-secret-must-not-leak", doc)
        self.assertNotIn("secret", doc)
        self.assertNotIn("key.pem", doc)

    def test_en_static_mode_and_disclaimers(self):
        meta = {
            "project": "evident-research",
            "company_name": "Moore Threads",
            "ticker": "688795.SH",
            "as_of": "2026-09-30",
            "mode": "STATIC",
            "disclaimer": "Custom meta disclaimer for demo only.",
        }
        doc = render_memo_html(
            EN_MD,
            lang="en",
            meta=meta,
            figures_by_id=FIGURES,
            evidence_index=sample_evidence_index(),
            config=CONFIG,
        )

        self.assertTrue(doc.startswith("<!DOCTYPE html>\n<html lang=\"en\">"))
        self.assertIn(
            "<title>iAnal Research Memo — Moore Threads (688795.SH) — as_of 2026-09-30</title>",
            doc,
        )
        self.assertIn(
            '<h1 class="memo-title">Evidence-Anchored Company Research Memo</h1>', doc
        )
        self.assertIn('<div class="memo-project">Project: evident-research</div>', doc)
        self.assertIn(
            '<span class="badge badge-disclosure">Course demo · Not investment advice</span>',
            doc,
        )
        self.assertIn(
            '<span class="badge badge-mode badge-mode-static">STATIC 回放，非实时</span>',
            doc,
        )
        self.assertNotIn(">LIVE</span>", doc)
        self.assertNotIn("课程演示 · 不构成投资建议", doc)

        # Both the config disclaimer and meta disclaimer appear; footer has both.
        self.assertIn(EN_DISCLAIMER, doc)
        self.assertIn("Custom meta disclaimer for demo only.", doc)
        footer = doc.split('<footer class="memo-footer">', 1)[1]
        self.assertIn(EN_DISCLAIMER, footer)
        self.assertIn("Custom meta disclaimer for demo only.", footer)

        self.assertIn(
            '<section class="memo-section" id="valuation"><h2>Valuation &amp; Target Price</h2>',
            doc,
        )
        self.assertIn(
            '<section class="evidence-index" id="evidence-index"><h2>Evidence Index (auto-generated)</h2><ol>',
            doc,
        )
        self.assertIn(">Source link</a>", doc)
        self.assertIn('<li id="ev-000001"><strong>[EV-001]</strong>', doc)
        self.assertIn("@media print", doc)
        self.assertNotIn("{{FIG:", doc)
        self.assertNotIn("<script", doc)
        self.assertTrue(doc.strip().endswith("</html>"))

    def test_mode_badges(self):
        md = "## summary 摘要\n\n正文。\n"
        cases = [
            ("LIVE", '<span class="badge badge-mode badge-mode-live">LIVE</span>'),
            ("live", '<span class="badge badge-mode badge-mode-live">LIVE</span>'),
            (
                "RECORDED-REFERENCE",
                '<span class="badge badge-mode badge-mode-recorded-reference">RECORDED-REFERENCE</span>',
            ),
            (
                "recorded_reference",
                '<span class="badge badge-mode badge-mode-recorded-reference">RECORDED-REFERENCE</span>',
            ),
            (
                "STATIC",
                '<span class="badge badge-mode badge-mode-static">STATIC 回放，非实时</span>',
            ),
            (
                "static",
                '<span class="badge badge-mode badge-mode-static">STATIC 回放，非实时</span>',
            ),
        ]
        for mode, expected_badge in cases:
            with self.subTest(mode=mode):
                doc = render_memo_html(
                    md, lang="zh", meta={"mode": mode}, figures_by_id={}
                )
                self.assertIn(expected_badge, doc)
                # Disclosure badge is always present regardless of mode.
                self.assertIn(
                    '<span class="badge badge-disclosure">课程演示 · 不构成投资建议</span>',
                    doc,
                )

        doc_no_mode = render_memo_html(md, lang="zh", meta={}, figures_by_id={})
        header = doc_no_mode.split('<header class="memo-header">', 1)[1].split(
            "</header>", 1
        )[0]
        self.assertNotIn("badge-mode", header)

    def test_degrades_gracefully_with_missing_meta(self):
        doc_zh = render_memo_html(
            "## summary\n\n仅正文。\n", lang="zh", meta={}, figures_by_id={}
        )
        self.assertIn('<html lang="zh-CN">', doc_zh)
        self.assertIn("<title>iAnal 研究备忘录</title>", doc_zh)
        self.assertIn('<h1 class="memo-title">证据锚定公司研究备忘录</h1>', doc_zh)
        self.assertIn(
            '<span class="badge badge-disclosure">课程演示 · 不构成投资建议</span>',
            doc_zh,
        )
        self.assertIn(
            '<p class="disclaimer disclaimer-fallback">课程演示 · 不构成投资建议</p>',
            doc_zh,
        )
        header = doc_zh.split('<header class="memo-header">', 1)[1].split(
            "</header>", 1
        )[0]
        self.assertNotIn("memo-project", header)
        self.assertNotIn("memo-meta", header)
        self.assertNotIn("header-disclaimer", header)
        self.assertNotIn("badge-mode", header)
        self.assertNotIn("None", doc_zh)

        doc_en = render_memo_html(
            "## appendix\n\nNotes.\n", lang="en", meta={}, figures_by_id={}
        )
        self.assertIn('<html lang="en">', doc_en)
        self.assertIn("<title>iAnal Research Memo</title>", doc_en)
        self.assertIn(
            '<h1 class="memo-title">Evidence-Anchored Company Research Memo</h1>',
            doc_en,
        )
        self.assertIn(
            '<p class="disclaimer disclaimer-fallback">Course demo · Not investment advice</p>',
            doc_en,
        )
        self.assertIn(
            '<section class="memo-section" id="appendix"><h2>Appendix</h2>', doc_en
        )
        self.assertNotIn("None", doc_en)
        self.assertNotIn('<section class="evidence-index"', doc_en)
        self.assertNotIn('id="evidence-index"', doc_en)

        # Meta with only as_of / company still renders partial title pieces.
        doc_partial = render_memo_html(
            "## summary Summary\n\nText.\n",
            lang="en",
            meta={"company_name": "Moore Threads"},
            figures_by_id={},
        )
        self.assertIn("<title>iAnal Research Memo — Moore Threads</title>", doc_partial)
        self.assertIn('<p class="memo-meta">Moore Threads</p>', doc_partial)

    def test_meta_values_are_escaped_in_header_title_and_footer(self):
        meta = {
            "project": "A&B <script>x</script>",
            "company_name": "示例 <公司> & Co",
            "ticker": "688795.SH",
            "as_of": "2026-09-30",
            "round": 1,
            "status": "<b>LIVE</b>",
            "disclaimer": "免责 <script>bad()</script> & 说明",
        }
        doc = render_memo_html(
            "## summary 摘要\n\n正文。\n",
            lang="zh",
            meta=meta,
            figures_by_id={},
            config={"disclaimers": {"zh": "配置免责 <i>x</i>", "en": "EN only"}},
        )
        self.assertNotIn("<script", doc)
        self.assertNotIn("<公司>", doc)
        self.assertNotIn("<b>LIVE</b>", doc)
        self.assertNotIn("<i>x</i>", doc)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", doc)
        self.assertIn("<title>iAnal 研究备忘录 — 示例 &lt;公司&gt; &amp; Co (688795.SH) — as_of 2026-09-30</title>", doc)
        self.assertIn("项目：A&amp;B &lt;script&gt;x&lt;/script&gt;", doc)
        self.assertIn("&lt;b&gt;LIVE&lt;/b&gt;</span>", doc)
        self.assertIn("免责 &lt;script&gt;bad()&lt;/script&gt; &amp; 说明", doc)
        self.assertIn("配置免责 &lt;i&gt;x&lt;/i&gt;", doc)
        self.assertNotIn("EN only", doc)

    def test_figures_list_accepted_by_memo_renderer(self):
        list_figures = [
            {"figure_id": "FIG-REV", "display": "555 万元（列表）", "value": 555, "unit": "万元"},
            {"figure_id": "FIG-TARGET-PRICE", "display": "66 元（列表）", "value": 66, "unit": "元"},
        ]
        doc = render_memo_html(
            "## financials\n\n收入 {{FIG:FIG-REV}}。\n\n"
            "## valuation\n\n目标价 {{FIG:FIG-TARGET-PRICE}}。\n",
            lang="zh",
            meta={"project": "evident-research", "as_of": "2026-09-30"},
            figures_by_id=list_figures,
        )
        self.assertIn(
            '<span class="figure" data-figure-id="FIG-REV">555 万元（列表）</span>', doc
        )
        self.assertIn(
            '<span class="figure" data-figure-id="FIG-TARGET-PRICE">66 元（列表）</span>',
            doc,
        )
        self.assertNotIn("{{FIG:", doc)

        with self.assertRaises(ValueError) as ctx:
            render_memo_html(
                "## financials\n\n收入 {{FIG:FIG-UNKNOWN}}。\n",
                lang="zh",
                meta={},
                figures_by_id=list_figures,
            )
        self.assertIn("unknown figure: FIG-UNKNOWN", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
