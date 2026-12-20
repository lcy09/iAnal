"""P2 FastAPI TestClient tests: health, guard rails, lifecycle, artifacts whitelist, feedback, idempotency."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import llm_configured
from app.core import artifacts
from app.core.controller import Controller
from app.main import create_app
from tests.p2_fixtures import (
    REPO_ROOT,
    FakeClock,
    copy_frozen_data,
    drive_to_awaiting_approval,
    drive_to_delivered,
)


def pipeline_to_approval(controller: Controller, run_id: str) -> None:
    """Synchronous fake pipeline used by API tests (no LLM)."""

    res, _ = drive_to_awaiting_approval(controller, run_id)
    if res.get("status") not in {"awaiting_approval"}:
        raise RuntimeError(f"fixture pipeline failed: {res.get('status')} {res.get('findings')}")


class ApiTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-api-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def client_no_pipeline(self, *, require_key: bool = False):
        app = create_app(self.root, controller=self.ctrl, require_key=require_key)
        return app, TestClient(app)

    def client_with_pipeline(self):
        app = create_app(
            self.root,
            controller=self.ctrl,
            pipeline=pipeline_to_approval,
            launch=lambda fn: fn(),
            require_key=False,
        )
        return app, TestClient(app)


class TestApiBasics(ApiTestBase):
    def test_health_landing_and_no_key_guard(self):
        app, client = self.client_no_pipeline(require_key=True)
        with client:
            r = client.get("/api/health")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["status"], "ok")
            self.assertEqual(r.json()["service"], "ianal-evident-research")
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn("text/html", home.headers["content-type"])
            self.assertIn("iAnal", home.text)
            # no .env in the temp root -> LIVE run request rejected with 409 hint
            r = client.post("/api/runs", json={"company_id": "ianal", "request_type": "initiation"})
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["error"]["code"], "llm_not_configured")
            self.assertIn("LLM_API_KEY", r.json()["error"]["message"])
            self.assertEqual(len(self.ctrl.list_runs()), 0)
            # placeholder-only .env still not configured
            shutil.copyfile(REPO_ROOT / ".env.example", self.root / ".env")
            self.assertFalse(llm_configured(self.root))
            self.assertEqual(client.post("/api/runs", json={"request_type": "initiation"}).status_code, 409)
            # a real-looking local key makes the guard pass (dummy test value only)
            (self.root / ".env").write_text(
                "LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1\n"
                "LLM_API_KEY=oc_sk_unit_test_dummy_not_a_real_key\n"
                "LLM_MODEL=deepseek-v4.1-flash\n",
                encoding="utf-8",
            )
            self.assertTrue(llm_configured(self.root))
            r = client.post("/api/runs", json={"request_type": "initiation", "request_id": "api-health-1"})
            self.assertEqual(r.status_code, 201)
            self.assertEqual(r.json()["state"]["state"], "READY")
            self.assertNotIn("oc_sk_unit_test_dummy_not_a_real_key", r.text)

    def test_manual_lifecycle_pause_resume_cancel_feedback(self):
        app, client = self.client_no_pipeline(require_key=False)
        with client:
            r = client.post("/api/runs", json={"company_id": "ianal", "request_type": "initiation", "request_id": "manual-1"})
            self.assertEqual(r.status_code, 201)
            rid = r.json()["run_id"]
            self.assertFalse(r.json()["existing"])
            self.assertEqual(r.json()["state"]["state"], "READY")
            # duplicate request_id -> 200 existing, no second run
            r2 = client.post("/api/runs", json={"request_type": "initiation", "request_id": "manual-1"})
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(r2.json()["existing"])
            self.assertEqual(r2.json()["run_id"], rid)
            self.assertEqual(len(self.ctrl.list_runs()), 1)
            # list / get
            listed = client.get("/api/runs").json()
            self.assertEqual(listed["count"], 1)
            got = client.get(f"/api/runs/{rid}")
            self.assertEqual(got.status_code, 200)
            self.assertEqual(got.json()["run_id"], rid)
            self.assertEqual(got.json()["status"], "READY")
            for key in ("budgets", "findings_summary", "current_step", "mode", "updated_at", "round"):
                self.assertIn(key, got.json())
            self.assertNotIn(str(self.root), got.text)
            # errors
            self.assertEqual(client.get("/api/runs/run-20261220-000000-ffffff").status_code, 404)
            self.assertEqual(client.get("/api/runs/not-a-run").status_code, 404)
            self.assertEqual(client.post("/api/runs", json={"request_type": "bogus"}).status_code, 422)
            self.assertEqual(client.post(f"/api/runs/{rid}/approve").status_code, 409)
            # artifacts before delivery -> 409; unknown/traversal -> 404/422
            self.assertEqual(client.get(f"/api/runs/{rid}/artifacts/memo.zh.html").status_code, 409)
            self.assertEqual(client.get(f"/api/runs/{rid}/artifacts/unknown.txt").status_code, 404)
            self.assertIn(client.get(f"/api/runs/{rid}/artifacts/..%2F..%2Fstate.json").status_code, {400, 404, 422})
            # pause READY -> PAUSED immediately; repeat -> 409; resume -> READY; repeat -> 409
            p = client.post(f"/api/runs/{rid}/pause")
            self.assertEqual(p.status_code, 200)
            self.assertEqual(p.json()["state"], "PAUSED")
            self.assertEqual(p.json()["resume_state"], "READY")
            self.assertEqual(client.post(f"/api/runs/{rid}/pause").status_code, 409)
            rs = client.post(f"/api/runs/{rid}/resume")
            self.assertEqual(rs.status_code, 200)
            self.assertEqual(rs.json()["state"], "READY")
            self.assertEqual(client.post(f"/api/runs/{rid}/resume").status_code, 409)
            # resume on a non-paused run -> 409
            self.assertEqual(client.post(f"/api/runs/{rid}/resume").status_code, 409)
            # feedback is record-only (state revision unchanged, enabled/injection false)
            before = self.ctrl.get_state(rid)
            fb = client.post(f"/api/runs/{rid}/feedback", json={"text": "界面清晰，建议保留引用弹窗"})
            self.assertEqual(fb.status_code, 200)
            self.assertFalse(fb.json()["enabled"])
            self.assertFalse(fb.json()["injection"])
            self.assertIn("feedback_id", fb.json()["feedback"])
            after = self.ctrl.get_state(rid)
            self.assertEqual(before["state_revision"], after["state_revision"])
            self.assertEqual(before["state"], after["state"])
            exp_path = self.root / "data" / "experiences.json"
            self.assertTrue(exp_path.is_file())
            exp = json.loads(exp_path.read_text(encoding="utf-8"))
            self.assertFalse(exp["enabled"])
            self.assertFalse(exp["injection"])
            self.assertEqual(len(exp["records"]), 1)
            self.assertEqual(exp["records"][0]["run_id"], rid)
            self.assertEqual(client.post("/api/runs/run-20261220-000000-ffffff/feedback", json={"text": "x"}).status_code, 404)
            # cancel -> CANCELLED; repeat -> 409; pause/approve after terminal -> 409
            c = client.post(f"/api/runs/{rid}/cancel")
            self.assertEqual(c.status_code, 200)
            self.assertEqual(c.json()["state"], "CANCELLED")
            self.assertEqual(client.post(f"/api/runs/{rid}/cancel").status_code, 409)
            self.assertEqual(client.post(f"/api/runs/{rid}/pause").status_code, 409)
            self.assertEqual(client.post(f"/api/runs/{rid}/approve").status_code, 409)

    def test_stale_approval_conflict_via_controller(self):
        rid = self.ctrl.create_run()["run_id"]
        with self.assertRaises(Exception):
            self.ctrl.approve(rid)


class TestApiPipelineFlow(ApiTestBase):
    def test_full_sync_pipeline_delivery_and_artifact_whitelist(self):
        app, client = self.client_with_pipeline()
        with client:
            r = client.post("/api/runs", json={"company_id": "ianal", "request_type": "initiation", "request_id": "api-flow-1"})
            self.assertEqual(r.status_code, 201)
            rid = r.json()["run_id"]
            self.assertFalse(r.json()["existing"])
            # sync launch => pipeline already reached AWAITING_APPROVAL before the response summary is taken
            self.assertEqual(client.get(f"/api/runs/{rid}").json()["state"], "AWAITING_APPROVAL")
            # reject without comments -> 422 validation_error; state unchanged
            bad = client.post(f"/api/runs/{rid}/reject", json={})
            self.assertEqual(bad.status_code, 422)
            self.assertEqual(bad.json()["error"]["code"], "validation_error")
            self.assertEqual(client.get(f"/api/runs/{rid}").json()["state"], "AWAITING_APPROVAL")
            # reject with comments -> repair round 2 -> sync pipeline brings it back to AWAITING_APPROVAL
            rej = client.post(f"/api/runs/{rid}/reject", json={"comments": "请补充风险披露并解释假设"})
            self.assertEqual(rej.status_code, 200)
            st = client.get(f"/api/runs/{rid}").json()
            self.assertEqual(st["state"], "AWAITING_APPROVAL")
            self.assertEqual(st["round"], 2)
            # approve -> DELIVERED, manifest & exports available
            ap = client.post(f"/api/runs/{rid}/approve", json={"signed_by": "Owner"})
            self.assertEqual(ap.status_code, 200)
            self.assertEqual(ap.json()["state"], "DELIVERED")
            self.assertEqual(ap.json()["owner_signoff"]["status"], "approved")
            self.assertEqual(client.post(f"/api/runs/{rid}/approve").status_code, 409)
            man_r = client.get(f"/api/runs/{rid}/artifacts/delivery-manifest.json")
            self.assertEqual(man_r.status_code, 200)
            self.assertIn("application/json", man_r.headers["content-type"])
            man = man_r.json()
            self.assertEqual(man["workflow_outcome"], "DELIVERED")
            self.assertEqual(man["company"]["id"], "ianal")
            self.assertEqual(man["run"]["run_id"], rid)
            self.assertIsNone(man["model"]["rating"])
            # artifact whitelist: HTML / evidence JSON / CSV / review / sha file
            zh = client.get(f"/api/runs/{rid}/artifacts/memo.zh.html")
            self.assertEqual(zh.status_code, 200)
            self.assertIn("text/html", zh.headers["content-type"])
            self.assertIn("证据锚定公司研究备忘录", zh.text)
            self.assertIn("课程演示性模型输出，不构成投资建议", zh.text)
            en = client.get(f"/api/runs/{rid}/artifacts/memo.en.html")
            self.assertEqual(en.status_code, 200)
            self.assertIn("Evidence-Anchored Company Research Memo", en.text)
            ev = client.get(f"/api/runs/{rid}/artifacts/evidence/index.json")
            self.assertEqual(ev.status_code, 200)
            self.assertEqual(ev.json()["origin"], "public")
            csv_r = client.get(f"/api/runs/{rid}/artifacts/model/tables/valuation_scenarios.csv")
            self.assertEqual(csv_r.status_code, 200)
            self.assertIn("text/csv", csv_r.headers["content-type"])
            rev2 = client.get(f"/api/runs/{rid}/artifacts/reviews/round-02/review.json")
            self.assertEqual(rev2.status_code, 200)
            self.assertEqual(rev2.json()["verdict"], "clean")
            # non-clean round-01 review is not an exported artifact; unknown files / traversal blocked
            self.assertEqual(client.get(f"/api/runs/{rid}/artifacts/reviews/round-01/review.json").status_code, 404)
            self.assertEqual(client.get(f"/api/runs/{rid}/artifacts/secret.txt").status_code, 404)
            self.assertIn(client.get(f"/api/runs/{rid}/artifacts/%2e%2e%2f%2e%2e%2fstate.json").status_code, {400, 404, 422})
            self.assertIn(client.get(f"/api/runs/{rid}/artifacts/..%5Cstate.json").status_code, {400, 404, 422})
            sha_r = client.get(f"/api/runs/{rid}/artifacts/delivery-manifest.sha256")
            self.assertEqual(sha_r.status_code, 200)
            self.assertEqual(sha_r.text.strip(), artifacts.sha256_hex(man_r.content))
            # response never contains local absolute paths or secrets
            self.assertNotIn(str(self.root), zh.text + man_r.text + zh.text)

    def test_update_run_via_api_is_idempotent_and_deliverable(self):
        app, client = self.client_with_pipeline()
        with client:
            parent = client.post("/api/runs", json={"request_type": "initiation", "request_id": "api-parent-1"}).json()["run_id"]
            self.assertEqual(client.get(f"/api/runs/{parent}").json()["state"], "AWAITING_APPROVAL")
            self.assertEqual(client.post(f"/api/runs/{parent}/approve", json={"signed_by": "Owner"}).status_code, 200)
            # update run via API (no trigger_key -> server resolves from frozen update manifest)
            u = client.post("/api/runs", json={"request_type": "update", "parent_run_id": parent})
            self.assertEqual(u.status_code, 201)
            uid = u.json()["run_id"]
            self.assertFalse(u.json()["existing"])
            st = client.get(f"/api/runs/{uid}").json()
            self.assertEqual(st["state"], "AWAITING_APPROVAL")
            self.assertEqual(st["as_of"], "2026-10-29")
            self.assertEqual(st["run_type"], "update")
            self.assertEqual(st["parent_run_id"], parent)
            self.assertEqual(st["update"]["event_type"], "quarterly_report")
            self.assertEqual(st["update"]["invalidation"]["must_regenerate"], ["financials", "valuation", "summary"])
            # duplicate trigger -> 200 existing same run, no new run
            u2 = client.post("/api/runs", json={"request_type": "update", "parent_run_id": parent})
            self.assertEqual(u2.status_code, 200)
            self.assertTrue(u2.json()["existing"])
            self.assertEqual(u2.json()["run_id"], uid)
            runs = client.get("/api/runs").json()["runs"]
            self.assertEqual(len([r for r in runs if r.get("run_type") == "update"]), 1)
            # approve update run -> exported manifest keeps update linkage & new as_of
            ap = client.post(f"/api/runs/{uid}/approve", json={})
            self.assertEqual(ap.status_code, 200)
            man = client.get(f"/api/runs/{uid}/artifacts/delivery-manifest.json").json()
            self.assertEqual(man["run"]["request_type"], "update")
            self.assertEqual(man["run"]["parent_run_id"], parent)
            self.assertEqual(man["run"]["as_of"], "2026-10-29")
            self.assertEqual(man["run"]["event_id"], "UPD-MOORE-2026Q3-01")
            self.assertEqual(man["evidence"]["count"], 4)
            zh = client.get(f"/api/runs/{uid}/artifacts/memo.zh.html")
            self.assertIn("2026-10-29", zh.text)

    def test_concurrent_api_approve_only_one_succeeds(self):
        rid = self.ctrl.create_run()["run_id"]
        res, _ = drive_to_awaiting_approval(self.ctrl, rid)
        self.assertEqual(res["status"], "awaiting_approval")
        app = create_app(self.root, controller=self.ctrl, require_key=False)

        def call_approve(_):
            with TestClient(app) as c:
                return c.post(f"/api/runs/{rid}/approve", json={"signed_by": "Owner"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(call_approve, range(2)))
        self.assertEqual(codes, [200, 409])
        self.assertEqual(self.ctrl.get_state(rid)["state"], "DELIVERED")
        self.assertTrue((self.root / "output" / rid / "delivery-manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
