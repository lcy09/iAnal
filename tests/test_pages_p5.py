"""P5 tests: RECORDED-REFERENCE snapshots, GitHub Pages static replay build, and workflow contracts.

All tests use temporary roots built from the frozen fixture data; no network, no real .env,
no real LLM, and no writes to the repository's real runs/, output/ or data/recorded/.
"""

from __future__ import annotations

import functools
import http.server
import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from app.agents.pipeline import run_mock_pipeline
from app.core import recorded as recorded_mod
from app.core.controller import Controller
from scripts.build_pages import build_pages
from tests.p2_fixtures import FakeClock, copy_frozen_data

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_pages.py"
STATIC_ASSET_DIR = REPO_ROOT / "app" / "static"


class PagesTestBase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-pages-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)
        self.init_id = self.ctrl.create_run(request_id="p5-init")["run_id"]
        run_mock_pipeline(self.ctrl, self.init_id)
        self.ctrl.approve(self.init_id, signed_by="Owner")
        self.update_id = self.ctrl.create_run(
            request_type="update", parent_run_id=self.init_id, request_id="p5-update"
        )["run_id"]
        run_mock_pipeline(self.ctrl, self.update_id)
        self.ctrl.approve(self.update_id, signed_by="Owner")
        # Snapshot update first then init so index order can vary independently; tests locate by run_id.
        recorded_mod.save_recorded_snapshot(self.root, self.update_id)
        recorded_mod.save_recorded_snapshot(self.root, self.init_id)
        self.out = self.root / "_site"

    def tearDown(self):
        self._td.cleanup()

    def build(self) -> dict:
        result = build_pages(self.root, self.out)
        self.assertTrue(result["ok"])
        return result


class TestRecordedSnapshotsP5(PagesTestBase):
    def test_snapshots_are_readonly_complete_and_byte_identical(self):
        idx = recorded_mod.load_recorded_index(self.root)
        self.assertEqual({x["run_id"] for x in idx}, {self.init_id, self.update_id})
        for rid in (self.init_id, self.update_id):
            meta = recorded_mod.load_recorded(self.root, rid)
            self.assertIsNotNone(meta)
            self.assertEqual(meta["mode"], "RECORDED-REFERENCE")
            self.assertFalse(meta["is_live"])
            self.assertIn("非实时", meta["label"])
            self.assertEqual(meta["outcome"], "DELIVERED")
            snap = self.root / "data" / "recorded" / rid
            out_dir = self.root / "output" / rid
            for rel in (
                "memo.zh.html",
                "memo.en.html",
                "delivery-manifest.json",
                "delivery-manifest.sha256",
                "evidence/index.json",
                "model/outputs.json",
                "candidate.json",
            ):
                self.assertEqual((snap / rel).read_bytes(), (out_dir / rel).read_bytes(), rel)
            self.assertTrue((snap / "recorded.json").is_file())
            self.assertTrue((snap / "reviews").is_dir())
        self.assertEqual(recorded_mod.load_recorded(self.root, self.init_id)["as_of"], "2026-09-30")
        self.assertEqual(recorded_mod.load_recorded(self.root, self.update_id)["as_of"], "2026-10-29")


