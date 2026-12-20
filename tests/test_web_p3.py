"""P3 web layer tests: Jinja2 pages, static assets, bilingual preview, model/evidence/review APIs,
mock pipeline through the API, and read-only RECORDED-REFERENCE replay pages.

All tests run against temporary roots with fake clocks and the deterministic MockLLMClient;
no network, no real .env, no real runs/ or output/ are touched.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.pipeline import run_mock_pipeline
from app.core import manifest as manifest_mod
from app.core import recorded as recorded_mod
from app.core.controller import Controller
from app.main import create_app
from tests.p2_fixtures import FakeClock, copy_frozen_data


class WebTestBase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-web-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def make_client(self, *, pipeline=None, require_key: bool = False) -> TestClient:
        app = create_app(
            self.root,
            controller=self.ctrl,
            pipeline=pipeline,
            launch=lambda fn: fn(),
            require_key=require_key,
        )
        return TestClient(app)


class TestWebPagesAndStatic(WebTestBase):
    def test_pages_render_without_runs_and_no_key_hint(self):
        with self.make_client(require_key=True) as client:
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn("text/html", home.headers["content-type"])
            for token in (
                "iAnal",
                "摩尔线程（688795.SH）",
                'id="start-initiation"',
                'id="start-update"',
                'id="llm-warning"',
                "未检测到有效本地 .env LLM 配置",
                'src="/static/app.js"',
                'href="/static/style.css"',
            ):
                self.assertIn(token, home.text)
            self.assertNotIn("{%", home.text)
            self.assertNotIn("{{", home.text)

            about = client.get("/about")
            self.assertEqual(about.status_code, 200)
            for token in ("关于 iAnal", "未实现完整 Evo", "RECORDED-REFERENCE", "不构成投资建议", "数据来源"):
                self.assertIn(token, about.text)

            recorded = client.get("/recorded")
            self.assertEqual(recorded.status_code, 200)
            self.assertIn("尚无回放快照", recorded.text)
            self.assertIn("RECORDED-REFERENCE", recorded.text)
            self.assertIn("只读回放，非实时", recorded.text)

            css = client.get("/static/style.css")
            self.assertEqual(css.status_code, 200)
            self.assertIn("text/css", css.headers["content-type"])
            js = client.get("/static/app.js")
            self.assertEqual(js.status_code, 200)
            for token in ("/api/runs", "citation-popover", "reviews/latest", "preview/"):
                self.assertIn(token, js.text)

            # Unknown runs and recorded snapshot ids -> 404 JSON envelope
            missing = client.get("/runs/run-20261220-000000-dead00")
            self.assertEqual(missing.status_code, 404)
            missing_replay = client.get("/recorded/run-20261220-000000-dead00")
            self.assertEqual(missing_replay.status_code, 404)

            # LIVE create is rejected without a real-looking local key (never prints env values)
            r = client.post("/api/runs", json={"request_type": "initiation", "request_id": "web-no-key"})
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["error"]["code"], "llm_not_configured")
            self.assertEqual(len(self.ctrl.list_runs()), 0)

            # Empty health + version reflect P3
            h = client.get("/api/health").json()
            self.assertEqual(h["api_version"], "p3")
            self.assertEqual(h["package_version"], "0.3.0")


class TestMockPipelineViaWeb(WebTestBase):
    def _create_and_run(self, client: TestClient) -> str:
        r = client.post("/api/runs", json={"request_type": "initiation", "request_id": "web-mock-1"})
        self.assertEqual(r.status_code, 201, r.text)
        body = r.json()
        self.assertEqual(body["state"]["state"], "AWAITING_APPROVAL")
        return body["run_id"]

    def test_workbench_pages_and_api_views(self):
        with self.make_client(pipeline=run_mock_pipeline) as client:
            rid = self._create_and_run(client)
            summary = client.get(f"/api/runs/{rid}").json()
            self.assertEqual(summary["state"], "AWAITING_APPROVAL")
            self.assertEqual(summary["run_id"], rid)

            # Workbench HTML for the run renders (polling JS fetches JSON below)
            page = client.get(f"/runs/{rid}")
            self.assertEqual(page.status_code, 200)
            for token in (
                f'data-run-id="{rid}"',
                "报告预览",
                "证据库",
                "模型与目标价",
                "评审与门禁",
                "交付清单",
                "citation-popover",
                'id="btn-approve"',
                'id="feedback-form"',
                'id="btn-lang-zh"',
                'id="btn-lang-en"',
                "仅记录，不注入",
            ):
                self.assertIn(token, page.text)
            self.assertNotIn("{%", page.text)
            self.assertNotIn("{{", page.text)

            # Bilingual previews: target price is rendered with the illustrative label
            zh = client.get(f"/api/runs/{rid}/preview/zh")
            self.assertEqual(zh.status_code, 200)
            self.assertIn("text/html", zh.headers["content-type"])
            self.assertIn("摩尔线程", zh.text)
            self.assertIn("演示性", zh.text)
            self.assertIn("目标价", zh.text)
            self.assertIn("688795.SH", zh.text)
            self.assertIn("不构成投资建议", zh.text)
            self.assertNotIn("{{FIG:", zh.text)
            self.assertNotIn("[EV-000001]", zh.text.split("<body", 1)[0])

            en = client.get(f"/api/runs/{rid}/preview/en")
            self.assertEqual(en.status_code, 200)
            self.assertIn("Moore Threads", en.text)
            self.assertIn("Illustrative", en.text)
            self.assertIn("target price", en.text.lower())
            self.assertIn("not investment advice", en.text.lower())
            self.assertNotIn("{{FIG:", en.text)
            self.assertNotEqual(zh.text, en.text)
            # Cross-language switch: both target price placeholders resolve to the same figure
            self.assertIn("103.62", zh.text)
            self.assertIn("103.62", en.text)
            bad_lang = client.get(f"/api/runs/{rid}/preview/fr")
            self.assertEqual(bad_lang.status_code, 422)

            # Evidence API
            ev = client.get(f"/api/runs/{rid}/evidence")
            self.assertEqual(ev.status_code, 200)
            evj = ev.json()
            self.assertEqual(len(evj["evidence_items"]), 30)
            self.assertEqual(evj["evidence_items"][0]["evidence_id"], "EV-000001")
            item0 = evj["evidence_items"][0]
            self.assertEqual(item0["source_id"], "SRC-AR2025-01")
            self.assertTrue(item0["quote"])
            self.assertTrue(item0["source_url"].startswith("http"))
            self.assertLessEqual(item0["available_at"], evj.get("as_of") or "2026-09-30")

            # Model API: every figure formatted; target price marked illustrative, rating null
            mv = client.get(f"/api/runs/{rid}/model")
            self.assertEqual(mv.status_code, 200)
            mvj = mv.json()
            self.assertEqual(mvj["as_of"], "2026-09-30")
            self.assertEqual(len(mvj["figures"]), 72)
            tp = mvj["target_price"]
            self.assertEqual(tp["figure_id"], "FIG-TARGET-PRICE")
            self.assertEqual(tp["value"], 103.62)
            self.assertEqual(tp["display"], "¥103.62")
            self.assertTrue(tp["is_illustrative"])
            self.assertIsNone(tp["rating"])
            fids = {f["figure_id"] for f in mvj["figures"]}
            for fid in (
                "FIG-REV-FY2025", "FIG-DCF-BEAR", "FIG-DCF-BASE", "FIG-DCF-BULL",
                "FIG-WEIGHT-BASE", "FIG-WACC-BASE", "FIG-G-BASE",
                "FIG-FCF-BASE-Y1", "FIG-FCF-BASE-Y5", "FIG-SENS-W2-G0",
                "FIG-SENS-W1-G1", "FIG-SENS-WACC-HIGH", "FIG-SENS-G-LOW",
            ):
                self.assertIn(fid, fids)
            self.assertTrue(mvj["assumptions"] and all(a["is_estimate"] for a in mvj["assumptions"]))
            self.assertEqual(len(mvj["tables"]), 6)
            table_ids = {t["table_id"] for t in mvj["tables"]}
            self.assertEqual(
                table_ids,
                {"valuation_scenarios", "sensitivity_wacc_g", "valuation_weights", "assumption_inputs", "sensitivity_axes", "reported_figures"},
            )

            # Latest review API: clean review bound to the frozen candidate hash
            rv = client.get(f"/api/runs/{rid}/reviews/latest")
            self.assertEqual(rv.status_code, 200)
            rvj = rv.json()
            self.assertEqual(rvj["review"]["verdict"], "clean")
            self.assertTrue(rvj["summary"]["clean"])
            self.assertEqual(rvj["summary"]["candidate_hash"], summary["candidate"]["candidate_hash"])
            self.assertEqual(rvj["review"]["candidate_hash"], summary["candidate"]["candidate_hash"])

            # Feedback is record-only: enabled=false, injection=false, not injected into runs
            fr = client.post(f"/api/runs/{rid}/feedback", json={"text": "演示反馈：估值假设说明可更细", "source": "owner"})
            self.assertEqual(fr.status_code, 200)
            self.assertFalse(fr.json()["enabled"])
            self.assertFalse(fr.json()["injection"])
            exp = json.loads((self.root / "data" / "experiences.json").read_text(encoding="utf-8"))
            self.assertFalse(exp["enabled"])
            self.assertFalse(exp["injection"])
            rows = exp["records"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["text"], "演示反馈：估值假设说明可更细")
            self.assertEqual(rows[0]["run_id"], rid)
            self.assertFalse(rows[0]["injection"])

            # Owner approval through the API -> DELIVERED export; subsequent preview uses delivered HTML
            ap = client.post(f"/api/runs/{rid}/approve", json={"signed_by": "Owner"})
            self.assertEqual(ap.status_code, 200)
            self.assertEqual(ap.json()["state"], "DELIVERED")
            out_dir = self.root / "output" / rid
            self.assertTrue((out_dir / "delivery-manifest.json").is_file())
            inputs = __import__("app.core.inputs", fromlist=["load_subject_inputs"]).load_subject_inputs(self.root)
            manifest = json.loads((out_dir / "delivery-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest_mod.check_manifest(manifest, out_dir, inputs.config), [])
            self.assertEqual(manifest["workflow_outcome"], "DELIVERED")
            self.assertEqual(manifest["owner_signoff"]["signed_by"], "Owner")
            delivered_zh = (out_dir / "memo.zh.html").read_text(encoding="utf-8")
            self.assertEqual(client.get(f"/api/runs/{rid}/preview/zh").text, delivered_zh)
            self.assertIn("103.62", delivered_zh)

            # Run page still renders for a delivered run (terminal state)
            done_page = client.get(f"/runs/{rid}")
            self.assertEqual(done_page.status_code, 200)
            self.assertIn("DELIVERED", done_page.text)

    def test_update_run_mock_pipeline_through_api(self):
        with self.make_client(pipeline=run_mock_pipeline) as client:
            first = client.post("/api/runs", json={"request_type": "initiation", "request_id": "web-upd-base"})
            self.assertEqual(first.status_code, 201)
            base_id = first.json()["run_id"]
            client.post(f"/api/runs/{base_id}/approve", json={"signed_by": "Owner"})
            upd = client.post(
                "/api/runs",
                json={"request_type": "update", "parent_run_id": base_id, "request_id": "web-upd-1"},
            )
            self.assertEqual(upd.status_code, 201, upd.text)
            upd_id = upd.json()["run_id"]
            self.assertEqual(upd.json()["state"]["state"], "AWAITING_APPROVAL")
            s = self.ctrl.get_state(upd_id)
            self.assertEqual(s["run_type"], "update")
            self.assertEqual(s["as_of"], "2026-10-29")
            self.assertEqual(s["parent_run_id"], base_id)
            mv = client.get(f"/api/runs/{upd_id}/model").json()
            self.assertEqual(mv["as_of"], "2026-10-29")
            self.assertEqual(len(mv["assumptions"]), 3)
            self.assertTrue(all(a["is_estimate"] is True for a in mv["assumptions"]))
            # Update workbench page renders with the same contract
            page = client.get(f"/runs/{upd_id}")
            self.assertEqual(page.status_code, 200)
            self.assertIn(f'data-run-id="{upd_id}"', page.text)

    def test_views_unavailable_before_candidate(self):
        with self.make_client() as client:
            r = client.post("/api/runs", json={"request_type": "initiation", "request_id": "web-ready-only"})
            self.assertEqual(r.status_code, 201)
            rid = r.json()["run_id"]
            self.assertEqual(r.json()["state"]["state"], "READY")
            for path, code in (
                (f"/api/runs/{rid}/preview/zh", "preview_not_available"),
                (f"/api/runs/{rid}/evidence", "evidence_not_available"),
                (f"/api/runs/{rid}/model", "model_not_available"),
                (f"/api/runs/{rid}/reviews/latest", "review_not_available"),
            ):
                resp = client.get(path)
                self.assertEqual(resp.status_code, 404, path)
                self.assertEqual(resp.json()["error"]["code"], code, path)
            # Workbench page itself still renders before any candidate exists
            page = client.get(f"/runs/{rid}")
            self.assertEqual(page.status_code, 200)
            self.assertIn(f'data-run-id="{rid}"', page.text)


class TestRecordedReplayPages(WebTestBase):
    def setUp(self):
        super().setUp()
        self.rid = self.ctrl.create_run(request_id="web-recorded-1")["run_id"]
        run_mock_pipeline(self.ctrl, self.rid)
        self.ctrl.approve(self.rid, signed_by="Owner")
        self.meta = recorded_mod.save_recorded_snapshot(self.root, self.rid)

    def test_recorded_pages_are_read_only_and_serve_snapshot_artifacts(self):
        with self.make_client(pipeline=run_mock_pipeline) as client:
            index = client.get("/recorded")
            self.assertEqual(index.status_code, 200)
            for token in (self.rid, "RECORDED-REFERENCE", "只读回放，非实时", "共 1 条", f'href="/recorded/{self.rid}"'):
                self.assertIn(token, index.text)
            self.assertNotIn("{%", index.text)

            detail = client.get(f"/recorded/{self.rid}")
            self.assertEqual(detail.status_code, 200)
            for token in (
                "只读回放，非实时",
                self.rid,
                "2026-09-30",
                "DELIVERED",
                f"/recorded/{self.rid}/memo/zh",
                f"/recorded/{self.rid}/memo/en",
                f"/recorded/{self.rid}/manifest",
                f"/recorded/{self.rid}/evidence",
                f"/recorded/{self.rid}/model",
                "只读说明",
            ):
                self.assertIn(token, detail.text)
            # No write controls or live polling on the replay page
            for forbidden in (
                'id="btn-approve"',
                'id="btn-reject"',
                'id="btn-pause"',
                'id="btn-resume"',
                'id="btn-cancel"',
                'id="feedback-form"',
                "setInterval",
                "/approve",
                "/feedback",
            ):
                self.assertNotIn(forbidden, detail.text, forbidden)
            self.assertNotIn("{%", detail.text)

            # Snapshot memos are static copies (byte-identical to the delivered export)
            for lang in ("zh", "en"):
                resp = client.get(f"/recorded/{self.rid}/memo/{lang}")
                self.assertEqual(resp.status_code, 200)
                self.assertIn("text/html", resp.headers["content-type"])
                self.assertEqual(
                    resp.content,
                    (self.root / "output" / self.rid / f"memo.{lang}.html").read_bytes(),
                )
            zh = client.get(f"/recorded/{self.rid}/memo/zh").text
            en = client.get(f"/recorded/{self.rid}/memo/en").text
            self.assertIn("摩尔线程", zh)
            self.assertIn("103.62", zh)
            self.assertIn("Moore Threads", en)
            self.assertIn("103.62", en)
            self.assertEqual(client.get(f"/recorded/{self.rid}/memo/fr").status_code, 422)

            manifest = client.get(f"/recorded/{self.rid}/manifest")
            self.assertEqual(manifest.status_code, 200)
            self.assertEqual(manifest.json()["workflow_outcome"], "DELIVERED")
            evidence = client.get(f"/recorded/{self.rid}/evidence").json()
            self.assertEqual(len(evidence["evidence_items"]), 30)
            model = client.get(f"/recorded/{self.rid}/model").json()
            self.assertTrue(model["target_price"]["is_illustrative"])
            self.assertIsNone(model["target_price"]["rating"])
            self.assertEqual(model["target_price"]["value"], 103.62)

            # Traversal / unknown ids are rejected
            self.assertEqual(client.get(f"/recorded/{self.rid}/memo/..%2F..%2Frecorded.json").status_code, 404)
            self.assertEqual(client.get("/recorded/run-20261220-000000-ffff00").status_code, 404)
            self.assertEqual(client.get("/recorded/not-a-run-id/memo/zh").status_code, 404)

            # Recorded snapshot is isolated from live run state: the replay still works
            # after the live run directory is removed from runs/ (snapshot is self-contained).
            import shutil

            shutil.rmtree(self.root / "runs" / self.rid)
            self.assertEqual(client.get(f"/recorded/{self.rid}").status_code, 200)
            self.assertEqual(client.get(f"/recorded/{self.rid}/memo/en").status_code, 200)
            self.assertEqual(client.get(f"/recorded/{self.rid}/manifest").status_code, 200)

            # The live run is no longer available once its run dir is gone -> no live routes leak
            self.assertEqual(client.get(f"/api/runs/{self.rid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
