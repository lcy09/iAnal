"""P3 script tests: scripts/make_recorded.py (RECORDED-REFERENCE) and scripts/export_evidence.py (audit)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.agents.pipeline import run_mock_pipeline
from app.core import recorded as recorded_mod
from app.core.controller import Controller
from tests.p2_fixtures import FakeClock, copy_frozen_data

REPO_ROOT = Path(__file__).resolve().parents[1]


class ScriptTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-scripts-")
        self.root = copy_frozen_data(self._td.name)
        self.ctrl = Controller(self.root, clock=FakeClock())
        self.rid = self.ctrl.create_run(request_id="script-run-1")["run_id"]
        run_mock_pipeline(self.ctrl, self.rid)
        self.ctrl.approve(self.rid, signed_by="Owner")
        self.out_dir = self.root / "output" / self.rid

    def tearDown(self):
        self._td.cleanup()

    def run_script(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(REPO_ROOT / "scripts" / name), *args],
            cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8",
        )

    def last_json(self, proc: subprocess.CompletedProcess) -> dict:
        lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
        return json.loads(lines[-1]) if lines else {}


class TestMakeRecorded(ScriptTestBase):
    def test_make_recorded_creates_readonly_snapshot_and_index(self):
        proc = self.run_script("make_recorded.py", "--run-id", self.rid, "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = self.last_json(proc)
        self.assertTrue(out["ok"])
        self.assertEqual(out["mode"], "RECORDED-REFERENCE")
        self.assertIn("非实时", out["label"])
        self.assertEqual(out["run_id"], self.rid)
        rec_dir = self.root / "data" / "recorded" / self.rid
        meta = json.loads((rec_dir / "recorded.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["mode"], "RECORDED-REFERENCE")
        self.assertFalse(meta["is_live"])
        self.assertEqual(meta["run_id"], self.rid)
        self.assertEqual(meta["outcome"], "DELIVERED")
        self.assertEqual(meta["as_of"], "2026-09-30")
        self.assertIn("非实时", meta["label"])
        self.assertTrue((rec_dir / "memo.zh.html").is_file())
        self.assertTrue((rec_dir / "memo.en.html").is_file())
        self.assertTrue((rec_dir / "delivery-manifest.json").is_file())
        self.assertTrue((rec_dir / "delivery-manifest.sha256").is_file())
        # snapshot files are byte-identical copies of the delivered export
        import hashlib

        for rel in ("memo.zh.html", "evidence/index.json", "model/outputs.json", "delivery-manifest.json"):
            self.assertEqual(
                hashlib.sha256((rec_dir / rel).read_bytes()).hexdigest(),
                hashlib.sha256((self.out_dir / rel).read_bytes()).hexdigest(),
                rel,
            )
        idx = recorded_mod.load_recorded_index(self.root)
        self.assertEqual(len(idx), 1)
        self.assertEqual(idx[0]["run_id"], self.rid)
        self.assertEqual(recorded_mod.load_recorded(self.root, self.rid)["mode"], "RECORDED-REFERENCE")
        # re-running is idempotent for the index (no duplicates)
        proc2 = self.run_script("make_recorded.py", "--run-id", self.rid, "--root", str(self.root))
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        self.assertEqual(len(recorded_mod.load_recorded_index(self.root)), 1)

    def test_make_recorded_rejects_non_delivered_or_tampered_run(self):
        ready = self.ctrl.create_run(request_id="not-delivered")["run_id"]
        proc = self.run_script("make_recorded.py", "--run-id", ready, "--root", str(self.root))
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(self.last_json(proc)["ok"])
        self.assertFalse((self.root / "data" / "recorded" / ready).exists())
        # tamper a delivered memo -> G-MAN-01 fails -> no snapshot
        memo = self.out_dir / "memo.zh.html"
        memo.write_text(memo.read_text(encoding="utf-8") + "\n<!-- tampered -->", encoding="utf-8")
        proc2 = self.run_script("make_recorded.py", "--run-id", self.rid, "--root", str(self.root))
        self.assertEqual(proc2.returncode, 1)
        out2 = self.last_json(proc2)
        self.assertFalse(out2["ok"])
        self.assertTrue(any(f.get("code") == "MAN_ARTIFACT_SHA_MISMATCH" for f in out2.get("findings", [])))
        self.assertFalse((self.root / "data" / "recorded" / self.rid).exists())

    def test_recorded_file_helper_blocks_traversal(self):
        proc = self.run_script("make_recorded.py", "--run-id", self.rid, "--root", str(self.root))
        self.assertEqual(proc.returncode, 0)
        self.assertIsNotNone(recorded_mod.recorded_file(self.root, self.rid, "memo.zh.html"))
        for bad in ("../recorded.json", "../../state.json", "/etc/passwd", "memo.zh.html/../../x", "..\\recorded.json"):
            self.assertIsNone(recorded_mod.recorded_file(self.root, self.rid, bad), bad)
        self.assertIsNone(recorded_mod.recorded_file(self.root, "../evil", "recorded.json"))


class TestExportEvidence(ScriptTestBase):
    def test_export_evidence_writes_valid_audit(self):
        audit_path = self.root / "audit" / f"{self.rid}.json"
        proc = self.run_script("export_evidence.py", "--run-id", self.rid, "--root", str(self.root), "--out", str(audit_path))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        summary = self.last_json(proc)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["gate"], "G-MAN-01")
        self.assertEqual(summary["status"], "pass")
        self.assertEqual(summary["findings"], 0)
        self.assertEqual(summary["workflow_outcome"], "DELIVERED")
        self.assertTrue(audit_path.is_file())
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual(audit["kind"], "verification-evidence-record")
        self.assertEqual(audit["run_id"], self.rid)
        self.assertEqual(audit["verification"]["status"], "pass")
        self.assertEqual(audit["verification"]["finding_count"], 0)
        self.assertEqual(audit["workflow_outcome"], "DELIVERED")
        self.assertEqual(audit["request_type"], "initiation")
        self.assertEqual(audit["as_of"], "2026-09-30")
        self.assertEqual(audit["evidence"]["count"], 30)
        self.assertEqual(audit["model"]["rating"], None)
        self.assertEqual(audit["model"]["target_price_rating"], None)
        self.assertTrue(audit["model"]["target_price_is_illustrative"])
        self.assertTrue(audit["model"]["target_price_display"].startswith("¥"))
        self.assertEqual(len(audit["checks"]), 10)
        self.assertTrue(all(c["status"] == "pass" for c in audit["checks"]), audit["checks"])
        self.assertEqual(audit["owner_signoff"]["status"], "approved")
        self.assertEqual(audit["clean_review_streak"], 1)
        # export_evidence must not modify the delivery export
        import hashlib

        self.assertEqual(
            hashlib.sha256((self.out_dir / "delivery-manifest.json").read_bytes()).hexdigest(),
            audit["manifest_sha256"],
        )

    def test_export_evidence_fails_on_tampered_export(self):
        ev = self.out_dir / "evidence" / "index.json"
        ev.write_text(ev.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        audit_path = self.root / "audit-tampered.json"
        proc = self.run_script("export_evidence.py", "--run-id", self.rid, "--root", str(self.root), "--out", str(audit_path))
        self.assertEqual(proc.returncode, 1)
        summary = self.last_json(proc)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["status"], "fail")
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual(audit["verification"]["status"], "fail")
        codes = [f["code"] for f in audit["verification"]["findings"]]
        self.assertIn("MAN_ARTIFACT_SHA_MISMATCH", codes)
        self.assertNotIn("owner_signoff", audit)

    def test_export_evidence_missing_output_fails(self):
        proc = self.run_script("export_evidence.py", "--run-id", "run-20261220-000000-ffffff", "--root", str(self.root), "--out", str(self.root / "x.json"))
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(self.last_json(proc)["ok"])


if __name__ == "__main__":
    unittest.main()