class TestBuildPagesP5(PagesTestBase):
    def test_build_pages_copies_snapshots_byte_exact_and_emits_assets(self):
        # Simulate a legacy frozen memo with six-digit visible citation labels; the static
        # build must shorten only the visible labels while keeping anchors/data IDs intact.
        from app.tools.report import display_evidence_labels_html

        legacy_snap = self.root / "data" / "recorded" / self.init_id / "memo.zh.html"
        legacy_text = legacy_snap.read_text(encoding="utf-8")
        legacy_text = legacy_text.replace(
            'data-evidence-id="EV-000001">[EV-001]<',
            'data-evidence-id="EV-000001">[EV-000001]<',
        )
        legacy_snap.write_text(legacy_text, encoding="utf-8", newline="")
        self.assertIn("[EV-000001]", legacy_text)

        result = self.build()
        self.assertEqual(result["mode"], "STATIC")
        self.assertIn("非实时", result["label"])
        self.assertFalse(result["is_live"])
        self.assertEqual({s["run_id"] for s in result["snapshots"]}, {self.init_id, self.update_id})
        out = self.out
        for rel in ("index.html", "about.html", "404.html", "recorded/index.html", ".nojekyll"):
            self.assertTrue((out / rel).is_file(), rel)
        self.assertEqual((out / ".nojekyll").read_bytes(), b"")
        for name in ("style.css", "static_pages.css", "replay.js"):
            self.assertEqual((out / "assets" / name).read_bytes(), (STATIC_ASSET_DIR / name).read_bytes(), name)
        self.assertEqual((out / "assets" / "replay.js").read_bytes(), (STATIC_ASSET_DIR / "replay.js").read_bytes())

        src_snap = self.root / "data" / "recorded" / self.init_id
        dst_snap = out / "recorded" / self.init_id
        for dst_rel, src_rel in (
            ("memo/zh.html", "memo.zh.html"),
            ("memo/en.html", "memo.en.html"),
            ("manifest.json", "delivery-manifest.json"),
            ("manifest.sha256", "delivery-manifest.sha256"),
            ("evidence.json", "evidence/index.json"),
            ("model.json", "model/outputs.json"),
            ("recorded.json", "recorded.json"),
            ("candidate.json", "candidate.json"),
        ):
            if dst_rel.startswith("memo/"):
                src_text = (src_snap / src_rel).read_bytes().decode("utf-8")
                expected = display_evidence_labels_html(src_text).encode("utf-8")
                self.assertEqual((dst_snap / dst_rel).read_bytes(), expected, dst_rel)
            else:
                self.assertEqual((dst_snap / dst_rel).read_bytes(), (src_snap / src_rel).read_bytes(), dst_rel)
        # Visible labels are compact; anchors/data IDs remain canonical six-digit evidence IDs.
        built_zh = (dst_snap / "memo/zh.html").read_text(encoding="utf-8")
        self.assertIn('href="#ev-000001"', built_zh)
        self.assertIn('data-evidence-id="EV-000001"', built_zh)
        self.assertIn(">[EV-001]</a>", built_zh)
        self.assertNotIn(">[EV-000001]</a>", built_zh)
        self.assertNotIn("<strong>[EV-000001]</strong>", built_zh)
        self.assertTrue((dst_snap / "review.json").is_file())
        self.assertEqual(len(list((dst_snap / "tables").glob("*.csv"))), 6)
        # Other frozen artifacts stay byte-identical to the real delivered export; the built
        # memo equals the delivered export's compact-label form.
        self.assertEqual((dst_snap / "manifest.json").read_bytes(), (self.root / "output" / self.init_id / "delivery-manifest.json").read_bytes())
        self.assertEqual((dst_snap / "memo/zh.html").read_bytes(), (self.root / "output" / self.init_id / "memo.zh.html").read_bytes())

    def test_static_pages_are_relative_non_realtime_and_have_no_live_surface(self):
        self.build()
        html_files = sorted(self.out.rglob("*.html"))
        # 4 site shell pages + 2 snapshot shell pages + 2 snapshots × 2 frozen memo HTML files
        self.assertEqual(len(html_files), 10)
        shell_pages = [p for p in html_files if p.parent.name != "memo"]
        self.assertEqual(len(shell_pages), 6)
        forbidden = (
            "/api/",
            "<form",
            "fetch(",
            "XMLHttpRequest",
            "btn-approve",
            "btn-reject",
            "btn-pause",
            "btn-resume",
            "btn-cancel",
            "feedback-form",
            "http://127.0.0.1",
            "http://localhost",
            "innerHTML",
            "document.cookie",
            "localStorage",
        )
        for page in shell_pages:
            text = page.read_text(encoding="utf-8")
            self.assertIn("STATIC 回放，非实时", text, page.name)
            self.assertNotIn("{%", text, page.name)
            self.assertNotIn("{{", text, page.name)
            for bad in forbidden:
                self.assertNotIn(bad, text, f"{page.name}: {bad}")
            for abs_attr in ('href="/', "src=\"/", "href='/'", "src='/'"):
                self.assertNotIn(abs_attr, text, f"{page.name}: {abs_attr}")
            # every local href/src must resolve relative to the page
            import re

            for attr in ("href", "src"):
                for m in re.finditer(rf'{attr}="([^"]+)"', text):
                    target = m.group(1)
                    if target.startswith(("http://", "https://", "#", "mailto:", "data:")):
                        continue
                    resolved = (page.parent / target.split("#", 1)[0]).resolve()
                    self.assertTrue(resolved.is_file(), f"{page.name}: missing {attr}={target}")
                    self.assertTrue(str(resolved).lower().startswith(str(self.out.resolve()).lower()), f"{page.name}: escapes site {target}")
        js = (self.out / "assets" / "replay.js").read_text(encoding="utf-8")
        for bad in ("fetch(", "XMLHttpRequest", "innerHTML", "document.cookie", "/api/"):
            self.assertNotIn(bad, js)
        self.assertIn("data-memo-base", js)
        self.assertIn("rec-btn-zh", js)
        self.assertIn("rec-btn-en", js)

    def test_snapshot_pages_index_and_about_contracts(self):
        self.build()
        index = (self.out / "index.html").read_text(encoding="utf-8")
        for rid in (self.init_id, self.update_id):
            self.assertIn(rid, index)
            self.assertIn(f"recorded/{rid}/index.html", index)
            self.assertIn(f"recorded/{rid}/memo/zh.html", index)
            self.assertIn(f"recorded/{rid}/memo/en.html", index)
        for token in ("首次覆盖", "2026Q3 季报更新", "2026-09-30", "2026-10-29", "¥103.62", "DELIVERED", "未实现完整 Evo"):
            self.assertIn(token, index)

        detail = (self.out / "recorded" / self.init_id / "index.html").read_text(encoding="utf-8")
        init_model = json.loads((self.out / "recorded" / self.init_id / "model.json").read_text(encoding="utf-8"))
        init_manifest = json.loads((self.out / "recorded" / self.init_id / "manifest.json").read_text(encoding="utf-8"))
        init_ev_count = init_manifest["evidence"]["count"]
        init_fig_count = len(init_model["figures"])
        for token in (
            self.init_id,
            "STATIC 回放，非实时",
            'data-replay-mode="STATIC"',
            'id="recorded-frame"',
            'src="memo/zh.html"',
            'sandbox="allow-same-origin"',
            'id="rec-btn-zh"',
            'id="rec-btn-en"',
            'src="../../assets/replay.js"',
            'href="memo/zh.html"',
            'href="memo/en.html"',
            'href="manifest.json"',
            'href="manifest.sha256"',
            'href="evidence.json"',
            'href="model.json"',
            'href="review.json"',
            'href="recorded.json"',
            'href="tables/',
            "¥103.62",
            "rating = null",
            "首次覆盖",
            f'">{init_ev_count}</span>',
            f'">{init_fig_count}</span>',
            "clean",
            "Owner",
        ):
            self.assertIn(token, detail)
        self.assertNotIn("btn-approve", detail)
        self.assertIn("只读说明", detail)

        upd = (self.out / "recorded" / self.update_id / "index.html").read_text(encoding="utf-8")
        upd_manifest = json.loads((self.out / "recorded" / self.update_id / "manifest.json").read_text(encoding="utf-8"))
        upd_model = json.loads((self.out / "recorded" / self.update_id / "model.json").read_text(encoding="utf-8"))
        for token in (
            self.update_id,
            self.init_id,
            "2026-10-29",
            "2026Q3 季报更新",
            f'">{upd_manifest["evidence"]["count"]}</span>',
            f'">{len(upd_model["figures"])}</span>',
            str(upd_manifest["run"]["event_id"]),
        ):
            self.assertIn(token, upd)
        rec_idx = (self.out / "recorded" / "index.html").read_text(encoding="utf-8")
        for rid in (self.init_id, self.update_id):
            self.assertIn(f'href="{rid}/index.html"', rec_idx)
        about = (self.out / "about.html").read_text(encoding="utf-8")
        for token in ("未实现完整 Evo", "STATIC 回放，非实时", "RECORDED-REFERENCE", "不构成投资建议"):
            self.assertIn(token, about)
        nf = (self.out / "404.html").read_text(encoding="utf-8")
        self.assertIn("未找到该静态回放页面", nf)

    def test_build_pages_rejects_empty_snapshots_and_unsafe_out(self):
        empty_root = copy_frozen_data(tempfile.mkdtemp(prefix="ianal-pages-empty-"))
        try:
            with self.assertRaises(RuntimeError):
                build_pages(empty_root, empty_root / "_site")
            with self.assertRaises(RuntimeError):
                build_pages(self.root, self.root)
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(BUILD_SCRIPT), "--root", str(empty_root), "--out", str(empty_root / "_site")],
                cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertFalse(payload["ok"])
            self.assertIn("RECORDED-REFERENCE", payload["error"])
        finally:
            import shutil

            shutil.rmtree(empty_root, ignore_errors=True)

    def test_static_site_serves_anonymously_without_backend(self):
        self.build()

        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 - silence test server logs
                return

        handler = functools.partial(QuietHandler, directory=str(self.out))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            def fetch(path: str) -> tuple[int, bytes, str]:
                with urllib.request.urlopen(base + path, timeout=10) as resp:
                    return resp.status, resp.read(), resp.headers.get("Content-Type", "")

            status, body, ctype = fetch("/index.html")
            self.assertEqual(status, 200)
            self.assertIn("text/html", ctype)
            text = body.decode("utf-8")
            self.assertIn("STATIC 回放，非实时", text)
            for rid in (self.init_id, self.update_id):
                self.assertIn(f"recorded/{rid}/index.html", text)
            status, body, _ = fetch(f"/recorded/{self.init_id}/index.html")
            self.assertEqual(status, 200)
            self.assertIn("STATIC 回放，非实时", body.decode("utf-8"))
            status, body, _ = fetch(f"/recorded/{self.init_id}/memo/zh.html")
            self.assertEqual(status, 200)
            self.assertEqual(body, (self.root / "output" / self.init_id / "memo.zh.html").read_bytes())
            status, body, _ = fetch(f"/recorded/{self.init_id}/manifest.json")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["workflow_outcome"], "DELIVERED")
            status, body, _ = fetch("/recorded/index.html")
            self.assertIn(f"{self.update_id}/index.html", body.decode("utf-8"))
            status, body, _ = fetch("/assets/replay.js")
            self.assertEqual(status, 200)
            self.assertIn("rec-btn-zh", body.decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()


class TestWorkflowsP5(unittest.TestCase):
    def test_ci_and_pages_workflows_contract(self):
        ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        pages = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        for token in ("pull_request", "workflow_dispatch", "python-version: \"3.13\"", "requirements.txt", "unittest discover -s tests", "pytest -q", "node --check app/static/app.js", "node --check app/static/replay.js", "scripts/build_pages.py --out _site"):
            self.assertIn(token, ci)
        for token in (
            "branches: [main]",
            "pages: write",
            "id-token: write",
            "actions/configure-pages@",
            "actions/upload-pages-artifact@",
            "actions/deploy-pages@",
            "path: _site",
            "scripts/build_pages.py --out _site",
            "github-pages",
            "workflow_dispatch",
        ):
            self.assertIn(token, pages)
        for wf in (ci, pages):
            self.assertNotIn("LLM_API_KEY", wf)
            self.assertNotIn("git push", wf)
            self.assertNotIn("secrets.", wf)
        self.assertNotIn("pull_request", pages)
        self.assertTrue((REPO_ROOT / "scripts" / "build_pages.py").is_file())
        self.assertTrue((REPO_ROOT / "app" / "templates" / "static_pages" / "base.html").is_file())


if __name__ == "__main__":
    unittest.main()
