"""P2 deterministic tests for app.tools.evidence and app.tools.pit (stdlib unittest only).

Run from the project root:
    python -X utf8 -m unittest tests.test_evidence_pit -v

All quotes, URLs, dates and values are SYNTHETIC fixtures created under a
temporary directory; no real company financial figures are used.
"""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from app.tools.evidence import (
    check_evidence,
    dedupe_evidence,
    evidence_set_hash,
    excerpt_search_text,
    normalize_text,
    quote_hash,
)
from app.tools.pit import check_pit

LONG_QUOTE = "长" * 160
OVERSIZE_QUOTE = "超" * 170

EXCERPT_1 = (
    "# SRC-TEST-01 — Synthetic test excerpt\n"
    "\n"
    "| 字段 | 值 |\n"
    "|---|---|\n"
    "| source_id | `SRC-TEST-01` |\n"
    "| doc_type | annual_report |\n"
    "| fiscal_period | FY2025 |\n"
    "| published_at | 2026-04-26 |\n"
    "| available_at | 2026-04-27 |\n"
    "| source_url | https://example.test/src-test-01 |\n"
    "\n"
    "## 短摘录\n"
    "\n"
    "> 这是第一条短引文。\n"
    "\n"
    "> 这是第二条短引文，包含 空格 与更多内容。\n"
    "\n"
    "> 跨行引文第一段\n"
    "> 跨行引文第二段\n"
    "\n"
    "> 第三条短引文：合成测试数据 123。\n"
    "\n"
    f"> {LONG_QUOTE}\n"
    "\n"
    f"> {OVERSIZE_QUOTE}\n"
)

EXCERPT_2 = (
    "# SRC-TEST-02 — Synthetic update excerpt\n"
    "\n"
    "> 更新来源的合成短引文，仅用于时点测试。\n"
)


