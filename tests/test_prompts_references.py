"""P1 contract checks for prompts, references and docs (standard library only)."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestPromptsAndReferences(unittest.TestCase):
    def test_prompts_have_required_constraints(self):
        orch = (ROOT / "prompts" / "orchestrator.md").read_text(encoding="utf-8")
        res = (ROOT / "prompts" / "researcher.md").read_text(encoding="utf-8")
        rev = (ROOT / "prompts" / "reviewer.md").read_text(encoding="utf-8")
        write = (ROOT / "prompts" / "writing_rubric.md").read_text(encoding="utf-8")

        for text, name in [(orch, "orchestrator"), (res, "researcher"), (rev, "reviewer"), (write, "writing_rubric")]:
            self.assertIn("catalysts", text.lower(), f"{name} must explicitly exclude catalysts")
            self.assertIn("评级", text, f"{name} must mention rating prohibition")
            self.assertIn("FIG-TARGET-PRICE", text, f"{name} must bind target price figure")
            self.assertIn("2026-09-30", text, f"{name} must mention initial as_of")

        self.assertIn("review.json", rev)
        self.assertIn("acceptance_check", rev)
        self.assertIn("candidate_hash", rev)
        self.assertIn("{{FIG:", write)
        self.assertIn("[EV-", write)
        self.assertIn("bilingual", rev.lower())

    def test_references_define_severity_and_clean(self):
        sev = (ROOT / "references" / "severity_policy.md").read_text(encoding="utf-8")
        for token in ["BLOCKER", "MAJOR", "MINOR", "NOTE", "required_clean_reviews = 1", "EXHAUSTED"]:
            self.assertIn(token, sev)
        rubric = (ROOT / "references" / "review_rubric.md").read_text(encoding="utf-8")
        for token in ["引用", "时点", "目标价", "中英文", "反方"]:
            self.assertIn(token, rubric)

    def test_prohibited_wording_has_disclaimers_and_rating_words(self):
        text = (ROOT / "references" / "prohibited_wording.md").read_text(encoding="utf-8")
        for token in [
            "仅用于课程/研究演示，不构成投资建议",
            "与摩尔线程（688795.SH）无关联、未受其委托",
            "For course/research demonstration only. Not investment advice or an offer.",
            "Not affiliated with or commissioned by Moore Threads (688795.SH)",
            "买入评级",
            "buy rating",
            "overweight",
            "outperform",
            "保证收益",
            "guaranteed return",
            "催化剂",
        ]:
            self.assertIn(token, text)

    def test_data_policy_and_task(self):
        data_policy = (ROOT / "references" / "data_policy.md").read_text(encoding="utf-8")
        for token in ["available_at <= 2026-09-30", "data/raw/", "160", "不整段转载", "trigger_key"]:
            self.assertIn(token, data_policy)
        task = (ROOT / "task.md").read_text(encoding="utf-8")
        for token in [
            "G-IN-01", "G-EVD-01", "G-PIT-01", "G-CIT-01", "G-NUM-01", "G-NUM-02",
            "G-CMP-01", "G-RPT-01", "G-MAN-01", "G-UPD-01", "max_rounds=3", "900", "x-opencode-session",
            "memo.zh.html", "memo.en.html", "FIG-TARGET-PRICE", "P2 后端内核与工具", "P5",
        ]:
            self.assertIn(token, task)

    def test_company_docs_exist_and_mention_required(self):
        brief = (ROOT / "docs" / "company-brief.md").read_text(encoding="utf-8")
        roles = (ROOT / "docs" / "roles-and-workflow.md").read_text(encoding="utf-8")
        for token in ["iAnal", "摩尔线程", "中英文各一份", "目标价", "不构成投资建议"]:
            self.assertIn(token, brief)
        for token in ["Orchestrator", "Researcher", "Reviewer", "Controller", "权限", "交接"]:
            self.assertIn(token, roles)

    def test_owner_log_records_h1_h2_signoff(self):
        log = (ROOT / "docs" / "owner-log.md").read_text(encoding="utf-8")
        self.assertIn("H1 立项与数据签核", log)
        self.assertIn("H2 计划、政策与措辞签核", log)
        self.assertIn("✅ 通过（Owner 确认）", log)
        self.assertNotIn("⏳ 待签核", log)
        self.assertIn("2026-12-20", log)
        self.assertIn("D-06", log)
        self.assertIn("deepseek-v4.1-flash", log)
        brief = (ROOT / "data" / "companies" / "moore_threads" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("Owner H1 签核：✅ 通过", brief)


if __name__ == "__main__":
    unittest.main(verbosity=2)
