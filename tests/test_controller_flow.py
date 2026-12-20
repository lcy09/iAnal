"""P2 controller integration tests (no LLM): state flow, gates, review, quarantine, export, budget, concurrency."""

from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core import artifacts, manifest as manifest_mod
from app.core.controller import Controller
from app.core.inputs import load_subject_inputs
from app.core.errors import (
    BudgetExhausted,
    CandidateFreezeError,
    ConflictError,
    GateRejected,
    IAnalError,
    StateTransitionError,
    ValidationError,
)
from tests.p2_fixtures import (
    FakeClock,
    copy_frozen_data,
    drive_to_awaiting_approval,
    drive_to_delivered,
    drive_to_review,
    make_candidate,
    make_finding,
    make_review,
    write_candidate,
)


class FlowTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-flow-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def new_run(self, **kwargs) -> str:
        return self.ctrl.create_run(**kwargs)["run_id"]

    def outputs_root(self) -> Path:
        return self.root / "output"


class TestInitiationFlow(FlowTestBase):
    def test_full_initiation_flow_delivers_and_exports(self):
        created = self.ctrl.create_run(request_id="req-init-1")
        rid = created["run_id"]
        s = created["state"]
        self.assertFalse(created["existing"])
        self.assertEqual(s["state"], "READY")
        self.assertEqual(s["run_type"], "initiation")
        self.assertEqual(s["as_of"], "2026-09-30")
        self.assertEqual(s["mode"], "LIVE")
        self.assertEqual(s["budgets"]["limits"]["max_rounds"], 3)
        self.assertEqual(s["budgets"]["limits"]["max_total_active_seconds"], 900)

        # same request_id -> idempotent (double-click protection)
        again = self.ctrl.create_run(request_id="req-init-1")
        self.assertTrue(again["existing"])
        self.assertEqual(again["run_id"], rid)
        self.assertEqual(len(self.ctrl.list_runs()), 1)

        # READY -> GENERATING
        s = self.ctrl.start_round(rid)
        self.assertEqual(s["state"], "GENERATING")
        self.assertEqual(s["round"], 1)
        # three fixed researcher steps
        for step in ("evidence", "model", "draft"):
            st = self.ctrl.begin_step(rid, step)
            self.assertEqual(st["current_step"], step)
            self.assertEqual(st["substep"], step)
            self.assertEqual(st["budgets"]["step_attempts"][step], 1)
            self.assertEqual(self.ctrl.record_tool_call(rid, f"fixture-{step}"), [])
        snap = self.ctrl.record_llm_call(rid, 0.25, {"prompt_tokens": 20, "completion_tokens": 10, "cost": 0.0, "allowance": "ok"})
        self.assertEqual(snap["llm_calls"], 1)
        self.assertEqual(snap["tool_calls_current_round"], 3)

        write_candidate(self.ctrl, rid)
        res = self.ctrl.freeze_candidate(rid)
        self.assertEqual(res["status"], "in_review")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "REVIEWING")
        self.assertEqual(st["clean_streak"], 0)
        self.assertRegex(st["candidate"]["candidate_id"], r"^cand-[0-9a-f]{8}$")
        self.assertRegex(st["candidate"]["candidate_hash"], r"^sha256:[0-9a-f]{64}$")
        for gid in ("G-EVD-01", "G-PIT-01", "G-CIT-01", "G-NUM-01", "G-NUM-02", "G-CMP-01"):
            self.assertEqual(st["gate_results"][gid]["status"], "pass", gid)

        # Reviewer step + clean review -> AWAITING_APPROVAL
        self.ctrl.begin_step(rid, "reviewer")
        review = make_review(self.ctrl.get_state(rid))
        rev_res = self.ctrl.submit_review(rid, review)
        self.assertEqual(rev_res["status"], "awaiting_approval")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "AWAITING_APPROVAL")
        self.assertEqual(st["clean_streak"], 1)
        self.assertEqual(st["open_findings"], [])
        self.assertEqual(st["gate_results"]["G-RPT-01"]["status"], "pass")
        self.assertEqual(len(st["reviews"]), 1)
        self.assertTrue((self.root / "runs" / rid / "reviews" / "round-01" / "review.json").is_file())

        # Owner approval -> export -> DELIVERED
        delivered = self.ctrl.approve(rid, signed_by="Owner")
        self.assertEqual(delivered["state"], "DELIVERED")
        self.assertEqual(delivered["outcome"], "DELIVERED")
        self.assertEqual(delivered["owner_signoff"]["status"], "approved")
        self.assertEqual(delivered["owner_signoff"]["signed_by"], "Owner")

        out_dir = self.outputs_root() / rid
        self.assertTrue(out_dir.is_dir())
        expected_files = {
            "memo.zh.html", "memo.en.html", "evidence/index.json", "model/outputs.json",
            "model/tables/valuation_scenarios.csv", "candidate.json",
            "reviews/round-01/review.json", "delivery-manifest.json", "delivery-manifest.sha256",
        }
        for rel in expected_files:
            self.assertTrue((out_dir / rel).is_file(), rel)
        man_path = out_dir / "delivery-manifest.json"
        sha_path = out_dir / "delivery-manifest.sha256"
        self.assertEqual(sha_path.read_text(encoding="utf-8").strip(), artifacts.sha256_hex(man_path.read_bytes()))
        manifest = json.loads(man_path.read_text(encoding="utf-8"))
        inputs = load_subject_inputs(self.root)
        self.assertEqual(manifest_mod.check_manifest(manifest, out_dir, inputs.config, manifest_file=man_path, manifest_sha_file=sha_path), [])
        self.assertEqual(manifest["workflow_outcome"], "DELIVERED")
        self.assertEqual(manifest["company"], {"id": "ianal", "name": "iAnal"})
        self.assertEqual(manifest["project"], "evident-research")
        self.assertEqual(manifest["run"]["outcome"], "DELIVERED")
        self.assertEqual(manifest["run"]["as_of"], "2026-09-30")
        self.assertEqual(manifest["run"]["request_type"], "initiation")
        self.assertEqual(manifest["versions"]["report_languages"], ["zh-CN", "en"])
        self.assertEqual(manifest["model"]["rating"], None)
        self.assertEqual(manifest["model"]["target_price_figure"], "FIG-TARGET-PRICE")
        self.assertEqual(manifest["owner_signoff"]["status"], "approved")
        self.assertEqual(manifest["clean_review_streak"], 1)
        self.assertNotIn("{{FIG:", (out_dir / "memo.zh.html").read_text(encoding="utf-8"))
        self.assertNotIn("{{FIG:", (out_dir / "memo.en.html").read_text(encoding="utf-8"))
        zh_html = (out_dir / "memo.zh.html").read_text(encoding="utf-8")
        en_html = (out_dir / "memo.en.html").read_text(encoding="utf-8")
        self.assertIn('lang="zh-CN"', zh_html)
        self.assertIn('lang="en"', en_html)
        self.assertIn('data-figure-id="FIG-TARGET-PRICE"', zh_html)
        self.assertIn('data-evidence-id="EV-000001"', zh_html)
        self.assertIn("课程演示性模型输出，不构成投资建议", zh_html)
        self.assertIn("Illustrative model output for course demonstration only; not investment advice", en_html)
        # displayed target price appears in both memos
        figures = json.loads((out_dir / "model/outputs.json").read_text(encoding="utf-8"))["figures"]
        tp_display = next(f["display"] for f in figures if f["figure_id"] == "FIG-TARGET-PRICE")
        self.assertIn(tp_display, zh_html)
        self.assertIn(tp_display, en_html)
        # evidence index export
        ev = json.loads((out_dir / "evidence/index.json").read_text(encoding="utf-8"))
        self.assertEqual(ev["origin"], "public")
        self.assertEqual(ev["count"], 3)
        self.assertEqual(len(ev["evidence_items"]), 3)
        # tables CSV uses display strings, no raw FIG ids
        csv_text = (out_dir / "model/tables/valuation_scenarios.csv").read_text(encoding="utf-8")
        self.assertIn(tp_display, csv_text)
        self.assertNotIn("FIG-TARGET-PRICE", csv_text)
        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual(rows[0], ["Scenario", "Value per share"])
        # artifacts API resolution + whitelist
        p, media = self.ctrl.resolve_artifact(rid, "memo.zh.html")
        self.assertEqual(p, (out_dir / "memo.zh.html").resolve())
        self.assertIn("text/html", media)
        p2, media2 = self.ctrl.resolve_artifact(rid, "delivery-manifest.sha256")
        self.assertIn("text/plain", media2)
        for bad in ("../state.json", "/etc/passwd", "..\\state.json", "delivery-manifest.json/../../x", "secret.txt", "runs/../x"):
            with self.assertRaises(IAnalError):
                self.ctrl.resolve_artifact(rid, bad)
        # repeated approve -> conflict, state unchanged
        with self.assertRaises(StateTransitionError):
            self.ctrl.approve(rid)
        self.assertEqual(self.ctrl.get_state(rid)["state"], "DELIVERED")
        # public summary is JSON serialisable and leaks no absolute paths
        summary_text = json.dumps(self.ctrl.get_summary(rid), ensure_ascii=False)
        self.assertNotIn(str(self.root), summary_text)
        self.assertNotIn(str(self.root / "runs"), summary_text)

    def test_missing_candidate_files_blocks_without_transition(self):
        rid = self.new_run()
        self.ctrl.start_round(rid)
        self.ctrl.begin_step(rid, "evidence")
        self.ctrl.write_work_file(rid, 1, "evidence.json", {"evidence_items": []})
        with self.assertRaises(CandidateFreezeError) as cm:
            self.ctrl.freeze_candidate(rid)
        self.assertTrue(cm.exception.findings)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "GENERATING")
        self.assertIsNone(st["candidate"])
        self.assertFalse((self.ctrl.store.run_dir(rid) / "frozen").exists() and any((self.ctrl.store.run_dir(rid) / "frozen").iterdir()))

    def test_gate_failure_repair_rounds_then_exhausted(self):
        rid = self.new_run()
        self.ctrl.start_round(rid)
        for expected_round in (1, 2):
            for step in ("evidence", "model", "draft"):
                self.ctrl.begin_step(rid, step)
            cand = make_candidate(load_subject_inputs(self.root))
            cand["evidence"]["evidence_items"][0]["quote"] = "不存在的引文，用于触发证据门禁失败。"
            write_candidate(self.ctrl, rid, evidence=cand["evidence"])
            res = self.ctrl.freeze_candidate(rid)
            self.assertEqual(res["status"], "repair_required")
            self.assertEqual(res["failed_gates"], ["G-EVD-01"])
            self.assertEqual(res["round"], expected_round + 1)
            st = self.ctrl.get_state(rid)
            self.assertEqual(st["state"], "GENERATING")
            self.assertEqual(st["round"], expected_round + 1)
            self.assertEqual(st["clean_streak"], 0)
            self.assertIsNone(st["candidate"])
            self.assertTrue(st["open_findings"])
            self.assertIn("G-EVD-01", {f.get("gate") for f in st["open_findings"]})
        # third round fails -> EXHAUSTED (not delivered)
        for step in ("evidence", "model", "draft"):
            self.ctrl.begin_step(rid, step)
        cand = make_candidate(load_subject_inputs(self.root))
        cand["evidence"]["evidence_items"][0]["quote"] = "不存在的引文，用于触发证据门禁失败。"
        write_candidate(self.ctrl, rid, evidence=cand["evidence"])
        res = self.ctrl.freeze_candidate(rid)
        self.assertEqual(res["status"], "exhausted")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "EXHAUSTED")
        self.assertEqual(st["outcome"], "EXHAUSTED_GATE_FAILURES")
        self.assertEqual(st["budgets"]["rounds_started"], 3)
        with self.assertRaises(StateTransitionError):
            self.ctrl.begin_step(rid, "evidence")
        with self.assertRaises(StateTransitionError):
            self.ctrl.approve(rid)
        self.assertFalse((self.outputs_root() / rid).exists())

    def test_review_findings_repair_then_clean_minor_limitations(self):
        rid = self.new_run()
        first = drive_to_review(self.ctrl, rid)
        self.assertEqual(first["status"], "in_review")
        self.ctrl.begin_step(rid, "reviewer")
        state = self.ctrl.get_state(rid)
        rev_f = make_review(state, verdict="findings", findings=[make_finding("F-R1-001", "MAJOR", observation="数字与假设解释不足")])
        res = self.ctrl.submit_review(rid, rev_f)
        self.assertEqual(res["status"], "repair_required")
        self.assertEqual(res["round"], 2)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "GENERATING")
        self.assertEqual(st["clean_streak"], 0)
        self.assertIsNone(st["candidate"])
        self.assertEqual(st["open_findings"][0]["finding_id"], "F-R1-001")
        self.assertEqual(st["open_findings"][0]["source"], "reviewer")

        # round 2: new candidate passes gates, clean review with a MINOR limitation
        for step in ("evidence", "model", "draft"):
            self.ctrl.begin_step(rid, step)
        write_candidate(self.ctrl, rid)
        res2 = self.ctrl.freeze_candidate(rid)
        self.assertEqual(res2["status"], "in_review")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["round"], 2)
        self.assertEqual(st["clean_streak"], 0)
        self.ctrl.begin_step(rid, "reviewer")
        clean_rev = make_review(
            self.ctrl.get_state(rid),
            report_id="REV-R2-01",
            verdict="clean",
            findings=[make_finding("F-R2-001", "MINOR", observation="排版小问题")],
        )
        res3 = self.ctrl.submit_review(rid, clean_rev)
        self.assertEqual(res3["status"], "awaiting_approval")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "AWAITING_APPROVAL")
        self.assertEqual(st["clean_streak"], 1)
        self.assertEqual(len(st["known_limitations"]), 1)
        self.assertEqual(st["known_limitations"][0]["finding_id"], "F-R2-001")
        self.assertEqual([f["finding_id"] for f in st["open_findings"]], ["F-R2-001"])

        out = self.ctrl.approve(rid)
        self.assertEqual(out["state"], "DELIVERED")
        manifest = json.loads((self.outputs_root() / rid / "delivery-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([f["finding_id"] for f in manifest["open_findings"]], ["F-R2-001"])
        self.assertEqual(len(manifest["known_limitations"]), 1)
        self.assertEqual(manifest["reviews"][0]["round"], 2)
        self.assertEqual(manifest["clean_review_streak"], 1)
        self.assertEqual(manifest["checks"] and [c["gate_id"] for c in manifest["checks"] if c["status"] != "pass"], [])

    def test_owner_reject_requires_comments_and_schedules_repair(self):
        rid = self.new_run()
        res, _ = drive_to_awaiting_approval(self.ctrl, rid)
        self.assertEqual(res["status"], "awaiting_approval")
        with self.assertRaises(ValidationError):
            self.ctrl.reject(rid, "   ")
        st = self.ctrl.reject(rid, "请补充风险对照并解释估值假设")
        self.assertEqual(st["state"], "GENERATING")
        self.assertEqual(st["round"], 2)
        self.assertEqual(st["clean_streak"], 0)
        self.assertIsNone(st["candidate"])
        self.assertEqual(st["open_findings"][0]["code"], "OWNER_REJECT")
        self.assertEqual(st["owner_signoff"]["status"], "pending")
        # repair round 2 -> clean -> approve -> delivered
        for step in ("evidence", "model", "draft"):
            self.ctrl.begin_step(rid, step)
        write_candidate(self.ctrl, rid)
        self.assertEqual(self.ctrl.freeze_candidate(rid)["status"], "in_review")
        self.ctrl.begin_step(rid, "reviewer")
        self.assertEqual(self.ctrl.submit_review(rid, make_review(self.ctrl.get_state(rid), report_id="REV-R2-01"))["status"], "awaiting_approval")
        out = self.ctrl.approve(rid)
        self.assertEqual(out["state"], "DELIVERED")
        manifest = json.loads((self.outputs_root() / rid / "delivery-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["open_findings"], [])
        self.assertEqual(manifest["reviews"][0]["round"], 2)


class TestReviewQuarantine(FlowTestBase):
    def test_invalid_and_missing_reviews_are_quarantined_or_ignored(self):
        rid = self.new_run()
        res = drive_to_review(self.ctrl, rid)
        self.assertEqual(res["status"], "in_review")
        self.ctrl.begin_step(rid, "reviewer")
        bad = make_review(self.ctrl.get_state(rid))
        bad["candidate_hash"] = "sha256:" + "0" * 64
        r1 = self.ctrl.submit_review(rid, bad)
        self.assertEqual(r1["status"], "quarantined")
        self.assertFalse(r1["review_valid"])
        self.assertTrue(r1["quarantine_file"].startswith("quarantine/"))
        qdir = self.ctrl.store.run_dir(rid) / "quarantine"
        self.assertEqual(len(list(qdir.glob("*.json"))), 1)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "REVIEWING")
        self.assertEqual(st["clean_streak"], 0)
        self.assertEqual(st["reviews"], [])
        self.assertEqual(st["gate_results"]["G-RPT-01"]["status"], "fail")
        # missing report -> blocked, stays REVIEWING, no clean credit
        r2 = self.ctrl.submit_review(rid, None)
        self.assertEqual(r2["status"], "missing_report")
        self.assertIsNone(r2["quarantine_file"])
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "REVIEWING")
        self.assertEqual(st["clean_streak"], 0)
        # valid clean report then advances
        r3 = self.ctrl.submit_review(rid, make_review(self.ctrl.get_state(rid)))
        self.assertEqual(r3["status"], "awaiting_approval")
        self.assertEqual(self.ctrl.get_state(rid)["state"], "AWAITING_APPROVAL")
        with self.assertRaises(StateTransitionError):
            self.ctrl.submit_review(rid, make_review(self.ctrl.get_state(rid), report_id="REV-R1-99"))

    def test_duplicate_report_quarantined_when_two_clean_reviews_required(self):
        cfg_path = self.root / "data/companies/moore_threads/config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["policy"]["required_clean_reviews"] = 2
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rid = self.new_run()
        drive_to_review(self.ctrl, rid)
        self.ctrl.begin_step(rid, "reviewer")
        rev = make_review(self.ctrl.get_state(rid), report_id="REV-R1-01")
        r1 = self.ctrl.submit_review(rid, rev)
        self.assertEqual(r1["status"], "clean_recorded")
        self.assertEqual(r1["clean_streak"], 1)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "REVIEWING")
        # duplicate same report id/round -> quarantined, streak unchanged
        r2 = self.ctrl.submit_review(rid, rev)
        self.assertEqual(r2["status"], "quarantined")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "REVIEWING")
        self.assertEqual(st["clean_streak"], 1)
        self.assertEqual(len(st["reviews"]), 1)
        # second distinct clean report -> AWAITING_APPROVAL
        r3 = self.ctrl.submit_review(rid, make_review(self.ctrl.get_state(rid), report_id="REV-R1-02"))
        self.assertEqual(r3["status"], "awaiting_approval")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "AWAITING_APPROVAL")
        self.assertEqual(st["clean_streak"], 2)