class _Fixture:
    """Shared synthetic workspace (sources_by_id + excerpt files + helpers)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.rel1 = "data/sources/SRC-TEST-01.md"
        self.rel2 = "data/updates/SRC-TEST-02.md"
        self.src1 = self._write_source(
            self.rel1,
            EXCERPT_1,
            source_id="SRC-TEST-01",
            source_url="https://example.test/src-test-01",
            published_at="2026-04-26",
            available_at="2026-04-27",
            doc_type="annual_report",
            fiscal_period="FY2025",
        )
        self.src2 = self._write_source(
            self.rel2,
            EXCERPT_2,
            source_id="SRC-TEST-02",
            source_url="https://example.test/src-test-02",
            published_at="2026-10-28",
            available_at="2026-10-29",
            doc_type="quarterly_report",
            fiscal_period="2026Q3",
        )
        self.sources = {"SRC-TEST-01": self.src1, "SRC-TEST-02": self.src2}

    def _write_source(
        self,
        rel: str,
        text: str,
        *,
        source_id: str,
        source_url: str,
        published_at: str,
        available_at: str,
        doc_type: str,
        fiscal_period: str,
    ) -> dict:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = text.encode("utf-8")
        path.write_bytes(raw)
        return {
            "source_id": source_id,
            "excerpt_file": rel,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw),
            "source_url": source_url,
            "published_at": published_at,
            "available_at": available_at,
            "doc_type": doc_type,
            "fiscal_period": fiscal_period,
        }

    def make_item(self, source_id: str = "SRC-TEST-01", **overrides) -> dict:
        # Unknown source ids reuse SRC-TEST-01 metadata so only the source_id is wrong.
        src = self.sources.get(source_id, self.src1)
        quote = (
            "更新来源的合成短引文，仅用于时点测试。"
            if source_id == "SRC-TEST-02"
            else "这是第一条短引文。"
        )
        item = {
            "evidence_id": "EV-000001",
            "source_id": source_id,
            "doc_type": src["doc_type"],
            "fiscal_period": src["fiscal_period"],
            "origin": "public",
            "source_url": src["source_url"],
            "locator": {"section": "合成段落", "anchor": "测试行 1"},
            "quote": quote,
            "published_at": src["published_at"],
            "available_at": src["available_at"],
            "source_sha256": src["sha256"],
            "is_estimate": False,
        }
        item.update(overrides)
        if "quote_hash" not in overrides:
            final_quote = item.get("quote")
            item["quote_hash"] = (
                quote_hash(final_quote) if isinstance(final_quote, str) and final_quote else ""
            )
        return item

    def make_evidence(self, items=None, **overrides) -> dict:
        if items is None:
            items = [self.make_item()]
        doc = {"substep": "evidence", "evidence_items": items, "gaps": []}
        doc.update(overrides)
        return doc

    def make_assumptions(self, assumptions=None) -> dict:
        if assumptions is None:
            assumptions = [
                {
                    "assumption_id": "ASM-01",
                    "text": "合成假设文本。",
                    "basis": "EV-000001",
                    "is_estimate": True,
                },
                {
                    "assumption_id": "ASM-02",
                    "text": "Second synthetic assumption.",
                    "basis": "合成公开摘录依据",
                    "is_estimate": True,
                },
            ]
        return {"substep": "model", "assumptions": assumptions, "data_gaps": []}

    def codes(self, findings: list[dict]) -> list[str]:
        return [f["code"] for f in findings]

    def assert_finding_shape(self, finding: dict, *, category: str, artifacts: set[str]) -> None:
        self.assertIsInstance(finding, dict)
        for key in (
            "code",
            "severity",
            "category",
            "location",
            "observation",
            "required_fix",
            "acceptance_check",
        ):
            self.assertIn(key, finding)
        self.assertIn(finding["severity"], {"BLOCKER", "MAJOR"})
        self.assertEqual(finding["category"], category)
        loc = finding["location"]
        self.assertEqual(set(loc), {"artifact", "anchor"})
        self.assertIn(loc["artifact"], artifacts)
        self.assertIsInstance(loc["anchor"], str)
        self.assertTrue(loc["anchor"].strip())
        for key in ("code", "observation", "required_fix", "acceptance_check"):
            self.assertIsInstance(finding[key], str)
            self.assertTrue(finding[key].strip())
        self.assertIsInstance(finding.get("evidence_refs", []), list)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


class TestEvidenceHelpers(unittest.TestCase):
    def test_normalize_text_collapses_whitespace_and_unicode_spaces(self):
        raw = "  第一条\u00a0短引文。\r\n\t第二行\u3000内容  "
        self.assertEqual(normalize_text(raw), "第一条 短引文。 第二行 内容")
        self.assertEqual(normalize_text(" a\t\t b \n c "), "a b c")
        self.assertEqual(normalize_text(""), "")
        self.assertEqual(normalize_text(None), "")

    def test_excerpt_search_text_strips_blockquote_markers_and_normalizes(self):
        raw = (
            "| source_id | `SRC-TEST-01` |\r\n"
            "\r\n"
            "> 引用一\r\n"
            ">  引用二\r\n"
            "   > 缩进引用三\r\n"
            "普通行保留\r\n"
            "> 引用四\u00a0末尾\r\n"
        )
        text = excerpt_search_text(raw)
        self.assertIn("引用一 引用二 缩进引用三", text)
        self.assertIn("普通行保留", text)
        self.assertIn("| source_id | `SRC-TEST-01` |", text)
        self.assertIn("引用四 末尾", text)
        self.assertNotIn(">", text)
        self.assertNotIn("\n", text)
        self.assertEqual(excerpt_search_text(None), "")

    def test_quote_hash_is_sha256_of_normalized_text(self):
        quote_a = "这是\u00a0第一条\n短引文。  "
        quote_b = "这是 第一条 短引文。"
        self.assertEqual(normalize_text(quote_a), normalize_text(quote_b))
        self.assertEqual(quote_hash(quote_a), quote_hash(quote_b))
        expected = "sha256:" + hashlib.sha256("这是 第一条 短引文。".encode("utf-8")).hexdigest()
        self.assertEqual(quote_hash(quote_a), expected)
        self.assertNotEqual(quote_hash(quote_a), quote_hash("这是第一条短引文。"))


# ---------------------------------------------------------------------------
# check_evidence (G-EVD-01)
# ---------------------------------------------------------------------------


class TestCheckEvidence(_Fixture, unittest.TestCase):
    def test_valid_evidence_doc_passes(self):
        doc = self.make_evidence(
            [
                self.make_item(),
                self.make_item(
                    evidence_id="EV-000002",
                    quote="第三条短引文：合成测试数据 123。",
                    locator="p2 / 合成表 第 1 行",
                ),
                self.make_item(evidence_id="EV-000003", quote=LONG_QUOTE, locator=["合成段落", "测试行 3"]),
            ]
        )
        self.assertEqual(check_evidence(doc, self.sources, self.root), [])

    def test_optional_fields_and_empty_quote_hash_allowed(self):
        item = self.make_item()
        item.pop("doc_type")
        item.pop("fiscal_period")
        item.pop("quote_hash")
        item["derived_from"] = ["EV-000099"]
        self.assertEqual(check_evidence(self.make_evidence([item]), self.sources, self.root), [])
        for qh in (None, "", "   "):
            with self.subTest(quote_hash=qh):
                doc = self.make_evidence([self.make_item(quote_hash=qh)])
                self.assertEqual(check_evidence(doc, self.sources, self.root), [])

    def test_quote_matching_normalizes_whitespace_and_newlines(self):
        items = [
            self.make_item(evidence_id="EV-000001", quote="  这是第一条短引文。\n"),
            self.make_item(
                evidence_id="EV-000002",
                quote="这是第二条短引文，包含\u3000空格   与更多内容。",
            ),
            self.make_item(evidence_id="EV-000003", quote="跨行引文第一段\r\n跨行引文第二段"),
        ]
        # quote_hash is computed from each raw variant => hash and match share normalization
        self.assertEqual(items[1]["quote_hash"], quote_hash("这是第二条短引文，包含 空格 与更多内容。"))
        self.assertEqual(check_evidence(self.make_evidence(items), self.sources, self.root), [])

    def test_finding_shape(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(source_id="SRC-NOPE")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["SOURCE_UNKNOWN"])
        f = findings[0]
        self.assertEqual(f["severity"], "BLOCKER")
        self.assertEqual(f["location"], {"artifact": "evidence.json", "anchor": "EV-000001"})
        self.assertEqual(f["evidence_refs"], ["EV-000001"])
        self.assertEqual(
            set(f),
            {
                "code",
                "severity",
                "category",
                "location",
                "observation",
                "required_fix",
                "acceptance_check",
                "evidence_refs",
            },
        )
        self.assert_finding_shape(f, category="evidence", artifacts={"evidence.json"})

    def test_unknown_source_and_missing_source_id_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(source_id="SRC-UNKNOWN-99")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["SOURCE_UNKNOWN"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")

        item = self.make_item()
        item.pop("source_id")
        findings = check_evidence(self.make_evidence([item]), self.sources, self.root)
        self.assertEqual(self.codes(findings), ["SOURCE_ID_MISSING"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")

    def test_missing_or_empty_locator_flagged(self):
        for locator in ("", "   ", {}, [], None):
            with self.subTest(locator=locator):
                findings = check_evidence(
                    self.make_evidence([self.make_item(locator=locator)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["LOCATOR_MISSING"])
        item = self.make_item()
        item.pop("locator")
        self.assertEqual(
            self.codes(check_evidence(self.make_evidence([item]), self.sources, self.root)),
            ["LOCATOR_MISSING"],
        )

    def test_quote_not_in_excerpt_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(quote="这是第一条长引文。")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["QUOTE_NOT_FOUND"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")
        self.assertIn("SRC-TEST-01", findings[0]["observation"])

        # missing / blank / non-string quote
        for quote in ("", "   ", None):
            with self.subTest(quote=quote):
                findings = check_evidence(
                    self.make_evidence([self.make_item(quote=quote)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["QUOTE_MISSING"])

    def test_quote_too_long_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(quote=OVERSIZE_QUOTE)]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["QUOTE_TOO_LONG"])

        # 160 characters is allowed, custom lower limit is enforced
        doc = self.make_evidence(
            [self.make_item(evidence_id="EV-000001", quote=LONG_QUOTE)]
        )
        self.assertEqual(check_evidence(doc, self.sources, self.root), [])

        short_limit = self.make_evidence(
            [self.make_item(quote="第三条短引文：合成测试数据 123。")]
        )
        findings = check_evidence(short_limit, self.sources, self.root, max_quote_chars=10)
        self.assertEqual(self.codes(findings), ["QUOTE_TOO_LONG"])

    def test_wrong_source_url_flagged(self):
        for url in ("ftp://example.test/src-test-01", "not a url", "", None, "https://"):
            with self.subTest(url=url):
                findings = check_evidence(
                    self.make_evidence([self.make_item(source_url=url)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["SOURCE_URL_INVALID"])
        findings = check_evidence(
            self.make_evidence([self.make_item(source_url="https://example.test/other")]),
            self.sources,
            self.root,
        )
        self.assertEqual(self.codes(findings), ["SOURCE_URL_MISMATCH"])

    def test_wrong_source_sha256_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(source_sha256="0" * 64)]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["SOURCE_SHA256_MISMATCH"])
        for missing in ("", "   ", None):
            with self.subTest(source_sha256=missing):
                findings = check_evidence(
                    self.make_evidence([self.make_item(source_sha256=missing)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["SOURCE_SHA256_MISSING"])
        item = self.make_item()
        item.pop("source_sha256")
        self.assertEqual(
            self.codes(check_evidence(self.make_evidence([item]), self.sources, self.root)),
            ["SOURCE_SHA256_MISSING"],
        )

    def test_bad_or_mismatched_dates_flagged(self):
        cases = [
            ({"published_at": "2026-4-26"}, ["PUBLISHED_AT_INVALID"]),
            ({"published_at": "2026-02-30"}, ["PUBLISHED_AT_INVALID"]),
            ({"published_at": "20260426"}, ["PUBLISHED_AT_INVALID"]),
            ({"published_at": None}, ["PUBLISHED_AT_INVALID"]),
            ({"available_at": "20260427"}, ["AVAILABLE_AT_INVALID"]),
            ({"available_at": "2026-13-01"}, ["AVAILABLE_AT_INVALID"]),
            ({"published_at": "2026-04-25"}, ["PUBLISHED_AT_MISMATCH"]),
            ({"available_at": "2026-04-28"}, ["AVAILABLE_AT_MISMATCH"]),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                findings = check_evidence(
                    self.make_evidence([self.make_item(**overrides)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), expected)
        for field in ("published_at", "available_at"):
            item = self.make_item()
            item.pop(field)
            with self.subTest(missing=field):
                findings = check_evidence(self.make_evidence([item]), self.sources, self.root)
                self.assertEqual(self.codes(findings), [f"{field.upper()}_INVALID"])

    def test_duplicate_evidence_id_flagged(self):
        doc = self.make_evidence(
            [
                self.make_item(evidence_id="EV-000001"),
                self.make_item(evidence_id="EV-000001", quote="第三条短引文：合成测试数据 123。"),
            ]
        )
        findings = check_evidence(doc, self.sources, self.root)
        self.assertEqual(self.codes(findings), ["EVIDENCE_ID_DUPLICATE"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")
        # identical repeat (same id and quote) only reports the duplicate id
        repeat = self.make_evidence([self.make_item(), self.make_item()])
        self.assertEqual(self.codes(check_evidence(repeat, self.sources, self.root)), ["EVIDENCE_ID_DUPLICATE"])

    def test_duplicate_quote_flagged(self):
        doc = self.make_evidence(
            [
                self.make_item(evidence_id="EV-000001"),
                self.make_item(evidence_id="EV-000002", quote="  这是第一条短引文。\n"),
            ]
        )
        findings = check_evidence(doc, self.sources, self.root)
        self.assertEqual(self.codes(findings), ["DUPLICATE_QUOTE"])
        f = findings[0]
        self.assertEqual(f["location"]["anchor"], "EV-000002")
        self.assertIn("duplicate quote; merge", f["observation"])
        self.assertIn("EV-000001", f["observation"])
        # same normalized quote from a different source is not a duplicate
        other = self.make_item(
            evidence_id="EV-000002",
            source_id="SRC-TEST-02",
            quote="这是第一条短引文。",
            quote_hash=quote_hash("这是第一条短引文。"),
        )
        # (quote is absent from SRC-TEST-02's excerpt => only QUOTE_NOT_FOUND, not DUPLICATE_QUOTE)
        doc2 = self.make_evidence([self.make_item(evidence_id="EV-000001"), other])
        self.assertEqual(self.codes(check_evidence(doc2, self.sources, self.root)), ["QUOTE_NOT_FOUND"])

    def test_non_public_origin_flagged(self):
        for origin in ("private", "Public", None, ""):
            with self.subTest(origin=origin):
                findings = check_evidence(
                    self.make_evidence([self.make_item(origin=origin)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["ORIGIN_NOT_PUBLIC"])
        item = self.make_item()
        item.pop("origin")
        self.assertEqual(
            self.codes(check_evidence(self.make_evidence([item]), self.sources, self.root)),
            ["ORIGIN_NOT_PUBLIC"],
        )

    def test_missing_or_non_boolean_is_estimate_flagged(self):
        item = self.make_item()
        item.pop("is_estimate")
        findings = check_evidence(self.make_evidence([item]), self.sources, self.root)
        self.assertEqual(self.codes(findings), ["IS_ESTIMATE_INVALID"])
        self.assertEqual(findings[0]["severity"], "MAJOR")
        for value in ("false", 0, 1, None):
            with self.subTest(is_estimate=value):
                findings = check_evidence(
                    self.make_evidence([self.make_item(is_estimate=value)]), self.sources, self.root
                )
                self.assertEqual(self.codes(findings), ["IS_ESTIMATE_INVALID"])

    def test_doc_type_and_fiscal_period_mismatch_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(doc_type="news_article")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["DOC_TYPE_MISMATCH"])
        self.assertEqual(findings[0]["severity"], "MAJOR")
        findings = check_evidence(
            self.make_evidence([self.make_item(fiscal_period="FY2024")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["FISCAL_PERIOD_MISMATCH"])

    def test_bad_quote_hash_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(quote_hash="sha256:" + "0" * 64)]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["QUOTE_HASH_MISMATCH"])
        findings = check_evidence(
            self.make_evidence([self.make_item(quote_hash=123)]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["QUOTE_HASH_INVALID"])

    def test_bad_evidence_id_and_derived_from_flagged(self):
        findings = check_evidence(
            self.make_evidence([self.make_item(evidence_id="EV-1")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["EVIDENCE_ID_INVALID"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-1")
        item = self.make_item()
        item.pop("evidence_id")
        findings = check_evidence(self.make_evidence([item]), self.sources, self.root)
        self.assertEqual(self.codes(findings), ["EVIDENCE_ID_INVALID"])
        self.assertEqual(findings[0]["location"]["anchor"], "evidence_items")

        findings = check_evidence(
            self.make_evidence([self.make_item(derived_from="EV-000002")]), self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["DERIVED_FROM_INVALID"])

    def test_tampered_or_missing_excerpt_flagged(self):
        excerpt_path = self.root / self.rel1
        original = excerpt_path.read_bytes()
        try:
            # same-length byte edit => size_bytes matches, sha256 differs
            tampered = original.replace(
                "这是第一条短引文。".encode("utf-8"), "这是第一条长引文。".encode("utf-8")
            )
            self.assertEqual(len(tampered), len(original))
            self.assertNotEqual(tampered, original)
            excerpt_path.write_bytes(tampered)
            findings = check_evidence(self.make_evidence(), self.sources, self.root)
            self.assertEqual(self.codes(findings), ["EXCERPT_TAMPERED"])
            self.assertIn("sha256", findings[0]["observation"])
            self.assertNotIn("size_bytes", findings[0]["observation"])
            self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")

            # appended bytes => size_bytes differs (and sha256 differs)
            excerpt_path.write_bytes(original + b"\n> extra\n")
            findings = check_evidence(self.make_evidence(), self.sources, self.root)
            self.assertEqual(self.codes(findings), ["EXCERPT_TAMPERED"])
            self.assertIn("size_bytes", findings[0]["observation"])

            # deleted excerpt file
            excerpt_path.unlink()
            findings = check_evidence(self.make_evidence(), self.sources, self.root)
            self.assertEqual(self.codes(findings), ["EXCERPT_FILE_MISSING"])
        finally:
            excerpt_path.write_bytes(original)
        self.assertEqual(check_evidence(self.make_evidence(), self.sources, self.root), [])

    def test_excerpt_path_outside_root_or_absolute_rejected(self):
        outside = dict(self.src1, excerpt_file="../outside.md")
        findings = check_evidence(self.make_evidence(), {"SRC-TEST-01": outside}, self.root)
        self.assertEqual(self.codes(findings), ["EXCERPT_FILE_INVALID"])
        absolute = dict(self.src1, excerpt_file=str(self.root / self.rel1))
        findings = check_evidence(self.make_evidence(), {"SRC-TEST-01": absolute}, self.root)
        self.assertEqual(self.codes(findings), ["EXCERPT_FILE_INVALID"])

    def test_incomplete_manifest_entry_flagged(self):
        incomplete = dict(self.src1)
        incomplete.pop("excerpt_file")
        findings = check_evidence(self.make_evidence(), {"SRC-TEST-01": incomplete}, self.root)
        self.assertEqual(self.codes(findings), ["MANIFEST_SOURCE_INCOMPLETE"])
        self.assertIn("excerpt_file", findings[0]["observation"])
        for field in ("source_url", "published_at", "available_at", "sha256", "size_bytes"):
            with self.subTest(missing=field):
                broken = dict(self.src1)
                broken.pop(field)
                findings = check_evidence(self.make_evidence(), {"SRC-TEST-01": broken}, self.root)
                self.assertEqual(self.codes(findings), ["MANIFEST_SOURCE_INCOMPLETE"])
                self.assertIn(field, findings[0]["observation"])

    def test_malformed_inputs_return_findings_without_raising(self):
        cases = [
            (None, "EVIDENCE_DOC_INVALID"),
            ("evidence", "EVIDENCE_DOC_INVALID"),
            ([], "EVIDENCE_DOC_INVALID"),
            ({}, "EVIDENCE_ITEMS_INVALID"),
            ({"evidence_items": "nope"}, "EVIDENCE_ITEMS_INVALID"),
            ({"evidence_items": []}, "EVIDENCE_ITEMS_EMPTY"),
            ({"evidence_items": [1, "x", None]}, "EVIDENCE_ITEM_INVALID"),
        ]
        for doc, expected in cases:
            with self.subTest(doc=doc):
                findings = check_evidence(doc, self.sources, self.root)
                self.assertTrue(findings)
                self.assertIn(expected, self.codes(findings))
                for f in findings:
                    self.assert_finding_shape(f, category="evidence", artifacts={"evidence.json"})

        findings = check_evidence(
            {"evidence_items": [self.make_item(), "bad"]}, self.sources, self.root
        )
        self.assertEqual(self.codes(findings), ["EVIDENCE_ITEM_INVALID"])

        self.assertEqual(
            self.codes(check_evidence(self.make_evidence(), None, self.root)), ["SOURCE_UNKNOWN"]
        )
        self.assertEqual(
            self.codes(check_evidence(self.make_evidence(), {"SRC-TEST-01": "oops"}, self.root)),
            ["MANIFEST_SOURCE_INVALID"],
        )
        self.assertEqual(
            self.codes(check_evidence(self.make_evidence(), self.sources, None)),
            ["EXCERPT_FILE_INVALID"],
        )


# ---------------------------------------------------------------------------
# dedupe_evidence + evidence_set_hash
# ---------------------------------------------------------------------------


class TestDedupeAndHash(_Fixture, unittest.TestCase):
    def test_evidence_set_hash_is_stable_and_order_independent(self):
        a = self.make_item(evidence_id="EV-000001", quote="这是第一条短引文。")
        b = self.make_item(evidence_id="EV-000002", quote="第三条短引文：合成测试数据 123。")
        doc_ab = self.make_evidence([a, b])
        doc_ba = self.make_evidence([copy.deepcopy(b), copy.deepcopy(a)])
        h1 = evidence_set_hash(doc_ab)
        self.assertTrue(h1.startswith("sha256:"))
        self.assertEqual(len(h1), len("sha256:") + 64)
        self.assertEqual(h1, evidence_set_hash(doc_ba))
        self.assertEqual(h1, evidence_set_hash(copy.deepcopy(doc_ab)))

        # missing/blank quote_hash falls back to quote_hash(quote)
        a_no_hash = copy.deepcopy(a)
        a_no_hash.pop("quote_hash")
        b_blank_hash = copy.deepcopy(b)
        b_blank_hash["quote_hash"] = ""
        self.assertEqual(evidence_set_hash(self.make_evidence([a_no_hash, b_blank_hash])), h1)

        expected_rows = sorted(
            [
                {
                    "evidence_id": "EV-000001",
                    "source_id": "SRC-TEST-01",
                    "quote_hash": quote_hash(a["quote"]),
                },
                {
                    "evidence_id": "EV-000002",
                    "source_id": "SRC-TEST-01",
                    "quote_hash": quote_hash(b["quote"]),
                },
            ],
            key=lambda row: (row["evidence_id"], row["source_id"], row["quote_hash"]),
        )
        payload = json.dumps(
            expected_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        self.assertEqual(h1, "sha256:" + hashlib.sha256(payload).hexdigest())

    def test_evidence_set_hash_changes_when_items_change(self):
        base_item = self.make_item()
        base = evidence_set_hash(self.make_evidence([base_item]))
        changed_quote = self.make_item(quote="第三条短引文：合成测试数据 123。")
        self.assertNotEqual(base, evidence_set_hash(self.make_evidence([changed_quote])))
        changed_source = self.make_item(
            source_id="SRC-TEST-02",
            quote=base_item["quote"],
            quote_hash=base_item["quote_hash"],
        )
        self.assertNotEqual(base, evidence_set_hash(self.make_evidence([changed_source])))
        changed_hash = self.make_item(quote_hash="sha256:" + "0" * 64)
        self.assertNotEqual(base, evidence_set_hash(self.make_evidence([changed_hash])))
        extra = self.make_item(evidence_id="EV-000002", quote="第三条短引文：合成测试数据 123。")
        self.assertNotEqual(base, evidence_set_hash(self.make_evidence([base_item, extra])))
        changed_id = self.make_item(evidence_id="EV-000009")
        self.assertNotEqual(base, evidence_set_hash(self.make_evidence([changed_id])))

    def test_evidence_set_hash_tolerates_malformed_docs(self):
        empty_hash = "sha256:" + hashlib.sha256(b"[]").hexdigest()
        for doc in (None, {}, {"evidence_items": "nope"}, {"evidence_items": []}, [], "x"):
            with self.subTest(doc=doc):
                self.assertEqual(evidence_set_hash(doc), empty_hash)
        h = evidence_set_hash(
            {"evidence_items": [1, None, "x", {"evidence_id": "EV-000001"}]}
        )
        self.assertTrue(h.startswith("sha256:"))
        self.assertEqual(len(h), len("sha256:") + 64)

    def test_dedupe_evidence_merges_duplicate_quotes_without_mutating_input(self):
        q1 = "这是第一条短引文。"
        q3 = "第三条短引文：合成测试数据 123。"
        doc = self.make_evidence(
            [
                self.make_item(evidence_id="EV-000001", quote=q1),
                self.make_item(evidence_id="EV-000002", quote="  这是第一条短引文。\n"),
                self.make_item(evidence_id="EV-000003", quote=q3),
                self.make_item(evidence_id="EV-000004", quote=q1),
            ]
        )
        snapshot = copy.deepcopy(doc)
        merged = dedupe_evidence(doc)
        self.assertEqual(doc, snapshot)  # input untouched
        self.assertIsNot(merged, doc)
        items = merged["evidence_items"]
        self.assertEqual([it["evidence_id"] for it in items], ["EV-000001", "EV-000003"])
        self.assertEqual(items[0]["derived_from"], ["EV-000002", "EV-000004"])
        self.assertEqual(items[0]["quote"], q1)
        self.assertEqual(items[0]["quote_hash"], quote_hash(q1))
        self.assertNotIn("derived_from", items[1])
        # merged document passes G-EVD-01
        self.assertEqual(check_evidence(merged, self.sources, self.root), [])

    def test_dedupe_evidence_duplicate_id_keeps_first_and_records_alias(self):
        q1 = "这是第一条短引文。"
        q3 = "第三条短引文：合成测试数据 123。"
        doc = self.make_evidence(
            [
                self.make_item(evidence_id="EV-000001", quote=q1),
                self.make_item(evidence_id="EV-000001", quote=q3),
            ]
        )
        snapshot = copy.deepcopy(doc)
        merged = dedupe_evidence(doc)
        self.assertEqual(doc, snapshot)
        items = merged["evidence_items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["evidence_id"], "EV-000001")
        self.assertEqual(items[0]["quote"], q1)
        self.assertEqual(items[0]["aliases"], ["EV-000001"])
        self.assertEqual(check_evidence(merged, self.sources, self.root), [])

    def test_dedupe_evidence_keeps_same_quote_from_different_sources(self):
        item_a = self.make_item(evidence_id="EV-000001", source_id="SRC-TEST-01")
        item_b = self.make_item(
            evidence_id="EV-000002",
            source_id="SRC-TEST-02",
            quote=item_a["quote"],
            quote_hash=item_a["quote_hash"],
        )
        merged = dedupe_evidence(self.make_evidence([item_a, item_b]))
        self.assertEqual(
            [it["evidence_id"] for it in merged["evidence_items"]], ["EV-000001", "EV-000002"]
        )

    def test_dedupe_evidence_handles_malformed_input_without_mutating(self):
        for doc in (None, [], "x"):
            with self.subTest(doc=doc):
                self.assertEqual(dedupe_evidence(doc), {"evidence_items": []})
        self.assertEqual(dedupe_evidence({}), {"evidence_items": []})
        self.assertEqual(dedupe_evidence({"evidence_items": "nope"}), {"evidence_items": []})

        weird = {
            "evidence_items": [
                1,
                "two",
                None,
                {"evidence_id": "EV-000001", "source_id": "SRC-TEST-01", "quote": "q"},
            ]
        }
        snapshot = copy.deepcopy(weird)
        merged = dedupe_evidence(weird)
        self.assertEqual(weird, snapshot)
        self.assertEqual(merged["evidence_items"][:3], [1, "two", None])
        self.assertEqual(len(merged["evidence_items"]), 4)

        extra = {"substep": "evidence", "evidence_items": [self.make_item()], "gaps": ["g"]}
        merged_extra = dedupe_evidence(extra)
        self.assertEqual(merged_extra["gaps"], ["g"])
        self.assertEqual(merged_extra["substep"], "evidence")
        self.assertIsNot(merged_extra, extra)


# ---------------------------------------------------------------------------
# check_pit (G-PIT-01)
# ---------------------------------------------------------------------------


class TestCheckPit(_Fixture, unittest.TestCase):
    def test_valid_initial_run_passes(self):
        evidence = self.make_evidence([self.make_item()])
        assumptions = self.make_assumptions()
        self.assertEqual(
            check_pit(evidence, assumptions, "2026-09-30", {"SRC-TEST-01"}, self.sources), []
        )
        # as_of equal to available_at is allowed; list form for allowed_source_ids works
        self.assertEqual(
            check_pit(evidence, assumptions, "2026-04-27", ["SRC-TEST-01"], self.sources), []
        )
        # evidence presence is G-EVD-01's job; PIT accepts an empty evidence list
        self.assertEqual(
            check_pit({"evidence_items": []}, assumptions, "2026-09-30", {"SRC-TEST-01"}, self.sources),
            [],
        )

    def test_item_after_as_of_flagged(self):
        findings = check_pit(
            self.make_evidence(), self.make_assumptions(), "2026-04-26", {"SRC-TEST-01"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_AFTER_ASOF"])
        f = findings[0]
        self.assertEqual(f["severity"], "BLOCKER")
        self.assertEqual(f["location"], {"artifact": "evidence.json", "anchor": "EV-000001"})
        self.assertEqual(f["evidence_refs"], ["EV-000001"])
        for needle in ("EV-000001", "2026-04-27", "2026-04-26"):
            self.assertIn(needle, f["observation"])
        self.assert_finding_shape(f, category="pit", artifacts={"evidence.json"})

    def test_initial_run_post_cutoff_update_source_flagged(self):
        evidence = self.make_evidence([self.make_item(source_id="SRC-TEST-02")])
        assumptions = self.make_assumptions()
        findings = check_pit(evidence, assumptions, "2026-09-30", {"SRC-TEST-01"}, self.sources)
        self.assertEqual(
            sorted(self.codes(findings)),
            sorted(["PIT_SOURCE_NOT_ALLOWED", "PIT_AFTER_ASOF", "PIT_INITIAL_POST_CUTOFF"]),
        )
        for f in findings:
            self.assertEqual(f["location"]["anchor"], "EV-000001")
            self.assert_finding_shape(f, category="pit", artifacts={"evidence.json"})

        # whitelist and cutoff are independent checks
        findings2 = check_pit(
            evidence, assumptions, "2026-09-30", {"SRC-TEST-01", "SRC-TEST-02"}, self.sources
        )
        self.assertEqual(
            sorted(self.codes(findings2)), sorted(["PIT_AFTER_ASOF", "PIT_INITIAL_POST_CUTOFF"])
        )

    def test_update_run_with_post_cutoff_source_passes(self):
        evidence = self.make_evidence([self.make_item(source_id="SRC-TEST-02")])
        assumptions = self.make_assumptions()
        self.assertEqual(
            check_pit(
                evidence, assumptions, "2026-10-29", {"SRC-TEST-02"}, self.sources, is_update_run=True
            ),
            [],
        )
        # pre-cutoff sources remain usable in an update run
        mixed = self.make_evidence(
            [
                self.make_item(),
                self.make_item(source_id="SRC-TEST-02", evidence_id="EV-000002"),
            ]
        )
        self.assertEqual(
            check_pit(
                mixed,
                assumptions,
                "2026-10-29",
                {"SRC-TEST-01", "SRC-TEST-02"},
                self.sources,
                is_update_run=True,
            ),
            [],
        )
        # update runs still require available_at <= as_of
        findings = check_pit(
            evidence, assumptions, "2026-10-28", {"SRC-TEST-02"}, self.sources, is_update_run=True
        )
        self.assertEqual(self.codes(findings), ["PIT_AFTER_ASOF"])

    def test_missing_or_invalid_item_available_at_flagged(self):
        item = self.make_item()
        item.pop("available_at")
        findings = check_pit(
            self.make_evidence([item]), self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_AVAILABLE_AT_MISSING"])

        # manifest fallback still surfaces a time-travel violation when as_of precedes the source date
        findings = check_pit(
            self.make_evidence([item]), self.make_assumptions(), "2026-04-26", {"SRC-TEST-01"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_AVAILABLE_AT_MISSING", "PIT_AFTER_ASOF"])

        bad = self.make_item(available_at="2026/04/27")
        findings = check_pit(
            self.make_evidence([bad]), self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_AVAILABLE_AT_INVALID"])

        # no manifest entry to fall back to: still only the missing finding
        findings = check_pit(
            self.make_evidence([item]), self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, {}
        )
        self.assertEqual(self.codes(findings), ["PIT_AVAILABLE_AT_MISSING"])

    def test_bad_as_of_flagged(self):
        for bad in ("not-a-date", "2026-13-01", "20260930", "2026-9-30", None, "2026-02-30", 20260930):
            with self.subTest(as_of=bad):
                findings = check_pit(
                    self.make_evidence(), self.make_assumptions(), bad, {"SRC-TEST-01"}, self.sources
                )
                self.assertEqual(self.codes(findings), ["PIT_BAD_AS_OF"])
                f = findings[0]
                self.assertEqual(f["severity"], "BLOCKER")
                self.assertEqual(f["category"], "pit")
                self.assertEqual(f["location"], {"artifact": "evidence.json", "anchor": "as_of"})
                self.assert_finding_shape(f, category="pit", artifacts={"evidence.json"})

        # bad as_of does not hide independent cutoff violations or assumption findings
        findings = check_pit(
            self.make_evidence([self.make_item(source_id="SRC-TEST-02")]),
            {"assumptions": []},
            "not-a-date",
            {"SRC-TEST-02"},
            self.sources,
        )
        self.assertEqual(
            sorted(self.codes(findings)),
            sorted(["PIT_BAD_AS_OF", "PIT_INITIAL_POST_CUTOFF", "PIT_NO_ASSUMPTIONS"]),
        )

    def test_source_not_allowed_and_missing_source_id_flagged(self):
        findings = check_pit(
            self.make_evidence(), self.make_assumptions(), "2026-09-30", {"SRC-OTHER"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_SOURCE_NOT_ALLOWED"])
        self.assertEqual(findings[0]["location"]["anchor"], "EV-000001")

        item = self.make_item()
        item.pop("source_id")
        findings = check_pit(
            self.make_evidence([item]), self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, self.sources
        )
        self.assertEqual(self.codes(findings), ["PIT_SOURCE_ID_MISSING"])

    def test_assumption_not_estimate_flagged(self):
        evidence = self.make_evidence()
        for value in (False, None, "true", 1, 0):
            with self.subTest(is_estimate=value):
                assumptions = self.make_assumptions(
                    [
                        {
                            "assumption_id": "ASM-01",
                            "text": "合成假设。",
                            "basis": "EV-000001",
                            "is_estimate": value,
                        }
                    ]
                )
                findings = check_pit(
                    evidence, assumptions, "2026-09-30", {"SRC-TEST-01"}, self.sources
                )
                self.assertEqual(self.codes(findings), ["PIT_ASSUMPTION_NOT_ESTIMATE"])
                f = findings[0]
                self.assertEqual(f["category"], "pit")
                self.assertEqual(f["location"], {"artifact": "assumptions.json", "anchor": "ASM-01"})
                self.assertEqual(f["evidence_refs"], ["ASM-01"])
                self.assert_finding_shape(f, category="pit", artifacts={"assumptions.json"})

        # missing is_estimate key
        assumptions = self.make_assumptions(
            [{"assumption_id": "ASM-01", "text": "合成假设。", "basis": "EV-000001"}]
        )
        findings = check_pit(evidence, assumptions, "2026-09-30", {"SRC-TEST-01"}, self.sources)
        self.assertEqual(self.codes(findings), ["PIT_ASSUMPTION_NOT_ESTIMATE"])

    def test_empty_or_missing_assumptions_flagged(self):
        evidence = self.make_evidence()
        cases = [
            {"assumptions": []},
            {},
            {"assumptions": None},
            {"assumptions": "ASM-01"},
            None,
            [],
            "assumptions",
        ]
        for doc in cases:
            with self.subTest(doc=doc):
                findings = check_pit(evidence, doc, "2026-09-30", {"SRC-TEST-01"}, self.sources)
                self.assertEqual(self.codes(findings), ["PIT_NO_ASSUMPTIONS"])
                f = findings[0]
                self.assertEqual(f["category"], "pit")
                self.assertEqual(f["location"], {"artifact": "assumptions.json", "anchor": "assumptions"})
                self.assertIn(f["severity"], {"BLOCKER", "MAJOR"})
                self.assert_finding_shape(f, category="pit", artifacts={"assumptions.json"})

    def test_invalid_assumption_fields_flagged(self):
        evidence = self.make_evidence()
        base = {
            "assumption_id": "ASM-01",
            "text": "合成假设。",
            "basis": "EV-000001",
            "is_estimate": True,
        }
        cases = [
            (
                "assumption_id missing",
                {k: v for k, v in base.items() if k != "assumption_id"},
                ["PIT_ASSUMPTION_ID_INVALID"],
            ),
            ("assumption_id malformed", dict(base, assumption_id="ASM-1"), ["PIT_ASSUMPTION_ID_INVALID"]),
            ("assumption_id too long", dict(base, assumption_id="ASM-001"), ["PIT_ASSUMPTION_ID_INVALID"]),
            ("text missing", {k: v for k, v in base.items() if k != "text"}, ["PIT_ASSUMPTION_TEXT_MISSING"]),
            ("text blank", dict(base, text="   "), ["PIT_ASSUMPTION_TEXT_MISSING"]),
            ("basis missing", {k: v for k, v in base.items() if k != "basis"}, ["PIT_ASSUMPTION_BASIS_MISSING"]),
            ("basis blank", dict(base, basis=""), ["PIT_ASSUMPTION_BASIS_MISSING"]),
            ("assumption not object", "ASM-01", ["PIT_ASSUMPTION_INVALID"]),
        ]
        for label, asm, expected_codes in cases:
            with self.subTest(label=label):
                findings = check_pit(
                    evidence, self.make_assumptions([asm]), "2026-09-30", {"SRC-TEST-01"}, self.sources
                )
                self.assertEqual(self.codes(findings), expected_codes)
                for f in findings:
                    self.assert_finding_shape(f, category="pit", artifacts={"assumptions.json"})

        # duplicate assumption_id
        findings = check_pit(
            evidence,
            self.make_assumptions([dict(base), dict(base)]),
            "2026-09-30",
            {"SRC-TEST-01"},
            self.sources,
        )
        self.assertEqual(self.codes(findings), ["PIT_ASSUMPTION_ID_DUPLICATE"])
        self.assertEqual(findings[0]["location"]["anchor"], "ASM-01")

    def test_malformed_inputs_do_not_raise(self):
        item_no_date = self.make_item()
        item_no_date.pop("available_at")
        cases = [
            (None, None, "2026-09-30", None, None),
            ([], [], "2026-09-30", "SRC-TEST-01", []),
            ({"evidence_items": "nope"}, {"assumptions": "nope"}, "2026-09-30", 42, "not-a-dict"),
            (
                {"evidence_items": [1, None, "x", []]},
                {"assumptions": [1, None, "x"]},
                "2026-09-30",
                {"SRC-TEST-01"},
                {"SRC-TEST-01": "bad"},
            ),
            (
                {"evidence_items": [item_no_date]},
                self.make_assumptions(),
                "2026-09-30",
                {"SRC-TEST-01"},
                None,
            ),
        ]
        for evidence, assumptions, as_of, allowed, sources in cases:
            with self.subTest(as_of=as_of):
                findings = check_pit(evidence, assumptions, as_of, allowed, sources)
                self.assertIsInstance(findings, list)
                self.assertTrue(findings)
                for f in findings:
                    self.assert_finding_shape(
                        f, category="pit", artifacts={"evidence.json", "assumptions.json"}
                    )

        self.assertEqual(
            self.codes(
                check_pit(None, self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, self.sources)
            ),
            ["PIT_EVIDENCE_DOC_INVALID"],
        )
        self.assertEqual(
            self.codes(
                check_pit(
                    {"evidence_items": "x"}, self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, self.sources
                )
            ),
            ["PIT_EVIDENCE_ITEMS_INVALID"],
        )
        self.assertEqual(
            self.codes(
                check_pit(
                    {"evidence_items": ["x"]},
                    self.make_assumptions(),
                    "2026-09-30",
                    {"SRC-TEST-01"},
                    self.sources,
                )
            ),
            ["PIT_EVIDENCE_ITEM_INVALID"],
        )
        # item date comes from the item, so a missing sources_by_id is harmless
        self.assertEqual(
            self.codes(check_pit(self.make_evidence(), self.make_assumptions(), "2026-09-30", {"SRC-TEST-01"}, None)),
            [],
        )


if __name__ == "__main__":
    unittest.main()
