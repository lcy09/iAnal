"""P2/P3 bridge: finance model-spec builder + CLI (python -m app.tools.finance)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.tools import finance

ROOT = Path(__file__).resolve().parents[1]


def sample_doc():
    return {
        "substep": "model",
        "assumptions": [
            {"assumption_id": "ASM-01", "text": "synthetic reported figure assumption", "basis": "EV-000001", "is_estimate": True},
            {"assumption_id": "ASM-02", "text": "synthetic DCF assumption", "basis": "EV-000001", "is_estimate": True},
        ],
        "model_spec": {
            "as_of": "2026-09-30",
            "currency": "CNY",
            "units": "CNY_m",
            "reported_figures": [
                {"figure_id": "FIG-REV", "metric": "revenue", "raw_value": 100.0, "unit": "CNY_m", "period": "FY2025", "assumption_ids": ["ASM-01"]}
            ],
            "scenarios": {
                "bear": {"fcf_forecast": [50, 55, 60], "wacc": 0.12, "terminal_growth": 0.02, "net_cash": 10, "shares": 5, "assumption_ids": ["ASM-02"]},
                "base": {"fcf_forecast": [60, 70, 80], "wacc": 0.10, "terminal_growth": 0.025, "net_cash": 10, "shares": 5, "assumption_ids": ["ASM-02"]},
                "bull": {"fcf_forecast": [70, 85, 100], "wacc": 0.09, "terminal_growth": 0.03, "net_cash": 10, "shares": 5, "assumption_ids": ["ASM-02"]},
            },
            "target_price": {"weights": {"bear": 0.25, "base": 0.5, "bull": 0.25}, "method": "Weighted scenario DCF (illustrative)", "assumption_ids": ["ASM-02"]},
            "tables": [
                {"table_id": "scenarios", "title": "Scenarios", "columns": ["Case", "Per share"], "rows": [["Bear", "FIG-DCF-BEAR"], ["Base", "FIG-DCF-BASE"], ["Bull", "FIG-DCF-BULL"], ["Target", "FIG-TARGET-PRICE"]]}
            ],
        },
    }


class TestFinanceBuilderCli(unittest.TestCase):
    def test_build_registry_from_spec_is_verified(self):
        doc = sample_doc()
        reg = finance.build_registry_from_spec(doc)
        self.assertEqual(reg["as_of"], "2026-09-30")
        self.assertEqual(reg["currency"], "CNY")
        self.assertEqual(reg["target_price"]["figure_id"], "FIG-TARGET-PRICE")
        self.assertTrue(reg["target_price"]["is_illustrative"])
        self.assertIsNone(reg["target_price"]["rating"])
        self.assertEqual(reg["target_price"]["method"], "Weighted scenario DCF (illustrative)")
        self.assertEqual(finance.verify_registry(reg, policy={"allow_rating": False, "allow_target_price": True, "numeric_tolerance_abs": 0.0}, assumptions=doc["assumptions"]), [])
        fids = [f["figure_id"] for f in reg["figures"]]
        self.assertIn("FIG-DCF-BEAR", fids)
        self.assertIn("FIG-TARGET-PRICE", fids)

    def test_builder_rejects_missing_target_weights(self):
        doc = sample_doc()
        del doc["model_spec"]["target_price"]["weights"]
        with self.assertRaises(ValueError):
            finance.build_registry_from_spec(doc)

    def test_cli_success_and_verify_failure_exit_codes(self):
        with tempfile.TemporaryDirectory(prefix="ianal-fincli-") as td:
            td = Path(td)
            inp = td / "assumptions.json"
            out = td / "outputs.json"
            inp.write_text(json.dumps(sample_doc(), ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "app.tools.finance", "--input", str(inp), "--out", str(out)],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            summary = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertTrue(summary["ok"])
            self.assertGreaterEqual(summary["figures"], 5)
            reg = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(finance.verify_registry(reg, assumptions=sample_doc()["assumptions"]), [])

            # registry failing verification still writes output but exits 2
            bad = sample_doc()
            bad["model_spec"]["target_price"]["assumption_ids"] = []  # target price must cite assumptions
            inp2 = td / "bad.json"
            out2 = td / "bad_out.json"
            inp2.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            proc2 = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "app.tools.finance", "--input", str(inp2), "--out", str(out2)],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc2.returncode, 2, proc2.stdout + proc2.stderr)
            self.assertTrue(out2.is_file())
            # invalid spec -> exit 1, no crash traceback
            inp3 = td / "invalid.json"
            inp3.write_text("{not-json", encoding="utf-8")
            proc3 = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "app.tools.finance", "--input", str(inp3), "--out", str(td / "x.json")],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc3.returncode, 1)


if __name__ == "__main__":
    unittest.main()