class TestBudgetAndConcurrency(FlowTestBase):
    def test_tool_call_budget_exhausts_run(self):
        rid = self.new_run()
        self.ctrl.start_round(rid)
        self.ctrl.begin_step(rid, "evidence")
        for _ in range(25):
            self.assertEqual(self.ctrl.record_tool_call(rid, "fixture-tool"), [])
        violations = self.ctrl.record_tool_call(rid, "fixture-tool")
        self.assertTrue(any("tool_calls_exceeded" in v for v in violations))
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "EXHAUSTED")
        self.assertEqual(st["outcome"], "EXHAUSTED_BUDGET")
        with self.assertRaises(StateTransitionError):
            self.ctrl.begin_step(rid, "model")

    def test_step_attempt_budget_exhausts_run(self):
        rid = self.new_run()
        self.ctrl.start_round(rid)
        self.ctrl.begin_step(rid, "evidence")
        self.ctrl.begin_step(rid, "evidence")
        with self.assertRaises(BudgetExhausted) as cm:
            self.ctrl.begin_step(rid, "evidence")
        self.assertTrue(any("attempts_exhausted" in v for v in cm.exception.violations))
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "EXHAUSTED")
        self.assertEqual(st["outcome"], "EXHAUSTED_BUDGET")
        self.assertFalse((self.outputs_root() / rid).exists())

    def test_active_time_budget_exhausts_at_step_boundary(self):
        rid = self.new_run()
        self.clock.advance(900.5)  # exceeds 900s while in READY (active)
        with self.assertRaises(BudgetExhausted) as cm:
            self.ctrl.start_round(rid)
        self.assertTrue(any("active_seconds_exceeded" in v for v in cm.exception.violations))
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "EXHAUSTED")
        self.assertEqual(st["outcome"], "EXHAUSTED_BUDGET")

    def test_concurrent_double_create_with_same_request_id(self):
        def create():
            return self.ctrl.create_run(request_id="double-click-1")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: create(), range(2)))
        self.assertEqual(sorted(r["existing"] for r in results), [False, True])
        self.assertEqual(len({r["run_id"] for r in results}), 1)
        self.assertEqual(len(self.ctrl.list_runs()), 1)

    def test_concurrent_approve_only_one_succeeds(self):
        rid = self.new_run()
        res, _ = drive_to_awaiting_approval(self.ctrl, rid)
        self.assertEqual(res["status"], "awaiting_approval")

        def approve(_):
            try:
                return ("ok", self.ctrl.approve(rid, signed_by="Owner")["state"])
            except Exception as exc:  # noqa: BLE001
                return ("err", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, range(2)))
        self.assertEqual(sorted(results, key=lambda x: x[0]), [("err", "StateTransitionError"), ("ok", "DELIVERED")])
        self.assertEqual(self.ctrl.get_state(rid)["state"], "DELIVERED")
        man = json.loads((self.outputs_root() / rid / "delivery-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["workflow_outcome"], "DELIVERED")

    def test_concurrent_cancel_only_one_succeeds(self):
        rid = self.new_run()

        def cancel(_):
            try:
                return ("ok", self.ctrl.cancel(rid)["state"])
            except Exception as exc:  # noqa: BLE001
                return ("err", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(cancel, range(2)))
        self.assertEqual(sorted(results, key=lambda x: x[0]), [("err", "ConflictError"), ("ok", "CANCELLED")])
        self.assertEqual(self.ctrl.get_state(rid)["state"], "CANCELLED")


if __name__ == "__main__":
    unittest.main()
