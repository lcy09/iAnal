"""P2 G-MAN-01 manifest binding tests (valid export + tamper detection)."""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.core import manifest as manifest_mod
from app.core.controller import Controller
from app.core.inputs import load_subject_inputs
from tests.p2_fixtures import FakeClock, copy_frozen_data, drive_to_delivered


def codes(findings):
    return {f.get("code") for f in findings}


class TestManifestGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory(prefix="ianal-man-")
        cls.root = copy_frozen_data(cls._td.name)
        cls.clock = FakeClock()
        cls.ctrl = Controller(cls.root, clock=cls.clock)
        cls.rid = cls.ctrl.create_run()["run_id"]
        drive_to_delivered(cls.ctrl, cls.rid)
        cls.out_dir = cls.root / "output" / cls.rid
        cls.config = load_subject_inputs(cls.root).config
        cls.manifest = json.loads((cls.out_dir / "delivery-manifest.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def mutate(self, **updates):
        m = copy.deepcopy(self.manifest)
        for path, value in updates.items():
            parts = path.split(".")
            cur = m
            for p in parts[:-1]:
                cur = cur[p]
            cur[parts[-1]] = value
        return m

    def test_valid_manifest_passes_all_checks(self):
        res = manifest_mod.check_manifest(
            self.manifest, self.out_dir, self.config,
            manifest_file=self.out_dir / "delivery-manifest.json",
            manifest_sha_file=self.out_dir / "delivery-manifest.sha256",
        )
        self.assertEqual(res, [])
        self.assertEqual(manifest_mod.verify_manifest_sha_file(self.out_dir / "delivery-manifest.json", self.out_dir / "delivery-manifest.sha256"), [])
        self.assertEqual(set(self.manifest["inputs"]), {"data_manifest_hash", "brief_hash"})
        self.assertEqual(self.manifest["run"]["request_type"], "initiation")
        self.assertIsNone(self.manifest["model"]["rating"])
        self.assertEqual(self.manifest["evidence"]["count"], 3)

    def test_artifact_tamper_or_deletion_detected(self):
        tampered = Path(tempfile.mkdtemp(prefix="ianal-man-art-", dir=self._td.name))
        shutil.copytree(self.out_dir, tampered / "out")
        d = tampered / "out"
        p = d / "memo.zh.html"
        p.write_text(p.read_text(encoding="utf-8") + "\n<!-- tampered -->", encoding="utf-8")
        res = manifest_mod.check_manifest(self.manifest, d, self.config)
        self.assertIn("MAN_ARTIFACT_SHA_MISMATCH", codes(res))
        (d / "model" / "outputs.json").unlink()
        res2 = manifest_mod.check_manifest(self.manifest, d, self.config)
        self.assertIn("MAN_ARTIFACT_FILE_MISSING", codes(res2))
        self.assertIn("MAN_REQUIRED_ARTIFACT", codes(res2))

    def test_unsafe_artifact_path_rejected(self):
        for bad in ("../state.json", "/etc/passwd", "a/../../b", "a\\b"):
            m = copy.deepcopy(self.manifest)
            m["artifacts"].append({"path": bad, "role": "x", "sha256": "0" * 64, "bytes": 1})
            res = manifest_mod.check_manifest(m, self.out_dir, self.config)
            self.assertIn("MAN_ARTIFACT_PATH", codes(res), bad)
            self.assertIn("MAN_ARTIFACT_PATH", codes(res))

    def test_outcome_company_project_language_gates(self):
        self.assertIn("MAN_RUN_OUTCOME", codes(manifest_mod.check_manifest(self.mutate(**{"run.outcome": "EXHAUSTED"}), self.out_dir, self.config)))
        self.assertIn("MAN_WORKFLOW_OUTCOME", codes(manifest_mod.check_manifest(self.mutate(workflow_outcome="CANCELLED"), self.out_dir, self.config)))
        self.assertIn("MAN_COMPANY_ID", codes(manifest_mod.check_manifest(self.mutate(**{"company.id": "other"}), self.out_dir, self.config)))
        self.assertIn("MAN_PROJECT", codes(manifest_mod.check_manifest(self.mutate(project="other"), self.out_dir, self.config)))
        self.assertIn("MAN_LANGUAGES", codes(manifest_mod.check_manifest(self.mutate(**{"versions.report_languages": ["zh-CN"]}), self.out_dir, self.config)))
        self.assertIn("MAN_RUN_REQUEST_TYPE", codes(manifest_mod.check_manifest(self.mutate(**{"run.request_type": "bogus"}), self.out_dir, self.config)))

    def test_signoff_and_blocking_open_findings_gates(self):
        m = copy.deepcopy(self.manifest)
        m["owner_signoff"] = {"required": True, "status": "pending", "signed_by": "", "signed_at": "", "decision_ref": ""}
        c = codes(manifest_mod.check_manifest(m, self.out_dir, self.config))
        for code in ("MAN_SIGNOFF_STATUS", "MAN_SIGNOFF_BY", "MAN_SIGNOFF_AT", "MAN_SIGNOFF_REF"):
            self.assertIn(code, c)
        m2 = copy.deepcopy(self.manifest)
        m2["open_findings"] = [{"finding_id": "F-R2-001", "severity": "MAJOR", "observation": "unresolved"}]
        res = manifest_mod.check_manifest(m2, self.out_dir, self.config)
        self.assertIn("MAN_BLOCKING_OPEN", codes(res))
        # non-blocking MINOR is allowed
        m3 = copy.deepcopy(self.manifest)
        m3["open_findings"] = [{"finding_id": "F-R2-002", "severity": "MINOR", "observation": "small"}]
        self.assertNotIn("MAN_BLOCKING_OPEN", codes(manifest_mod.check_manifest(m3, self.out_dir, self.config)))

    def test_model_rating_and_target_binding_gates(self):
        self.assertIn("MAN_MODEL_RATING", codes(manifest_mod.check_manifest(self.mutate(**{"model.rating": "Buy"}), self.out_dir, self.config)))
        self.assertIn("MAN_MODEL_TARGET_FIGURE", codes(manifest_mod.check_manifest(self.mutate(**{"model.target_price_figure": "FIG-X"}), self.out_dir, self.config)))
        # tamper the exported target price rating in a copied output dir
        d = Path(tempfile.mkdtemp(prefix="ianal-man-tp-", dir=self._td.name)) / "out"
        shutil.copytree(self.out_dir, d)
        op = d / "model" / "outputs.json"
        outputs = json.loads(op.read_text(encoding="utf-8"))
        outputs["target_price"]["rating"] = "Overweight"
        for f in outputs["figures"]:
            if f["figure_id"] == "FIG-TARGET-PRICE":
                f["rating"] = "Overweight"
        op.write_text(json.dumps(outputs, ensure_ascii=False), encoding="utf-8")
        res = manifest_mod.check_manifest(self.manifest, d, self.config)
        self.assertIn("MAN_TARGET_PRICE_RATING", codes(res))
        self.assertIn("MAN_MODEL_OUTPUTS_HASH", codes(res))

    def test_clean_review_streak_checks_and_checks_list(self):
        self.assertIn("MAN_CLEAN_STREAK", codes(manifest_mod.check_manifest(self.mutate(clean_review_streak=0), self.out_dir, self.config)))
        m2 = self.mutate(reviews=[])
        c2 = codes(manifest_mod.check_manifest(m2, self.out_dir, self.config))
        self.assertIn("MAN_NO_REVIEWS", c2)
        m3 = copy.deepcopy(self.manifest)
        m3["checks"] = [c for c in m3["checks"] if c["gate_id"] != "G-RPT-01"]
        self.assertIn("MAN_GATE_NOT_PASS", codes(manifest_mod.check_manifest(m3, self.out_dir, self.config)))
        m4 = copy.deepcopy(self.manifest)
        for c in m4["checks"]:
            if c["gate_id"] == "G-EVD-01":
                c["status"] = "fail"
        c4 = codes(manifest_mod.check_manifest(m4, self.out_dir, self.config))
        self.assertIn("MAN_GATE_FAILED", c4)
        self.assertIn("MAN_GATE_NOT_PASS", c4)

    def test_candidate_binding_and_research_refs(self):
        m = copy.deepcopy(self.manifest)
        m["candidate"] = {"candidate_id": "cand-00000000", "candidate_hash": "sha256:" + "0" * 64}
        c = codes(manifest_mod.check_manifest(m, self.out_dir, self.config))
        self.assertIn("MAN_CANDIDATE_MISMATCH", c)
        # candidate.json hash does not recompute from its own file list
        d = Path(tempfile.mkdtemp(prefix="ianal-man-cand-", dir=self._td.name)) / "out"
        shutil.copytree(self.out_dir, d)
        cp = d / "candidate.json"
        cm = json.loads(cp.read_text(encoding="utf-8"))
        cm["files"][0]["sha256"] = "f" * 64
        cp.write_text(json.dumps(cm, ensure_ascii=False), encoding="utf-8")
        self.assertIn("MAN_CANDIDATE_HASH", codes(manifest_mod.check_manifest(self.manifest, d, self.config)))
        self.assertIn("MAN_VIEW_REF", codes(manifest_mod.check_manifest(self.mutate(research_view_ref=["memo.zh.html#summary"]), self.out_dir, self.config)))

    def test_manifest_sha_file_tamper(self):
        d = Path(tempfile.mkdtemp(prefix="ianal-man-sha-", dir=self._td.name)) / "out"
        shutil.copytree(self.out_dir, d)
        (d / "delivery-manifest.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
        res = manifest_mod.check_manifest(
            self.manifest, d, self.config,
            manifest_file=d / "delivery-manifest.json", manifest_sha_file=d / "delivery-manifest.sha256",
        )
        self.assertIn("MAN_SHA_FILE", codes(res))

    def test_tampered_review_artifact_fails(self):
        m = copy.deepcopy(self.manifest)
        m["reviews"][0]["verdict"] = "findings"
        res = manifest_mod.check_manifest(m, self.out_dir, self.config)
        self.assertIn("MAN_REVIEW_NOT_CLEAN", codes(res))
        # tamper exported review.json to contain a blocking finding
        d = Path(tempfile.mkdtemp(prefix="ianal-man-rev-", dir=self._td.name)) / "out"
        shutil.copytree(self.out_dir, d)
        rp = d / "reviews" / "round-01" / "review.json"
        review = json.loads(rp.read_text(encoding="utf-8"))
        review["verdict"] = "findings"
        review["findings"] = [{"finding_id": "F-X-001", "severity": "MAJOR", "language": "both", "category": "numeric", "location": "x", "observation": "bad", "required_fix": "fix", "acceptance_check": "ok"}]
        rp.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        res2 = manifest_mod.check_manifest(self.manifest, d, self.config)
        self.assertIn("MAN_REVIEW_NOT_CLEAN", codes(res2))


if __name__ == "__main__":
    unittest.main()
