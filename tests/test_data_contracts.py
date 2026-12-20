"""P1 contract tests for iAnal / evident-research (standard library only).

Run: python -m unittest discover -s tests -v
These tests validate frozen data/config/policy/document contracts. They are
deterministic contract checks only; model/agent behavior tests come in P2+.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "companies" / "moore_threads"
UPDATE_DIR = ROOT / "data" / "updates" / "moore_2026q3"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class TestProjectSkeleton(unittest.TestCase):
    def test_required_top_level_files_exist(self):
        for rel in [
            "README.md",
            "task.md",
            "requirements.txt",
            ".env.example",
            ".gitignore",
            "docs/company-brief.md",
            "docs/architecture.md",
            "docs/roles-and-workflow.md",
            "docs/verification.md",
            "docs/owner-log.md",
            "scripts/smoke_llm.py",
            "prompts/orchestrator.md",
            "prompts/researcher.md",
            "prompts/reviewer.md",
            "prompts/writing_rubric.md",
            "references/review_rubric.md",
            "references/severity_policy.md",
            "references/prohibited_wording.md",
            "references/data_policy.md",
        ]:
            self.assertTrue((ROOT / rel).is_file(), f"missing required file: {rel}")

    def test_no_license_file(self):
        # D-02: public repo, no LICENSE added
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
            self.assertFalse((ROOT / name).exists(), f"{name} should not exist (D-02)")

    def test_gitignore_protects_secrets_and_runtime(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        lines = {ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")}
        for required in [".env", ".env.*", "!.env.example", "runs/", "data/raw/", ".venv/", "__pycache__/", ".pytest_cache/"]:
            self.assertIn(required, lines, f".gitignore must contain {required}")

    def test_env_example_uses_confirmed_go_route(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1", text)
        self.assertIn("LLM_MODEL=deepseek-v4.1-flash", text)
        self.assertIn("LLM_API_KEY=oc_sk_replace_with_your_key", text)
        self.assertIn("LLM_TIMEOUT_SECONDS=90", text)
        self.assertNotIn("Bearer oc_sk_", text)
        self.assertNotIn("sk-", text.replace("oc_sk_", ""))


class TestConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_json(DATA_DIR / "config.json")
        cls.brief = (DATA_DIR / "brief.md").read_text(encoding="utf-8")

    def test_identity_and_languages(self):
        self.assertEqual(self.cfg["project_id"], "evident-research")
        self.assertEqual(self.cfg["company_id"], "ianal")
        self.assertEqual(self.cfg["report_languages"], ["zh-CN", "en"])
        self.assertEqual(self.cfg["subject"]["ticker"], "688795.SH")
        self.assertEqual(self.cfg["subject"]["name_zh"], "摩尔线程")

    def test_locked_sections_and_target_price(self):
        s = self.cfg["sections"]
        self.assertEqual(s["required"], ["summary", "business", "industry", "financials", "valuation", "risks", "appendix"])
        self.assertEqual(s["removed"], ["catalysts"])
        self.assertFalse(s["rating"]["allowed"])
        tp = s["valuation"]["target_price"]
        self.assertTrue(s["valuation"]["valuation_range"])
        self.assertTrue(s["valuation"]["scenarios"])
        self.assertTrue(s["valuation"]["sensitivity"])
        self.assertTrue(tp["allowed"])
        self.assertEqual(tp["figure_id"], "FIG-TARGET-PRICE")
        self.assertTrue(tp["is_illustrative"])
        self.assertIsNone(tp["rating"])
        self.assertFalse(self.cfg["policy"]["allow_rating"])
        self.assertTrue(self.cfg["policy"]["allow_target_price"])

    def test_locked_policy_and_budgets(self):
        p = self.cfg["policy"]
        self.assertEqual(p["required_clean_reviews"], 1)
        self.assertEqual(p["blocking_severities"], ["BLOCKER", "MAJOR"])
        self.assertEqual(p["clean_requires_zero_open"], ["BLOCKER", "MAJOR"])
        self.assertEqual(p["citation_coverage_required"], 1.0)
        self.assertEqual(p["numeric_tolerance_abs"], 0.0)
        self.assertTrue(p["owner_signoff_required"])
        b = self.cfg["budgets"]
        self.assertEqual(b["max_rounds"], 3)
        self.assertEqual(b["max_attempts_per_step"], 2)
        self.assertEqual(b["llm_timeout_seconds"], 90)
        self.assertEqual(b["max_tool_calls_per_round"], 25)
        self.assertEqual(b["max_total_active_seconds"], 900)
        self.assertEqual(b["limit_check"], "step_boundary")

    def test_gate_ids(self):
        self.assertEqual(
            self.cfg["checks"]["required"],
            ["G-IN-01", "G-EVD-01", "G-PIT-01", "G-CIT-01", "G-NUM-01", "G-NUM-02", "G-CMP-01", "G-RPT-01", "G-MAN-01", "G-UPD-01"],
        )

    def test_model_policy(self):
        mp = self.cfg["model_policy"]
        self.assertEqual(mp["llm_base_url"], "https://opencode.ai/inference/go/openai/v1")
        self.assertEqual(mp["model_id"], "deepseek-v4.1-flash")
        self.assertEqual(mp["session_header"], "x-opencode-session")
        self.assertEqual(mp["user_agent"], "iAnal-demo/0.1")
        self.assertEqual(mp["timeout_seconds"], 90)

    def test_experience_loop_disabled(self):
        op = self.cfg["owner_policy"]
        self.assertFalse(op["experience_injection_enabled"])
        self.assertTrue(op["feedback_record_only"])
        self.assertFalse(op["full_evo_implemented"])

    def test_disclaimers_exact_text(self):
        d = self.cfg["disclaimers"]
        self.assertIn("不构成投资建议", d["zh"])
        self.assertIn("与摩尔线程（688795.SH）无关联、未受其委托", d["zh"])
        self.assertIn("目标价为基于显式假设的演示性模型输出，不构成投资建议", d["zh"])
        self.assertIn("Not investment advice or an offer", d["en"])
        self.assertIn("Not affiliated with or commissioned by Moore Threads (688795.SH)", d["en"])
        self.assertIn("The target price is an illustrative model output", d["en"])

    def test_brief_and_config_consistent(self):
        self.assertIn("2026-09-30", self.brief)
        self.assertIn("中英文各一份", self.brief)
        self.assertIn("FIG-TARGET-PRICE", self.brief)
        self.assertIn("催化剂", self.brief)  # explicitly excluded
        self.assertIn("不构成投资建议", self.brief)
        self.assertEqual(self.cfg["updates"]["demo_event"]["event_type"], "quarterly_report")
        self.assertEqual(self.cfg["updates"]["invalidated_sections"], ["financials", "valuation", "summary"])
        self.assertEqual(self.cfg["updates"]["reusable_if_evidence_unchanged"], ["business", "industry", "risks"])


class TestManifestsAndExcerpts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_json(DATA_DIR / "config.json")
        cls.manifest = load_json(DATA_DIR / "manifest.json")
        cls.update = load_json(UPDATE_DIR / "manifest.json")
        cls.max_quote = cls.cfg["data_policy"]["max_quote_chars"]

    def _check_manifest(self, manifest: dict, *, expect_after=None):
        self.assertTrue(manifest.get("sources"), "manifest must contain sources")
        seen = set()
        for src in manifest["sources"]:
            for key in [
                "source_id", "title", "doc_type", "fiscal_period", "published_at", "available_at", "retrieved_at",
                "origin", "source_url", "publisher", "license_note", "locator_scheme", "excerpt_file",
                "sha256", "size_bytes", "language",
            ]:
                self.assertIn(key, src, f"{src.get('source_id')} missing {key}")
            self.assertEqual(src["origin"], "public")
            self.assertTrue(src["source_url"].startswith("http"), "source_url must be http(s)")
            self.assertTrue(src["source_id"].startswith("SRC-"))
            self.assertNotIn(src["source_id"], seen)
            seen.add(src["source_id"])
            excerpt = ROOT / src["excerpt_file"]
            self.assertTrue(excerpt.is_file(), f"missing excerpt file: {src['excerpt_file']}")
            raw = excerpt.read_bytes()
            self.assertEqual(src["size_bytes"], len(raw), f"size mismatch for {src['source_id']}")
            self.assertEqual(src["sha256"], hashlib.sha256(raw).hexdigest(), f"sha256 mismatch for {src['source_id']}")
            self.assertNotIn("id_rsa", raw.decode("utf-8", errors="ignore"))
            text = raw.decode("utf-8")
            self.assertIn(src["source_id"], text)
            self.assertIn(src["source_url"], text)
            # blockquote lines are short excerpts only (<= max_quote_chars)
            for line in text.splitlines():
                if line.startswith(">"):
                    body = line.lstrip(">").strip()
                    if body:
                        self.assertLessEqual(len(body), self.max_quote, f"quote too long in {src['source_id']}: {len(body)}")
            if expect_after == "before":
                self.assertLessEqual(src["available_at"], manifest["as_of"], f"{src['source_id']} after as_of")
            elif expect_after == "after":
                self.assertGreater(src["available_at"], "2026-09-30", f"{src['source_id']} should be after cutoff")
            # no raw PDFs committed in project data
            self.assertFalse(excerpt.suffix.lower() == ".pdf")

    def test_initial_manifest(self):
        self.assertEqual(self.manifest["as_of"], "2026-09-30")
        self.assertEqual(self.manifest["origin"], "public")
        self.assertEqual(self.manifest["project_id"], "evident-research")
        self._check_manifest(self.manifest, expect_after="before")
        # 完整第三方 PDF 只允许放在 gitignored 的 data/raw/（不入库）；其它 data/ 路径不得出现 PDF
        raw_dir = (ROOT / "data" / "raw").resolve()
        leaked_pdfs = [
            p for p in (ROOT / "data").rglob("*.pdf")
            if raw_dir not in p.resolve().parents
        ]
        self.assertFalse(leaked_pdfs, f"PDF files must not be committed outside data/raw/: {leaked_pdfs}")

    def test_update_manifest(self):
        u = self.update
        self.assertEqual(u["event_type"], "quarterly_report")
        self.assertEqual(u["event_natural_key"], "moore_threads_2026q3_report")
        self.assertTrue(u["event_title"])
        self.assertGreater(u["available_at"], "2026-09-30")
        u2 = dict(u)
        # _check_manifest expects 'as_of' for before case only; supply cutoff for common checks
        self._check_manifest({"as_of": "2026-09-30", "sources": u["sources"]}, expect_after="after")

    def test_quote_sources_cover_key_facts(self):
        # ensure collected excerpts include the key financial periods needed for modeling
        all_text = "\n".join(p.read_text(encoding="utf-8") for p in DATA_DIR.joinpath("sources").glob("*.md"))
        for token in ["15.05", "243.37", "13.05", "7.38", "155.35", "17.36", "147.42"]:
            self.assertIn(token, all_text, f"expected key fact token missing from initial excerpts: {token}")
        update_text = "\n".join(p.read_text(encoding="utf-8") for p in UPDATE_DIR.joinpath("sources").glob("*.md"))
        self.assertTrue(any(tok in update_text for tok in ["32.89", "15.52", "0.38", "前三季度"]), "Q3 excerpt missing key figures")


if __name__ == "__main__":
    unittest.main(verbosity=2)
