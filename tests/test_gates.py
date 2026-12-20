"""P2 deterministic gate tests (G-IN/EVD/PIT/CIT/NUM/CMP/RPT/UPD) on synthetic candidates over copied frozen inputs."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.core import gates
from app.core import inputs as inputs_mod
from app.core import updates
from tests.p2_fixtures import (
    copy_frozen_data,
    make_candidate,
    make_evidence_doc,
    make_finding,
    make_review,
)


class GateTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-gates-")
        self.root = copy_frozen_data(self._td.name)
        self.inputs = inputs_mod.load_subject_inputs(self.root)

    def tearDown(self):
        self._td.cleanup()

    def codes(self, result):
        return [f.get("code") for f in result["findings"]]

    def assert_gate_fail(self, result, code_fragment=None):
        self.assertEqual(result["status"], "fail", result)
        self.assertTrue(result["findings"])
        if code_fragment:
            joined = " ".join(self.codes(result)) + " " + " ".join(f.get("observation", "") for f in result["findings"])
            self.assertIn(code_fragment, joined)


class TestInputGate(GateTestBase):
    def test_valid_initial_and_update_inputs_pass(self):
        res, inp = gates.validate_inputs(self.root, for_update=False)
        self.assertEqual(res["status"], "pass", res["findings"][:3])
        self.assertIsNotNone(inp)
        self.assertEqual(inp.as_of, "2026-09-30")
        res_u, inp_u = gates.validate_inputs(self.root, for_update=True)
        self.assertEqual(res_u["status"], "pass", res_u["findings"][:3])
        self.assertEqual(inp_u.as_of, "2026-10-29")
        self.assertEqual(inp_u.update_manifest_hash, updates_event_hash(self.root))

    def test_config_missing_valuation_or_catalysts_rule_fails(self):
        cfg_path = self.root / "data/companies/moore_threads/config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["sections"]["required"] = [s for s in cfg["sections"]["required"] if s != "valuation"]
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        res, inp = gates.validate_inputs(self.root)
        self.assertEqual(res["status"], "fail")
        self.assertIsNone(inp)
        self.assert_gate_fail(res, "valuation")

    def test_tampered_excerpt_fails_manifest_hash(self):
        p = self.root / "data/companies/moore_threads/sources/SRC-AR2025-01.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n> 被篡改的摘录\n", encoding="utf-8")
        res, _ = gates.validate_inputs(self.root)
        self.assertEqual(res["status"], "fail")
        self.assertTrue(any(c in {"IN_SOURCE_SHA_MISMATCH", "IN_SOURCE_SIZE_MISMATCH"} for c in self.codes(res)))

    def test_missing_brief_as_of_fails(self):
        b = self.root / "data/companies/moore_threads/brief.md"
        lines = b.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if line.strip().startswith("| `as_of` |"):
                lines[i] = "| `as_of` | （未填） |"
        b.write_text("\n".join(lines) + "\n", encoding="utf-8")
        res, _ = gates.validate_inputs(self.root)
        self.assertEqual(res["status"], "fail")
        self.assertIn("IN_BRIEF_ASOF", self.codes(res))

    def test_update_manifest_tamper_fails_input_gate(self):
        up = self.root / "data/updates/moore_2026q3/manifest.json"
        um = json.loads(up.read_text(encoding="utf-8"))
        um["event"]["available_at"] = "2026-09-01"
        up.write_text(json.dumps(um, ensure_ascii=False), encoding="utf-8")
        res, _ = gates.validate_inputs(self.root, for_update=True)
        self.assertEqual(res["status"], "fail")
        self.assertTrue(any("UPD_" in c for c in self.codes(res)), self.codes(res))

    def test_as_of_after_manifest_date_fails(self):
        mp = self.root / "data/companies/moore_threads/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["sources"][0]["available_at"] = "2026-10-01"
        mp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        res, _ = gates.validate_inputs(self.root)
        self.assertEqual(res["status"], "fail")
        self.assertIn("IN_SOURCE_AFTER_ASOF", self.codes(res))


class TestCandidateGates(GateTestBase):
    def setUp(self):
        super().setUp()
        self.cand = make_candidate(self.inputs)

    def run_gate(self, gate_id, *, cand=None, inputs=None):
        inp = inputs or self.inputs
        c = cand or self.cand
        gates_map = {
            "G-EVD-01": lambda: gates.gate_evidence(inp, c["evidence"]),
            "G-PIT-01": lambda: gates.gate_pit(inp, c["evidence"], c["assumptions"]),
            "G-CIT-01": lambda: gates.gate_citations(inp, c["evidence"], c["outputs"], c["drafts"]),
            "G-NUM-01": lambda: gates.gate_numeric(inp, c["drafts"], c["outputs"]),
            "G-NUM-02": lambda: gates.gate_model(inp, c["outputs"], c["assumptions"]),
            "G-CMP-01": lambda: gates.gate_compliance(inp, c["drafts"]),
        }
        return gates_map[gate_id]()

    def test_all_six_candidate_gates_pass_on_valid_fixture(self):
        results = gates.run_candidate_gates(
            self.inputs, self.cand["evidence"], self.cand["assumptions"], self.cand["outputs"], self.cand["drafts"]
        )
        for gid, res in results.items():
            self.assertEqual(res["gate_id"], gid)
            self.assertEqual(res["status"], "pass", (gid, [f.get("observation") for f in res["findings"][:3]]))

    # ------------------------------------------------------------- G-EVD-01
    def test_evidence_gate_catches_bad_quote_locator_source(self):
        bad = copy.deepcopy(self.cand)
        bad["evidence"]["evidence_items"][0]["quote"] = "这句话并不存在于任何冻结摘录之中。"
        res = self.run_gate("G-EVD-01", cand=bad)
        self.assert_gate_fail(res, "quote")
        self.assertEqual(res["findings"][0]["gate"], "G-EVD-01")
        self.assertEqual(res["findings"][0]["severity"], "BLOCKER")

        bad2 = copy.deepcopy(self.cand)
        bad2["evidence"]["evidence_items"][0]["locator"] = ""
        res2 = self.run_gate("G-EVD-01", cand=bad2)
        self.assert_gate_fail(res2, "locator")

        bad3 = copy.deepcopy(self.cand)
        bad3["evidence"]["evidence_items"][0]["source_sha256"] = "0" * 64
        res3 = self.run_gate("G-EVD-01", cand=bad3)
        self.assert_gate_fail(res3, "sha256")

        bad4 = copy.deepcopy(self.cand)
        bad4["evidence"]["evidence_items"][0]["source_id"] = "SRC-NOPE"
        res4 = self.run_gate("G-EVD-01", cand=bad4)
        self.assert_gate_fail(res4)

    def test_evidence_gate_catches_duplicates(self):
        bad = copy.deepcopy(self.cand)
        dup = copy.deepcopy(bad["evidence"]["evidence_items"][0])
        dup["evidence_id"] = "EV-000099"
        bad["evidence"]["evidence_items"].append(dup)
        res = self.run_gate("G-EVD-01", cand=bad)
        self.assert_gate_fail(res)
        bad2 = copy.deepcopy(self.cand)
        dup2 = copy.deepcopy(bad2["evidence"]["evidence_items"][0])
        bad2["evidence"]["evidence_items"].append(dup2)  # duplicate id + quote
        res2 = self.run_gate("G-EVD-01", cand=bad2)
        self.assert_gate_fail(res2)

    # ------------------------------------------------------------- G-PIT-01
    def test_pit_gate_blocks_post_cutoff_update_source_in_initial_run(self):
        up_inputs = inputs_mod.load_subject_inputs(self.root, for_update=True)
        bad = copy.deepcopy(self.cand)
        # take the Q3 evidence item from an update-run evidence doc and inject in initial run
        q3_ev = make_evidence_doc(up_inputs, include_update=True)
        bad["evidence"]["evidence_items"].append(q3_ev["evidence_items"][-1])
        res = self.run_gate("G-PIT-01", cand=bad)
        self.assert_gate_fail(res, "post")
        self.assertEqual(res["findings"][0]["category"], "pit")
        # and the update run accepts the Q3 evidence
        up_cand = make_candidate(up_inputs)
        self.assertEqual(gates.gate_pit(up_inputs, up_cand["evidence"], up_cand["assumptions"])["status"], "pass")
        self.assertEqual(gates.gate_evidence(up_inputs, up_cand["evidence"])["status"], "pass")
        # update drafts (as_of=2026-10-29) pass all six gates too
        results = gates.run_candidate_gates(up_inputs, up_cand["evidence"], up_cand["assumptions"], up_cand["outputs"], up_cand["drafts"])
        for gid, r in results.items():
            self.assertEqual(r["status"], "pass", (gid, [f.get("observation") for f in r["findings"][:3]]))

    def test_pit_gate_requires_estimates_marked(self):
        bad = copy.deepcopy(self.cand)
        bad["assumptions"]["assumptions"][0]["is_estimate"] = False
        res = self.run_gate("G-PIT-01", cand=bad)
        self.assert_gate_fail(res, "estimate")
        bad2 = copy.deepcopy(self.cand)
        bad2["assumptions"]["assumptions"] = []
        self.assert_gate_fail(self.run_gate("G-PIT-01", cand=bad2))

    # ------------------------------------------------------------- G-CIT-01
    def test_citation_gate_detects_uncovered_sentence_and_unknown_ids(self):
        bad = copy.deepcopy(self.cand)
        bad["drafts"]["zh"] = bad["drafts"]["zh"].replace("公司业务与产品表述均来自已登记公开来源 [EV-000001]。", "公司业务与产品表述均来自已登记公开来源。")
        res = self.run_gate("G-CIT-01", cand=bad)
        self.assert_gate_fail(res)
        f = res["findings"][0]
        self.assertEqual(f["language"], "zh")
        self.assertIn("business", str(f["location"].get("anchor", "")) + f["observation"] + f.get("code", ""))

        bad2 = copy.deepcopy(self.cand)
        bad2["drafts"]["en"] = bad2["drafts"]["en"].replace("[EV-000002]", "[EV-999999]", 1)
        res2 = self.run_gate("G-CIT-01", cand=bad2)
        self.assert_gate_fail(res2)
        self.assertTrue(any("EV-999999" in (f.get("observation", "") + str(f.get("location"))) for f in res2["findings"]))
        self.assertEqual(res2["findings"][0]["language"], "en")

    def test_citation_gate_detects_unknown_figure_and_missing_target_placeholder(self):
        bad = copy.deepcopy(self.cand)
        bad["drafts"]["zh"] = bad["drafts"]["zh"].replace("{{FIG:FIG-GM}}", "{{FIG:FIG-NOPE}}")
        res = self.run_gate("G-CIT-01", cand=bad)
        self.assert_gate_fail(res)
        self.assertTrue(any("FIG-NOPE" in f.get("observation", "") for f in res["findings"]))

        bad2 = copy.deepcopy(self.cand)
        bad2["drafts"]["zh"] = bad2["drafts"]["zh"].replace("{{FIG:FIG-TARGET-PRICE}}", "演示性目标价")
        res2 = self.run_gate("G-CIT-01", cand=bad2)
        self.assert_gate_fail(res2)
        self.assertTrue(any(f["category"] == "target_price" or "TARGET" in f.get("code", "") for f in res2["findings"]))

    # ------------------------------------------------------------- G-NUM-01
    def test_numeric_gate_flags_raw_numbers_and_unknown_figures(self):
        bad = copy.deepcopy(self.cand)
        bad["drafts"]["zh"] = bad["drafts"]["zh"].replace("{{FIG:FIG-REV}}", "15,055.25 百万元")
        res = self.run_gate("G-NUM-01", cand=bad)
        self.assert_gate_fail(res, "raw number")
        self.assertEqual(res["findings"][0]["language"], "zh")
        self.assertEqual(res["findings"][0]["category"], "numeric")

        bad2 = copy.deepcopy(self.cand)
        bad2["drafts"]["en"] = bad2["drafts"]["en"].replace("{{FIG:FIG-GM}}", "{{FIG:FIG-MISSING}}")
        res2 = self.run_gate("G-NUM-01", cand=bad2)
        self.assert_gate_fail(res2, "FIG-MISSING")

    def test_numeric_gate_allows_years_dates_tickers_and_product_codes(self):
        cand = copy.deepcopy(self.cand)
        # calendar-year / ISO-date / product-code mentions are not unregistered figures
        cand["drafts"]["zh"] = cand["drafts"]["zh"].replace(
            "公司业务与产品表述均来自已登记公开来源 [EV-000001]。",
            "公司业务与产品表述（如 2025年、2025-12-05、MTT S5000）均来自已登记公开来源 [EV-000001]。",
        )
        res = self.run_gate("G-NUM-01", cand=cand)
        self.assertEqual(res["status"], "pass", [f.get("observation") for f in res["findings"]])

    # ------------------------------------------------------------- G-NUM-02
    def test_model_gate_catches_tampering_and_bad_target_price(self):
        bad = copy.deepcopy(self.cand)
        bad["outputs"]["figures"][0]["value"] = float(bad["outputs"]["figures"][0]["value"]) + 1.0
        res = self.run_gate("G-NUM-02", cand=bad)
        self.assert_gate_fail(res)
        self.assertEqual(res["findings"][0]["category"] in {"numeric", "valuation"}, True)

        bad2 = copy.deepcopy(self.cand)
        bad2["outputs"]["target_price"]["rating"] = "Buy"
        for f in bad2["outputs"]["figures"]:
            if f["figure_id"] == "FIG-TARGET-PRICE":
                f["rating"] = "Buy"
        res2 = self.run_gate("G-NUM-02", cand=bad2)
        self.assert_gate_fail(res2)
        self.assertTrue(any("RATING" in f.get("code", "") or "rating" in f.get("observation", "").lower() for f in res2["findings"]))

        bad3 = copy.deepcopy(self.cand)
        bad3["outputs"]["target_price"]["is_illustrative"] = False
        for f in bad3["outputs"]["figures"]:
            if f["figure_id"] == "FIG-TARGET-PRICE":
                f["is_illustrative"] = False
        self.assert_gate_fail(self.run_gate("G-NUM-02", cand=bad3))

        bad4 = copy.deepcopy(self.cand)
        bad4["outputs"]["figures"] = [f for f in bad4["outputs"]["figures"] if f["figure_id"] != "FIG-TARGET-PRICE"]
        bad4["outputs"]["target_price"] = {}
        self.assert_gate_fail(self.run_gate("G-NUM-02", cand=bad4))

    # ------------------------------------------------------------- G-CMP-01
    def test_compliance_gate_flags_missing_disclaimer_section_rating_and_catalysts(self):
        zh = self.cand["drafts"]["zh"]
        dis_zh = self.inputs.config["disclaimers"]["zh"]
        bad = copy.deepcopy(self.cand)
        bad["drafts"]["zh"] = zh.replace(dis_zh, "")
        res = self.run_gate("G-CMP-01", cand=bad)
        self.assert_gate_fail(res, "disclaimer")
        self.assertEqual(res["findings"][0]["language"], "zh")

        bad2 = copy.deepcopy(self.cand)
        bad2["drafts"]["zh"] = zh.replace("公司业务与产品表述均来自已登记公开来源 [EV-000001]。", "建议买入，公司业务与产品表述来自已登记公开来源 [EV-000001]。")
        res2 = self.run_gate("G-CMP-01", cand=bad2)
        self.assert_gate_fail(res2)
        self.assertTrue(any(f["category"] == "wording" and f["severity"] == "BLOCKER" for f in res2["findings"]))

        bad3 = copy.deepcopy(self.cand)
        bad3["drafts"]["en"] = bad3["drafts"]["en"].replace("## risks Risks & Counterarguments", "## catalysts Catalysts\nNear-term events are listed here [EV-000001].\n\n## risks Risks & Counterarguments")
        res3 = self.run_gate("G-CMP-01", cand=bad3)
        self.assert_gate_fail(res3)
        self.assertTrue(any("FORBIDDEN" in f.get("code", "") or "CATALYST" in f.get("code", "") for f in res3["findings"]))

        bad4 = copy.deepcopy(self.cand)
        bad4["drafts"]["en"] = bad4["drafts"]["en"].replace("Known limitations:", "Notes:")
        self.assert_gate_fail(self.run_gate("G-CMP-01", cand=bad4), "limitation")

    def test_compliance_gate_target_price_label_and_negated_rating_ok(self):
        zh = self.cand["drafts"]["zh"]
        label_zh = self.inputs.config["sections"]["valuation"]["target_price"]["label_zh"]
        bad = copy.deepcopy(self.cand)
        bad["drafts"]["zh"] = zh.replace(label_zh, "（说明略）")
        res = self.run_gate("G-CMP-01", cand=bad)
        self.assert_gate_fail(res)
        self.assertTrue(any(f["category"] == "target_price" for f in res["findings"]))
        # negated rating phrase is whitelisted and should not fail
        ok = copy.deepcopy(self.cand)
        ok["drafts"]["zh"] = zh.replace("来源：公开披露资料均已在证据索引登记 [EV-000001]。", "来源：公开披露资料均已在证据索引登记，且不提供买入评级 [EV-000001]。")
        res_ok = self.run_gate("G-CMP-01", cand=ok)
        self.assertEqual(res_ok["status"], "pass", [f.get("observation") for f in res_ok["findings"]])


class TestReviewGate(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-rpt-")
        self.root = copy_frozen_data(self._td.name)
        self.inputs = inputs_mod.load_subject_inputs(self.root)
        self.state = {
            "run_id": "run-20261220-000000-abc123",
            "round": 2,
            "candidate": {
                "candidate_id": "cand-01234567",
                "candidate_hash": "sha256:" + "a" * 64,
                "evidence_set_hash": "sha256:" + "b" * 64,
            },
            "data_manifest_hash": "dm",
            "config_hash": "ch",
            "brief_hash": "bh",
        }

    def tearDown(self):
        self._td.cleanup()

    def test_valid_clean_and_findings_reports(self):
        review = make_review(self.state)
        res = gates.gate_review(review, self.inputs, self.state)
        self.assertEqual(res["status"], "pass", res["findings"][:2])
        rev_f = make_review(self.state, verdict="findings", findings=[make_finding("F-R2-001", "MAJOR")])
        self.assertEqual(gates.gate_review(rev_f, self.inputs, self.state)["status"], "pass")

    def test_missing_and_mismatched_reports_fail(self):
        res = gates.gate_review(None, self.inputs, self.state)
        self.assertEqual(res["status"], "fail")
        self.assertIn("RPT_MISSING", [f["code"] for f in res["findings"]])
        for key, val in (("run_id", "other"), ("round", 1), ("candidate_hash", "sha256:" + "c" * 64), ("candidate_id", "cand-deadbeef"), ("evidence_set_hash", "sha256:" + "d" * 64)):
            rev = make_review(self.state)
            rev[key] = val
            r = gates.gate_review(rev, self.inputs, self.state)
            self.assertEqual(r["status"], "fail", key)
        bad_iv = make_review(self.state)
        bad_iv["input_version"]["brief_hash"] = "changed"
        self.assertEqual(gates.gate_review(bad_iv, self.inputs, self.state)["status"], "fail")

    def test_schema_and_clean_contradiction(self):
        rev = make_review(self.state)
        rev["checked_scope"] = ["citation"]
        self.assertEqual(gates.gate_review(rev, self.inputs, self.state)["status"], "fail")
        rev2 = make_review(self.state, findings=[make_finding("F-R2-001", "MAJOR")])  # verdict still clean
        res = gates.gate_review(rev2, self.inputs, self.state)
        self.assertEqual(res["status"], "fail")
        self.assertIn("RPT_CLEAN_CONTRADICTION", [f["code"] for f in res["findings"]])
        rev3 = make_review(self.state, verdict="findings", findings=[])
        self.assertEqual(gates.gate_review(rev3, self.inputs, self.state)["status"], "fail")
        bad_lang = make_review(self.state, verdict="findings", findings=[make_finding("F-R2-001", "MAJOR", language="fr")])
        self.assertEqual(gates.gate_review(bad_lang, self.inputs, self.state)["status"], "fail")
        dup = make_review(self.state, verdict="findings", findings=[make_finding("F-R2-001", "MAJOR"), make_finding("F-R2-001", "MINOR")])
        self.assertEqual(gates.gate_review(dup, self.inputs, self.state)["status"], "fail")


class TestUpdateGate(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-updgate-")
        self.root = copy_frozen_data(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_valid_update_manifest_passes_and_tamper_fails(self):
        um = updates.load_update_manifest(self.root)
        self.assertEqual(gates.gate_update(um, self.root)["status"], "pass")
        bad = copy.deepcopy(um)
        bad["event"]["trigger_key"] = "0" * 64
        res = gates.gate_update(bad, self.root)
        self.assertEqual(res["status"], "fail")
        self.assertIn("UPD_TRIGGER_KEY", [f["code"] for f in res["findings"]])
        bad2 = copy.deepcopy(um)
        bad2["sources"][0]["sha256"] = "f" * 64
        res2 = gates.gate_update(bad2, self.root)
        self.assertEqual(res2["status"], "fail")
        codes = [f["code"] for f in res2["findings"]]
        self.assertIn("UPD_EXCERPT_SHA", codes)
        self.assertIn("UPD_PAYLOAD_SHA", codes)


def updates_event_hash(root: Path) -> str:
    from app.core.artifacts import sha256_file

    return sha256_file(root / "data/updates/moore_2026q3/manifest.json")


if __name__ == "__main__":
    unittest.main()
