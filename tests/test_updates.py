"""P2 update-event tests: validation, invalidation plan, linked update run and trigger idempotency."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core import gates, updates
from app.core.controller import Controller
from app.core.errors import GateRejected, NotFoundError
from app.core.inputs import load_subject_inputs
from tests.p2_fixtures import (
    FakeClock,
    copy_frozen_data,
    drive_to_awaiting_approval,
    drive_to_delivered,
    drive_to_review,
    make_candidate,
    make_review,
    write_candidate,
)


class UpdateTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-upd-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)
        self.up_inputs = load_subject_inputs(self.root, for_update=True)
        self.um = updates.load_update_manifest(self.root)
        self.ev = updates.event_info(self.um)
        self.trigger = updates.compute_trigger_key(
            self.up_inputs.project_id,
            self.ev["event_type"],
            self.ev["event_natural_key"],
            self.ev["available_at"],
            self.ev["payload_sha256"],
        )

    def tearDown(self):
        self._td.cleanup()

    def delivered_parent(self) -> str:
        rid = self.ctrl.create_run()["run_id"]
        drive_to_delivered(self.ctrl, rid)
        return rid

    def create_update(self, parent_id, **over):
        kwargs = dict(request_type="update", parent_run_id=parent_id, trigger_key=self.trigger)
        kwargs.update(over)
        return self.ctrl.create_run(**kwargs)


class TestUpdateManifestAndPlan(UpdateTestBase):
    def test_manifest_values_and_invalidation_plan(self):
        self.assertEqual(gates.gate_update(self.um, self.root)["status"], "pass")
        self.assertEqual(self.ev["event_type"], "quarterly_report")
        self.assertEqual(self.ev["event_natural_key"], "moore_threads_2026q3_report")
        self.assertEqual(self.ev["published_at"], "2026-10-28")
        self.assertEqual(self.ev["available_at"], "2026-10-29")
        self.assertEqual(self.ev["trigger_key"], self.trigger)
        self.assertEqual(self.trigger, "2328f3927ef2c5b856b66d728389d1beddbfa3e1740779bc889961c3c6ef73c4")
        self.assertEqual(len(self.um["sources"]), 4)

        cfg = self.up_inputs.config
        plan = updates.invalidation_plan("quarterly_report", cfg, event_natural_key="moore_threads_2026q3_report")
        self.assertTrue(plan["known"])
        self.assertEqual(plan["must_regenerate"], ["financials", "valuation", "summary"])
        self.assertEqual(plan["reusable_if_evidence_unchanged"], ["business", "industry", "risks"])
        self.assertNotIn("catalysts", plan["must_regenerate"] + plan["reusable_if_evidence_unchanged"])
        self.assertEqual(plan["removed"], ["catalysts"])

        plan2 = updates.invalidation_plan("quarterly_report", cfg, event_natural_key="moore_threads_2026q3_report", risk_disclosure_changed=True)
        self.assertIn("risks", plan2["must_regenerate"])
        self.assertNotIn("risks", plan2["reusable_if_evidence_unchanged"])

        unknown = updates.invalidation_plan("other_event", cfg)
        self.assertFalse(unknown["known"])
        self.assertEqual(unknown["must_regenerate"], cfg["sections"]["required"])
        self.assertEqual(unknown["reusable_if_evidence_unchanged"], [])
        self.assertEqual(unknown["unknown_event"], "invalidate_all")

    def test_tampered_manifest_detected(self):
        bad = copy.deepcopy(self.um)
        bad["event"]["trigger_key"] = "0" * 64
        res = gates.gate_update(bad, self.root)
        self.assertEqual(res["status"], "fail")
        self.assertIn("UPD_TRIGGER_KEY", [f["code"] for f in res["findings"]])

        bad2 = copy.deepcopy(self.um)
        bad2["sources"][0]["sha256"] = "f" * 64
        codes = [f["code"] for f in gates.gate_update(bad2, self.root)["findings"]]
        self.assertIn("UPD_EXCERPT_SHA", codes)
        self.assertIn("UPD_PAYLOAD_SHA", codes)
        self.assertIn("UPD_TRIGGER_KEY", codes)

        bad3 = copy.deepcopy(self.um)
        bad3["event"]["available_at"] = "2026-09-30"
        codes3 = [f["code"] for f in gates.gate_update(bad3, self.root)["findings"]]
        self.assertIn("UPD_ASOF_NOT_AFTER_CUTOFF", codes3)

        bad4 = copy.deepcopy(self.um)
        bad4["trigger_key"] = "top-level-mirror-differs"
        self.assertIn("UPD_MIRROR_TRIGGER_KEY", [f["code"] for f in gates.gate_update(bad4, self.root)["findings"]])


class TestUpdateRun(UpdateTestBase):
    def test_update_run_requires_delivered_parent_and_valid_trigger(self):
        # update with no parent -> rejected
        with self.assertRaises(GateRejected):
            self.ctrl.create_run(request_type="update", trigger_key=self.trigger)
        with self.assertRaises(NotFoundError):
            self.create_update("run-does-not-exist-123")
        # parent not delivered yet -> rejected
        pending = self.ctrl.create_run()["run_id"]
        with self.assertRaises(GateRejected) as cm:
            self.create_update(pending)
        self.assertIn("UPD_PARENT_STATE", [f.get("code") for f in cm.exception.findings])
        # deliver parent
        drive_to_delivered(self.ctrl, pending)
        # wrong trigger / event id -> rejected
        with self.assertRaises(GateRejected):
            self.create_update(pending, trigger_key="0" * 64)
        with self.assertRaises(GateRejected):
            self.create_update(pending, event_id="WRONG-EVENT")
        # valid update run
        res = self.create_update(pending, request_id="upd-req-1")
        self.assertFalse(res["existing"])
        rid = res["run_id"]
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "READY")
        self.assertEqual(st["run_type"], "update")
        self.assertEqual(st["as_of"], "2026-10-29")
        self.assertEqual(st["parent_run_id"], pending)
        self.assertEqual(st["update"]["trigger_key"], self.trigger)
        self.assertEqual(st["update"]["event_type"], "quarterly_report")
        self.assertEqual(st["update"]["event_natural_key"], "moore_threads_2026q3_report")
        self.assertEqual(st["update"]["invalidation"]["must_regenerate"], ["financials", "valuation", "summary"])
        self.assertEqual(st["gate_results"]["G-UPD-01"]["status"], "pass")
        self.assertEqual(st["update_manifest_hash"], load_subject_inputs(self.root, for_update=True).update_manifest_hash)
        # idempotent re-trigger: same event -> same run, no new run
        before = len(self.ctrl.list_runs())
        again = self.create_update(pending, request_id="upd-req-2")
        self.assertTrue(again["existing"])
        self.assertEqual(again["run_id"], rid)
        self.assertEqual(len(self.ctrl.list_runs()), before)
        again2 = self.ctrl.create_run(request_type="update", parent_run_id=pending)  # server resolves trigger
        self.assertTrue(again2["existing"])
        self.assertEqual(again2["run_id"], rid)
        again3 = self.create_update(pending, event_id="UPD-MOORE-2026Q3-01")
        self.assertTrue(again3["existing"])
        self.assertEqual(again3["run_id"], rid)

    def test_update_run_flows_to_delivered_with_new_asof(self):
        parent = self.delivered_parent()
        upd = self.create_update(parent)
        uid = upd["run_id"]
        out = drive_to_delivered(self.ctrl, uid)
        self.assertEqual(out["state"], "DELIVERED")
        self.assertEqual(out["as_of"], "2026-10-29")
        out_dir = self.root / "output" / uid
        man = json.loads((out_dir / "delivery-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["run"]["request_type"], "update")
        self.assertEqual(man["run"]["parent_run_id"], parent)
        self.assertEqual(man["run"]["event_id"], "UPD-MOORE-2026Q3-01")
        self.assertEqual(man["run"]["as_of"], "2026-10-29")
        self.assertIn("update_manifest_hash", man["inputs"])
        self.assertEqual(man["evidence"]["count"], 4)
        from app.core import manifest as manifest_mod

        self.assertEqual(manifest_mod.check_manifest(man, out_dir, self.up_inputs.config), [])
        ev = json.loads((out_dir / "evidence/index.json").read_text(encoding="utf-8"))
        self.assertIn("SRC-Q3-2026-03", {i["source_id"] for i in ev["evidence_items"]})
        self.assertIn("2026-10-29", (out_dir / "memo.zh.html").read_text(encoding="utf-8"))
        self.assertIn("2026-10-29", (out_dir / "memo.en.html").read_text(encoding="utf-8"))

    def test_initial_run_cannot_use_update_sources_or_post_cutoff_drafts(self):
        rid = self.ctrl.create_run()["run_id"]
        self.ctrl.start_round(rid)
        for step in ("evidence", "model", "draft"):
            self.ctrl.begin_step(rid, step)
        up_cand = make_candidate(self.up_inputs)  # contains Q3 evidence + as_of 2026-10-29 drafts
        write_candidate(self.ctrl, rid, evidence=up_cand["evidence"], assumptions=up_cand["assumptions"], outputs=up_cand["outputs"], drafts=up_cand["drafts"])
        res = self.ctrl.freeze_candidate(rid)
        self.assertEqual(res["status"], "repair_required")
        self.assertIn("G-EVD-01", res["failed_gates"])
        self.assertIn("G-PIT-01", res["failed_gates"])
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "GENERATING")
        self.assertIsNone(st["candidate"])
        self.assertEqual(st["round"], 2)

    def test_request_id_dedupe_is_scoped_by_request_type(self):
        parent = self.delivered_parent()
        other = self.ctrl.create_run(request_id="shared-req-123")["run_id"]
        upd = self.create_update(parent, request_id="shared-req-123")
        self.assertFalse(upd["existing"])
        self.assertNotEqual(upd["run_id"], other)
        self.assertEqual(self.ctrl.get_state(upd["run_id"])["run_type"], "update")

    def test_concurrent_trigger_creates_only_one_update_run(self):
        parent = self.delivered_parent()

        def trigger(_):
            return self.create_update(parent, request_id=f"concurrent-{_}")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(trigger, range(2)))
        self.assertEqual(sorted(r["existing"] for r in results), [False, True])
        self.assertEqual(len({r["run_id"] for r in results}), 1)
        update_runs = [r for r in self.ctrl.list_runs() if r.get("run_type") == "update"]
        self.assertEqual(len(update_runs), 1)
        self.assertEqual(update_runs[0]["run_id"], results[0]["run_id"])


if __name__ == "__main__":
    unittest.main()
