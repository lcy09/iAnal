"""P2 pause / resume / crash-recovery tests using fake clock and corrupted fixtures."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.core.controller import Controller
from app.core.errors import ConflictError, RecoveryError, StateTransitionError
from tests.p2_fixtures import (
    FakeClock,
    copy_frozen_data,
    drive_to_awaiting_approval,
    drive_to_review,
)


class RecoveryTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-rec-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def paused_generating_run(self) -> str:
        rid = self.ctrl.create_run()["run_id"]
        self.ctrl.start_round(rid)
        self.ctrl.begin_step(rid, "evidence")
        self.clock.advance(10)
        self.ctrl.request_pause(rid)
        self.ctrl.checkpoint(rid, next_step="model")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "PAUSED")
        self.assertEqual(st["resume_state"], "GENERATING")
        return rid

    def latest_report(self, rid: str) -> dict:
        rdir = self.ctrl.store.run_dir(rid) / "recovery"
        files = sorted(rdir.glob("recovery-*.json"))
        self.assertTrue(files, "recovery report should be written")
        return json.loads(files[-1].read_text(encoding="utf-8"))


class TestPauseResume(RecoveryTestBase):
    def test_pause_during_generating_uses_safe_boundary_and_paused_time_is_excluded(self):
        rid = self.paused_generating_run()
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "PAUSED")
        self.assertEqual(st["resume_state"], "GENERATING")
        self.assertEqual(st["next_step"], "model")
        self.assertFalse(st["pause_requested"])
        self.assertIsNotNone(st["paused_at"])
        active_before = st["budgets"]["active_seconds"]
        self.assertAlmostEqual(active_before, 10.0, places=3)
        self.assertIsNone(st["budgets"]["active_since"])
        # repeated pause / step while paused are rejected without side effects
        with self.assertRaises(ConflictError):
            self.ctrl.request_pause(rid)
        with self.assertRaises(StateTransitionError):
            self.ctrl.begin_step(rid, "model")
        # paused wall time must not count as active time
        self.clock.advance(10000)
        summary = self.ctrl.resume(rid)
        self.assertEqual(summary["state"], "GENERATING")
        self.assertIsNone(summary["resume_state"])
        self.assertIsNone(summary["next_step"])
        self.assertIsNone(summary["paused_at"])
        self.assertFalse(summary["pause_requested"])
        st2 = self.ctrl.get_state(rid)
        self.assertAlmostEqual(st2["budgets"]["active_seconds"], active_before, places=3)
        self.assertIsNotNone(st2["budgets"]["active_since"])
        events = [e["event"] for e in self.ctrl.store.read_trace(rid)]
        self.assertIn("paused", events)
        self.assertIn("resumed", events)
        rep = self.latest_report(rid)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["status"], "verified")
        # can continue the step after resume
        s = self.ctrl.begin_step(rid, "model")
        self.assertEqual(s["current_step"], "model")
        self.assertEqual(s["budgets"]["step_attempts"]["model"], 1)

    def test_pause_is_immediate_at_ready_or_awaiting_approval(self):
        # READY -> PAUSED -> READY
        rid = self.ctrl.create_run()["run_id"]
        s = self.ctrl.request_pause(rid)
        self.assertEqual(s["state"], "PAUSED")
        self.assertEqual(s["resume_state"], "READY")
        self.assertEqual(self.ctrl.resume(rid)["state"], "READY")
        with self.assertRaises(ConflictError):
            self.ctrl.resume(rid)  # not paused anymore
        # AWAITING_APPROVAL -> PAUSED -> AWAITING_APPROVAL -> approve
        rid2 = self.ctrl.create_run()["run_id"]
        res, _ = drive_to_awaiting_approval(self.ctrl, rid2)
        self.assertEqual(res["status"], "awaiting_approval")
        s2 = self.ctrl.request_pause(rid2)
        self.assertEqual(s2["state"], "PAUSED")
        self.assertEqual(s2["resume_state"], "AWAITING_APPROVAL")
        self.clock.advance(1234)
        s3 = self.ctrl.resume(rid2)
        self.assertEqual(s3["state"], "AWAITING_APPROVAL")
        self.assertEqual(self.ctrl.approve(rid2)["state"], "DELIVERED")

    def test_cancel_while_paused_is_terminal_and_cannot_resume(self):
        rid = self.paused_generating_run()
        out = self.ctrl.cancel(rid)
        self.assertEqual(out["state"], "CANCELLED")
        self.assertEqual(self.ctrl.get_state(rid)["outcome"], "CANCELLED_BY_OWNER")
        with self.assertRaises(ConflictError):
            self.ctrl.resume(rid)


class TestCrashRecovery(RecoveryTestBase):
    def test_resume_recovers_backup_when_state_json_half_written(self):
        rid = self.paused_generating_run()
        state_path = self.ctrl.store.run_dir(rid) / "state.json"
        state_path.write_text('{"run_id": "run-half-writ', encoding="utf-8")  # simulate crash mid-write
        summary = self.ctrl.resume(rid)
        self.assertEqual(summary["state"], "GENERATING")
        st = self.ctrl.get_state(rid)  # state.json is valid again
        self.assertEqual(st["state"], "GENERATING")
        self.assertFalse(st["pause_requested"])
        rep = self.latest_report(rid)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["state_source"], "state.bak.json")
        self.assertTrue(any("state.bak.json" in w for w in rep["warnings"]))
        # corrupt state.json was quarantined for audit
        quarantined = list((self.ctrl.store.run_dir(rid) / "recovery").glob("corrupt-state-*.json"))
        self.assertTrue(quarantined)
        self.assertTrue(self.ctrl.store.read_trace(rid))  # trace still valid & appended

    def test_resume_ignores_partial_trace_tail_and_temp_files(self):
        rid = self.paused_generating_run()
        trace_path = self.ctrl.store.trace_path(rid)
        with open(trace_path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write('{"seq": 99, "ts": "2026-12-20T00:00:00+00:00", "event": "half')  # partial tail, no newline
        tmp = self.ctrl.store.run_dir(rid) / "work" / "round-01" / "model" / "outputs.json.tmp"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text('{"partial": ', encoding="utf-8")
        summary = self.ctrl.resume(rid)
        self.assertEqual(summary["state"], "GENERATING")
        rep = self.latest_report(rid)
        self.assertTrue(rep["ok"], rep["issues"])
        self.assertTrue(rep["trace"]["partial_tail"])
        self.assertIn("work/round-01/model/outputs.json.tmp", rep["ignored_temp_files"])
        self.assertTrue(any("partial" in i for i in rep["ignored"]))
        # partial tail dropped so the hash chain is appendable again
        entries = self.ctrl.store.read_trace(rid)
        self.assertEqual(entries[-1]["event"], "resumed")
        self.assertTrue((self.ctrl.store.run_dir(rid) / "work" / "round-01" / "model" / "outputs.json.tmp").exists())

    def test_resume_rejects_tampered_frozen_candidate_and_stays_paused(self):
        rid = self.ctrl.create_run()["run_id"]
        res = drive_to_review(self.ctrl, rid)
        self.assertEqual(res["status"], "in_review")
        self.ctrl.request_pause(rid)  # REVIEWING -> pause_requested (in-flight style)
        self.ctrl.checkpoint(rid)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "PAUSED")
        self.assertEqual(st["resume_state"], "REVIEWING")
        cid = st["candidate"]["candidate_id"]
        frozen_draft = self.ctrl.store.run_dir(rid) / "frozen" / cid / "draft.zh.md"
        frozen_draft.write_text(frozen_draft.read_text(encoding="utf-8") + "\n篡改", encoding="utf-8")
        with self.assertRaises(RecoveryError) as cm:
            self.ctrl.resume(rid)
        rep = cm.exception.report
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["candidate"]["ok"])
        self.assertTrue(any("draft.zh.md" in i for i in rep["candidate"]["issues"]))
        self.assertEqual(self.ctrl.get_state(rid)["state"], "PAUSED")
        events = [e["event"] for e in self.ctrl.store.read_trace(rid)]
        self.assertNotIn("resumed", events)

    def test_resume_rejects_broken_trace_chain(self):
        rid = self.paused_generating_run()
        tp = self.ctrl.store.trace_path(rid)
        lines = tp.read_text(encoding="utf-8").splitlines()
        self.assertGreaterEqual(len(lines), 2)
        # tamper an entry in the middle while keeping valid JSON -> hash chain breaks
        lines[1] = lines[1].replace('"event":"', '"event":"tampered-', 1)
        tp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(RecoveryError) as cm:
            self.ctrl.resume(rid)
        rep = cm.exception.report
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["trace"]["ok"])
        self.assertTrue(rep["trace"]["issues"])
        self.assertEqual(self.ctrl.get_state(rid)["state"], "PAUSED")

    def test_resume_rejects_changed_inputs(self):
        rid = self.paused_generating_run()
        brief = self.root / "data/companies/moore_threads/brief.md"
        brief.write_text(brief.read_text(encoding="utf-8") + "\n<!-- input changed after pause -->\n", encoding="utf-8")
        with self.assertRaises(RecoveryError) as cm:
            self.ctrl.resume(rid)
        rep = cm.exception.report
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["inputs"]["ok"])
        self.assertTrue(any("brief_hash" in i for i in rep["inputs"]["issues"]))
        self.assertEqual(self.ctrl.get_state(rid)["state"], "PAUSED")

    def test_resume_missing_state_files_reports_missing(self):
        rid = self.paused_generating_run()
        rdir = self.ctrl.store.run_dir(rid)
        (rdir / "state.json").unlink()
        (rdir / "state.bak.json").unlink()
        with self.assertRaises(RecoveryError) as cm:
            self.ctrl.resume(rid)
        rep = cm.exception.report
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["status"], "missing")
        self.assertTrue(list((rdir / "recovery").glob("recovery-*.json")))


if __name__ == "__main__":
    unittest.main()
