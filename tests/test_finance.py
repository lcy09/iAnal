"""Deterministic unit tests for ``app.tools.finance`` (standard library only).

Run from the project root::

    python -X utf8 -m unittest tests.test_finance -v

Every number in this file is a synthetic test fixture, not company data.
"""

from __future__ import annotations

import copy
import json
import math
import unittest

from app.tools.finance import (
    ALLOWED_UNITS,
    COMPUTED_BY,
    FORMULA_IDS,
    comps_stats,
    dcf_value,
    evaluate_formula,
    format_display,
    make_figure,
    round_half_up,
    sensitivity_grid,
    verify_registry,
)

DCF_IDS = (
    "dcf_pv_fcf",
    "dcf_pv_terminal",
    "dcf_enterprise_value",
    "dcf_equity_value",
    "dcf_per_share",
    "sensitivity_per_share",
)


def _dcf_inputs():
    return {
        "fcf_forecast": [100.0, 110.0, 121.0],
        "wacc": 0.10,
        "terminal_growth": 0.02,
        "net_cash": 50.0,
        "shares": 10.0,
    }


def _target_inputs():
    # (80 * 0.25) + (95 * 0.5) + (120 * 0.25) = 20 + 47.5 + 30 = 97.5
    return {
        "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
        "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
    }


def _assumptions():
    return [
        {
            "assumption_id": "ASM-01",
            "text": "Synthetic forecast assumptions for tests only",
            "basis": "synthetic test fixture",
            "is_estimate": True,
        },
        {
            "assumption_id": "ASM-02",
            "text": "Synthetic discount rate and terminal growth for tests only",
            "basis": "synthetic test fixture",
            "is_estimate": True,
        },
    ]


def _policy():
    return {
        "numeric_tolerance_abs": 0.0,
        "allow_rating": False,
        "allow_target_price": True,
    }


def _build_registry():
    """Build a valid synthetic figure registry covering many formulas."""
    assumptions = _assumptions()
    figures = [
        make_figure(
            "FIG-REV-2025",
            "revenue",
            "reported",
            {"raw_value": 1234.5},
            "CNY_m",
            "FY2025",
            "Reported revenue (synthetic fixture)",
            decimals=1,
            assumption_ids=[],
        ),
        make_figure(
            "FIG-GROSS-MARGIN-2025",
            "gross_margin",
            "ratio",
            {"numerator": 740.7, "denominator": 1234.5, "scale": 100.0},
            "%",
            "FY2025",
            "Gross margin = gross profit / revenue (synthetic fixture)",
            decimals=1,
            assumption_ids=[],
        ),
        make_figure(
            "FIG-REV-GROWTH-2025",
            "revenue_growth",
            "growth_pct",
            {"current": 1234.5, "prior": 1000.0},
            "%",
            "FY2025",
            "Revenue growth versus prior year (synthetic fixture)",
            decimals=1,
            assumption_ids=["ASM-01"],
        ),
        make_figure(
            "FIG-DCF-PV-FCF",
            "pv_fcf",
            "dcf_pv_fcf",
            _dcf_inputs(),
            "CNY_m",
            "FY2026E-FY2028E",
            "PV of forecast FCF (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
        ),
        make_figure(
            "FIG-DCF-PV-TERMINAL",
            "pv_terminal",
            "dcf_pv_terminal",
            _dcf_inputs(),
            "CNY_m",
            "FY2028E",
            "PV of terminal value (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
        ),
        make_figure(
            "FIG-DCF-EV",
            "enterprise_value",
            "dcf_enterprise_value",
            _dcf_inputs(),
            "CNY_m",
            "FY2026E",
            "DCF enterprise value (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
        ),
        make_figure(
            "FIG-DCF-EQUITY",
            "equity_value",
            "dcf_equity_value",
            _dcf_inputs(),
            "CNY_m",
            "FY2026E",
            "DCF equity value (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
        ),
        make_figure(
            "FIG-DCF-PER-SHARE",
            "dcf_value_per_share",
            "dcf_per_share",
            _dcf_inputs(),
            "CNY_per_share",
            "FY2026E",
            "DCF value per share (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
        ),
        make_figure(
            "FIG-COMPS-MEAN",
            "comps_mean_multiple",
            "comps_mean",
            {"multiples": [15.0, 20.0, 25.0]},
            "x",
            "FY2026E",
            "Mean comps multiple (synthetic fixture)",
            decimals=1,
            assumption_ids=["ASM-01"],
        ),
        make_figure(
            "FIG-COMPS-IMPLIED",
            "comps_implied_per_share",
            "comps_implied_per_share",
            {"multiple": 20.0, "target_metric": 50.0, "net_cash": 25.0, "shares": 10.0},
            "CNY_per_share",
            "FY2026E",
            "Comps implied value per share (synthetic fixture)",
            decimals=2,
            assumption_ids=["ASM-01"],
        ),
        make_figure(
            "FIG-TARGET-PRICE",
            "target_price_per_share",
            "target_price",
            _target_inputs(),
            "CNY_per_share",
            "FY2026E",
            "Scenario-weighted target price (illustrative course output)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
            is_illustrative=True,
            rating=None,
            method="Illustrative scenario-weighted blend of synthetic DCF and comps values",
        ),
    ]
    target = figures[-1]
    return {
        "as_of": "2026-09-30",
        "currency": "CNY",
        "units": "CNY_m for financials, CNY_per_share for per-share values; x/%/CNY_m as labelled",
        "figures": figures,
        "target_price": {
            "figure_id": "FIG-TARGET-PRICE",
            "value": target["value"],
            "display": target["display"],
            "rating": None,
            "is_illustrative": True,
        },
        "assumptions": assumptions,
        "tables": [
            {
                "table_id": "TBL-01",
                "title": "Synthetic valuation summary",
                "columns": ["Item", "Value"],
                "rows": [
                    ["DCF value per share", "FIG-DCF-PER-SHARE"],
                    ["Comps implied value per share", "FIG-COMPS-IMPLIED"],
                    ["Illustrative target price", "FIG-TARGET-PRICE"],
                    ["Period", "FY2026E"],
                ],
            }
        ],
    }


def _find_figure(registry, figure_id):
    for fig in registry["figures"]:
        if fig.get("figure_id") == figure_id:
            return fig
    raise AssertionError(f"figure {figure_id} not found")


# ---------------------------------------------------------------------------
# 1-2. Rounding and display
# ---------------------------------------------------------------------------


class TestRoundingAndDisplay(unittest.TestCase):
    def test_round_half_up_ties_and_negatives(self):
        self.assertEqual(round_half_up(1.005, 2), 1.01)
        self.assertEqual(round_half_up(2.675, 2), 2.68)
        self.assertEqual(round_half_up(-1.005, 2), -1.01)
        self.assertEqual(round_half_up(1.5, 0), 2.0)
        self.assertEqual(round_half_up(2.5, 0), 3.0)
        self.assertEqual(round_half_up(-2.5, 0), -3.0)
        self.assertEqual(round_half_up(12.344, 2), 12.34)
        self.assertEqual(round_half_up(12.345, 2), 12.35)
        self.assertEqual(round_half_up(0.0005, 3), 0.001)
        self.assertEqual(round_half_up(1234.5, 6), 1234.5)
        self.assertEqual(round_half_up(2, 2), 2.0)
        self.assertIsInstance(round_half_up(1.005, 2), float)

    def test_round_half_up_negative_zero_normalised(self):
        rounded = round_half_up(-0.001, 2)
        self.assertEqual(rounded, 0.0)
        self.assertEqual(math.copysign(1.0, rounded), 1.0)
        self.assertEqual(format_display(rounded, "CNY", 2), "¥0.00")

    def test_round_half_up_rejects_bad_values(self):
        for bad in (True, False, float("nan"), float("inf"), float("-inf"), "1.5", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                round_half_up(bad, 2)

    def test_round_half_up_rejects_bad_decimals(self):
        for bad in (-1, 7, 100, True, False, 2.0, "2", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                round_half_up(1.23, bad)

    def test_format_display_all_units(self):
        self.assertEqual(format_display(1234.5, "CNY", 2), "¥1,234.50")
        self.assertEqual(format_display(-1234.5, "CNY", 2), "¥-1,234.50")
        self.assertEqual(format_display(1234.5, "CNY_per_share", 2), "¥1,234.50")
        self.assertEqual(format_display(1234.5, "CNY_m", 1), "1,234.5 百万元")
        self.assertEqual(format_display(12.34, "%", 2), "12.34%")
        self.assertEqual(format_display(12.3, "x", 1), "12.3x")
        self.assertEqual(format_display(0.1234, "ratio", 3), "0.123")
        self.assertEqual(format_display(1000000.0, "shares", 0), "1,000,000 股")
        self.assertEqual(format_display(0.0, "CNY", 0), "¥0")
        self.assertEqual(format_display(-5.5, "%", 1), "-5.5%")

    def test_format_display_rejects_bad_inputs(self):
        for args in (
            (1.0, "USD", 2),
            (1.0, "cny", 2),
            (1.0, None, 2),
            (float("nan"), "CNY", 2),
            (float("inf"), "CNY", 2),
            (True, "CNY", 2),
            (1.0, "CNY", 7),
            (1.0, "CNY", -1),
            (1.0, "CNY", True),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                format_display(*args)


# ---------------------------------------------------------------------------
# 3. Formula evaluation
# ---------------------------------------------------------------------------


class TestEvaluateFormula(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(COMPUTED_BY, "app.tools.finance")
        self.assertEqual(
            ALLOWED_UNITS,
            ("CNY", "CNY_m", "CNY_per_share", "x", "%", "ratio", "shares"),
        )
        expected_formula_ids = {
            "reported",
            "ratio",
            "growth_pct",
            "difference",
            "sum",
            "weighted_average",
            "comps_mean",
            "comps_median",
            "comps_implied_per_share",
            *DCF_IDS,
            "target_price",
        }
        self.assertEqual(set(FORMULA_IDS), expected_formula_ids)
        self.assertEqual(len(FORMULA_IDS), len(expected_formula_ids))
        self.assertIsInstance(FORMULA_IDS, tuple)

    def test_reported(self):
        self.assertEqual(evaluate_formula("reported", {"raw_value": 1234.5}), 1234.5)
        self.assertEqual(evaluate_formula("reported", {"raw_value": -10}), -10.0)
        self.assertEqual(evaluate_formula("reported", {"raw_value": 0}), 0.0)
        for bad in (
            {"raw_value": float("nan")},
            {"raw_value": float("inf")},
            {"raw_value": float("-inf")},
            {"raw_value": True},
            {"raw_value": "12"},
            {"raw_value": None},
            {},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("reported", bad)

    def test_ratio(self):
        self.assertEqual(
            evaluate_formula("ratio", {"numerator": 250.0, "denominator": 1000.0}), 0.25
        )
        self.assertEqual(
            evaluate_formula(
                "ratio", {"numerator": 250.0, "denominator": 1000.0, "scale": 100.0}
            ),
            25.0,
        )
        self.assertEqual(
            evaluate_formula(
                "ratio", {"numerator": -30.0, "denominator": 100.0, "scale": 100.0}
            ),
            -30.0,
        )
        for bad in (
            {"numerator": 1.0, "denominator": 0.0},
            {"numerator": 1.0, "denominator": 0.0, "scale": 100.0},
            {"numerator": 1.0},
            {"denominator": 2.0},
            {"numerator": float("nan"), "denominator": 2.0},
            {"numerator": 1.0, "denominator": 2.0, "scale": float("inf")},
            {"numerator": True, "denominator": 2.0},
            {"numerator": 1.0, "denominator": 2.0, "scale": None},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("ratio", bad)

    def test_growth_pct_with_negative_prior(self):
        self.assertEqual(
            evaluate_formula("growth_pct", {"current": 110.0, "prior": 100.0}), 10.0
        )
        self.assertEqual(
            evaluate_formula("growth_pct", {"current": 50.0, "prior": -100.0}), 150.0
        )
        self.assertEqual(
            evaluate_formula("growth_pct", {"current": -50.0, "prior": -100.0}), 50.0
        )
        self.assertEqual(
            evaluate_formula("growth_pct", {"current": -150.0, "prior": -100.0}), -50.0
        )
        self.assertEqual(
            evaluate_formula("growth_pct", {"current": 0.0, "prior": 100.0}), -100.0
        )
        for bad in (
            {"current": 10.0, "prior": 0.0},
            {"current": 10.0, "prior": 0},
            {"current": float("nan"), "prior": 100.0},
            {"current": 10.0},
            {"prior": 100.0},
            {"current": False, "prior": 100.0},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("growth_pct", bad)

    def test_difference(self):
        self.assertEqual(evaluate_formula("difference", {"a": 500.0, "b": 300.0}), 200.0)
        self.assertEqual(
            evaluate_formula("difference", {"a": 500.0, "b": 300.0, "scale": 100.0}),
            20000.0,
        )
        self.assertEqual(evaluate_formula("difference", {"a": 300.0, "b": 500.0}), -200.0)
        with self.assertRaises(ValueError):
            evaluate_formula("difference", {"a": 1.0})
        with self.assertRaises(ValueError):
            evaluate_formula("difference", {"a": float("inf"), "b": 1.0})
        with self.assertRaises(ValueError):
            evaluate_formula("difference", {"a": 1.0, "b": 2.0, "scale": float("nan")})

    def test_sum(self):
        self.assertEqual(evaluate_formula("sum", {"values": [1.5, 2.5, 3.0]}), 7.0)
        self.assertEqual(evaluate_formula("sum", {"values": [-2.0, 5.0]}), 3.0)
        for bad in (
            {"values": []},
            {"values": [1.0, float("nan")]},
            {"values": [1.0, float("inf")]},
            {"values": [1.0, True]},
            {"values": "123"},
            {"values": [1.0, "2"]},
            {"values": [1.0, None]},
            {},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("sum", bad)

    def test_weighted_average(self):
        self.assertEqual(
            evaluate_formula(
                "weighted_average",
                {
                    "values": {"a": 10.0, "b": 20.0, "c": 30.0},
                    "weights": {"a": 0.2, "b": 0.3, "c": 0.5},
                },
            ),
            23.0,
        )
        self.assertEqual(
            evaluate_formula(
                "weighted_average", {"values": {"only": 7.5}, "weights": {"only": 1.0}}
            ),
            7.5,
        )
        near_one = evaluate_formula(
            "weighted_average",
            {
                "values": {"a": 10.0, "b": 20.0},
                "weights": {"a": 0.5, "b": 0.5 + 1e-12},
            },
        )
        self.assertAlmostEqual(near_one, 15.0 + 2e-11, places=12)
        for bad in (
            {"values": {}, "weights": {}},
            {"values": {"a": 1.0, "b": 2.0}, "weights": {"a": 1.0}},
            {"values": {"a": 1.0, "b": 2.0}, "weights": {"a": 0.5, "c": 0.5}},
            {"values": {"a": 1.0, "b": 2.0}, "weights": {"a": 1.1, "b": -0.1}},
            {"values": {"a": 1.0, "b": 2.0}, "weights": {"a": 0.5, "b": 0.4}},
            {"values": {"a": 1.0, "b": 2.0}, "weights": {"a": 0.5, "b": 0.500001}},
            {"values": {"a": float("nan")}, "weights": {"a": 1.0}},
            {"values": {"a": 1.0}, "weights": {"a": float("inf")}},
            {"values": {"a": True}, "weights": {"a": 1.0}},
            {"values": [1.0], "weights": [1.0]},
            {"values": {"a": 1.0}},
            {"weights": {"a": 1.0}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("weighted_average", bad)

    def test_comps_mean_and_median(self):
        self.assertEqual(
            evaluate_formula("comps_mean", {"multiples": [10.0, 20.0, 30.0]}), 20.0
        )
        self.assertEqual(
            evaluate_formula("comps_mean", {"multiples": [10.0, 20.0, 40.0]}), 70.0 / 3.0
        )
        self.assertEqual(
            evaluate_formula("comps_median", {"multiples": [30.0, 10.0, 20.0]}), 20.0
        )
        self.assertEqual(
            evaluate_formula("comps_median", {"multiples": [10.0, 20.0, 30.0, 40.0]}),
            25.0,
        )
        self.assertEqual(evaluate_formula("comps_median", {"multiples": [5.0]}), 5.0)
        for fid in ("comps_mean", "comps_median"):
            for bad in (
                {"multiples": []},
                {"multiples": [10.0, 0.0]},
                {"multiples": [10.0, -5.0]},
                {"multiples": [10.0, float("nan")]},
                {"multiples": [10.0, float("inf")]},
                {"multiples": 10.0},
                {"multiples": [True]},
                {},
            ):
                with self.subTest(fid=fid, bad=bad), self.assertRaises(ValueError):
                    evaluate_formula(fid, bad)

    def test_comps_implied_per_share(self):
        self.assertEqual(
            evaluate_formula(
                "comps_implied_per_share",
                {"multiple": 20.0, "target_metric": 100.0, "net_cash": 50.0, "shares": 10.0},
            ),
            205.0,
        )
        self.assertEqual(
            evaluate_formula(
                "comps_implied_per_share",
                {"multiple": 10.0, "target_metric": 50.0, "net_cash": -25.0, "shares": 5.0},
            ),
            95.0,
        )
        self.assertEqual(
            evaluate_formula(
                "comps_implied_per_share",
                {"multiple": 10.0, "target_metric": 50.0, "net_cash": 0.0, "shares": 5.0},
            ),
            100.0,
        )
        base = {"multiple": 20.0, "target_metric": 100.0, "net_cash": 50.0, "shares": 10.0}
        for key, bad_value in (
            ("multiple", 0.0),
            ("multiple", -2.0),
            ("target_metric", 0.0),
            ("target_metric", -1.0),
            ("shares", 0.0),
            ("shares", -5.0),
            ("net_cash", float("nan")),
            ("multiple", float("inf")),
        ):
            bad = dict(base)
            bad[key] = bad_value
            with self.subTest(key=key, bad_value=bad_value), self.assertRaises(ValueError):
                evaluate_formula("comps_implied_per_share", bad)
        for missing in ("multiple", "target_metric", "net_cash", "shares"):
            bad = dict(base)
            del bad[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                evaluate_formula("comps_implied_per_share", bad)

    def test_dcf_formula_ids(self):
        inputs = _dcf_inputs()
        pv_fcf = evaluate_formula("dcf_pv_fcf", inputs)
        pv_terminal = evaluate_formula("dcf_pv_terminal", inputs)
        ev = evaluate_formula("dcf_enterprise_value", inputs)
        equity = evaluate_formula("dcf_equity_value", inputs)
        per_share = evaluate_formula("dcf_per_share", inputs)
        sensitivity = evaluate_formula("sensitivity_per_share", inputs)
        # Hard-coded independent expectations for forecast [100, 110, 121],
        # WACC 10%, growth 2%, net cash 50 and 10 shares.
        self.assertAlmostEqual(pv_fcf, 272.7272727272727, places=9)
        self.assertAlmostEqual(pv_terminal, 1159.0909090909088, places=9)
        self.assertAlmostEqual(ev, 1431.8181818181815, places=9)
        self.assertAlmostEqual(equity, 1481.8181818181815, places=9)
        self.assertAlmostEqual(per_share, 148.18181818181816, places=9)
        self.assertEqual(sensitivity, per_share)
        self.assertAlmostEqual(ev, pv_fcf + pv_terminal, places=9)
        self.assertAlmostEqual(equity, ev + 50.0, places=9)
        self.assertAlmostEqual(per_share, equity / 10.0, places=9)
        for fid in DCF_IDS:
            with self.subTest(fid=fid):
                self.assertIsInstance(evaluate_formula(fid, inputs), float)

    def test_dcf_rejects_invalid_inputs(self):
        base = _dcf_inputs()
        cases = [
            ("wacc equals growth", "wacc", 0.02),
            ("wacc below growth", "wacc", 0.01),
            ("wacc zero", "wacc", 0.0),
            ("wacc negative", "wacc", -0.05),
            ("growth minus one", "terminal_growth", -1.0),
            ("growth below minus one", "terminal_growth", -1.5),
            ("shares zero", "shares", 0.0),
            ("shares negative", "shares", -10.0),
            ("empty forecast", "fcf_forecast", []),
            ("nan forecast element", "fcf_forecast", [100.0, float("nan"), 121.0]),
            ("inf forecast element", "fcf_forecast", [100.0, float("inf"), 121.0]),
            ("bool forecast element", "fcf_forecast", [100.0, True, 121.0]),
            ("nan wacc", "wacc", float("nan")),
            ("nan growth", "terminal_growth", float("nan")),
            ("nan net cash", "net_cash", float("nan")),
            ("string forecast", "fcf_forecast", "100,110,121"),
        ]
        for label, key, value in cases:
            bad = dict(base)
            bad[key] = value
            for fid in DCF_IDS:
                with self.subTest(fid=fid, case=label), self.assertRaises(ValueError):
                    evaluate_formula(fid, bad)
        for fid in DCF_IDS:
            for missing in ("fcf_forecast", "wacc", "terminal_growth", "net_cash", "shares"):
                bad = dict(base)
                del bad[missing]
                with self.subTest(fid=fid, missing=missing), self.assertRaises(ValueError):
                    evaluate_formula(fid, bad)
            with self.subTest(fid=fid), self.assertRaises(ValueError):
                evaluate_formula(fid, [])

    def test_target_price_formula(self):
        self.assertEqual(evaluate_formula("target_price", _target_inputs()), 97.5)
        equal = {
            "scenario_values": {"bear": 90.0, "base": 90.0, "bull": 90.0},
            "weights": {"bear": 0.0, "base": 0.0, "bull": 1.0},
        }
        self.assertEqual(evaluate_formula("target_price", equal), 90.0)
        bad_cases = [
            {
                "scenario_values": {"bear": 110.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": 0.4, "base": 0.2, "bull": 0.4},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 130.0, "bull": 120.0},
                "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": 0.2, "base": 0.4, "bull": 0.3},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": -0.25, "base": 0.75, "bull": 0.5},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": 0.5, "base": 0.5},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0},
                "weights": {"bear": 0.5, "base": 0.5},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0, "worst": 10.0},
                "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25, "worst": 0.0},
            },
            {
                "scenario_values": {"bear": 80.0, "base": float("nan"), "bull": 120.0},
                "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
            },
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": 0.25, "base": 0.5, "bull": float("inf")},
            },
            {
                "scenario_values": [80.0, 95.0, 120.0],
                "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
            },
        ]
        for bad in bad_cases:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_formula("target_price", bad)

    def test_unsupported_formula_and_bad_inputs(self):
        for fid in ("ebitda", "", "DCF_PER_SHARE", "dcf", None, 123, ["reported"]):
            with self.subTest(fid=fid), self.assertRaises(ValueError):
                evaluate_formula(fid, {"raw_value": 1.0})
        with self.assertRaises(ValueError):
            evaluate_formula("reported", [("raw_value", 1.0)])
        with self.assertRaises(ValueError):
            evaluate_formula("reported", None)
        # Extra unrelated keys are ignored rather than treated as inputs.
        self.assertEqual(
            evaluate_formula("reported", {"raw_value": 1.0, "note": "ignored"}),
            1.0,
        )


# ---------------------------------------------------------------------------
# 4-5. dcf_value and sensitivity_grid
# ---------------------------------------------------------------------------


class TestDcfValueAndSensitivityGrid(unittest.TestCase):
    def test_dcf_value_raw_components(self):
        result = dcf_value(
            [100.0, 110.0, 121.0], 0.10, 0.02, net_cash=50.0, shares=10.0
        )
        self.assertEqual(result["fcf_forecast"], [100.0, 110.0, 121.0])
        self.assertEqual(result["wacc"], 0.10)
        self.assertEqual(result["terminal_growth"], 0.02)
        self.assertEqual(result["net_cash"], 50.0)
        self.assertEqual(result["shares"], 10.0)
        self.assertAlmostEqual(result["pv_fcf"], 272.7272727272727, places=9)
        self.assertAlmostEqual(result["pv_terminal"], 1159.0909090909088, places=9)
        self.assertAlmostEqual(result["terminal_value"], 1542.75, places=9)
        self.assertAlmostEqual(result["enterprise_value"], 1431.8181818181815, places=9)
        self.assertAlmostEqual(result["equity_value"], 1481.8181818181815, places=9)
        self.assertAlmostEqual(result["value_per_share"], 148.18181818181816, places=9)
        # Independent cross-checks of the raw formulas.
        self.assertAlmostEqual(
            result["terminal_value"], 121.0 * 1.02 / (0.10 - 0.02), places=9
        )
        self.assertAlmostEqual(
            result["pv_terminal"], result["terminal_value"] / (1.10 ** 3), places=9
        )
        self.assertAlmostEqual(
            result["pv_fcf"],
            math.fsum(f / (1.10 ** t) for t, f in enumerate([100.0, 110.0, 121.0], start=1)),
            places=9,
        )

    def test_dcf_value_defaults_and_input_isolation(self):
        forecast = [100.0, 110.0, 121.0]
        result = dcf_value(forecast, 0.10, 0.02)
        self.assertEqual(result["net_cash"], 0.0)
        self.assertEqual(result["shares"], 1.0)
        self.assertAlmostEqual(result["value_per_share"], result["enterprise_value"], places=9)
        forecast.append(999.0)
        self.assertEqual(result["fcf_forecast"], [100.0, 110.0, 121.0])

    def test_dcf_value_single_year_manual(self):
        # One forecast year at wacc 25%, g 5%, net cash -10, 2 shares:
        # PV FCF = 50/1.25 = 40; TV = 50*1.05/0.20 = 262.5; PV TV = 262.5/1.25 = 210;
        # EV = 250; equity = 240; per share = 120.
        result = dcf_value([50.0], 0.25, 0.05, net_cash=-10.0, shares=2.0)
        self.assertAlmostEqual(result["pv_fcf"], 40.0, places=12)
        self.assertAlmostEqual(result["terminal_value"], 262.5, places=12)
        self.assertAlmostEqual(result["pv_terminal"], 210.0, places=12)
        self.assertAlmostEqual(result["enterprise_value"], 250.0, places=12)
        self.assertAlmostEqual(result["equity_value"], 240.0, places=12)
        self.assertAlmostEqual(result["value_per_share"], 120.0, places=12)

    def test_dcf_value_raises(self):
        for args, kwargs in (
            (([100.0], 0.05, 0.05), {}),
            (([100.0], 0.05, 0.06), {}),
            (([100.0], 0.10, 0.02), {"shares": 0.0}),
            (([100.0], 0.10, 0.02), {"shares": -1.0}),
            (([], 0.10, 0.02), {}),
            (([100.0, float("nan")], 0.10, 0.02), {}),
            (([100.0], 0.10, -1.0), {}),
            (([100.0], 0.10, 0.02), {"net_cash": float("inf")}),
            (([100.0], 0.10, 0.02), {"net_cash": float("nan")}),
        ):
            with self.subTest(args=args, kwargs=kwargs), self.assertRaises(ValueError):
                dcf_value(*args, **kwargs)

    def test_sensitivity_grid_structure_and_invalid_cells(self):
        wacc_values = [0.08, 0.10, 0.14]
        growth_values = [0.02, 0.05, 0.10, 0.14]
        grid = sensitivity_grid(
            [100.0, 110.0, 121.0], 50.0, 10.0, wacc_values, growth_values
        )
        self.assertEqual(grid["wacc_values"], wacc_values)
        self.assertEqual(grid["growth_values"], growth_values)
        self.assertEqual(len(grid["values"]), len(wacc_values))
        for row in grid["values"]:
            self.assertEqual(len(row), len(growth_values))
        # Row 0 (WACC 8%): growth 2% / 5% valid; 10% / 14% have WACC <= g.
        self.assertIsNotNone(grid["values"][0][0])
        self.assertIsNotNone(grid["values"][0][1])
        self.assertIsNone(grid["values"][0][2])
        self.assertIsNone(grid["values"][0][3])
        # Row 1 (WACC 10%): growth 2% valid (hard-coded raw per-share value);
        # growth 10% equals WACC -> None.
        self.assertAlmostEqual(grid["values"][1][0], 148.18181818181816, places=9)
        self.assertIsNotNone(grid["values"][1][1])
        self.assertIsNone(grid["values"][1][2])
        self.assertIsNone(grid["values"][1][3])
        # Row 2 (WACC 14%): growth 2%, 5%, 10% valid; growth 14% equals WACC -> None.
        self.assertIsNotNone(grid["values"][2][0])
        self.assertIsNotNone(grid["values"][2][1])
        self.assertIsNotNone(grid["values"][2][2])
        self.assertIsNone(grid["values"][2][3])
        # Every valid cell equals the DCF per-share value for the same pair.
        for r, wacc in enumerate(wacc_values):
            for c, growth in enumerate(growth_values):
                if wacc > growth:
                    expected = dcf_value(
                        [100.0, 110.0, 121.0], wacc, growth, net_cash=50.0, shares=10.0
                    )["value_per_share"]
                    self.assertAlmostEqual(grid["values"][r][c], expected, places=9)

    def test_sensitivity_grid_non_positive_axis_returns_none(self):
        grid = sensitivity_grid([100.0], 0.0, 1.0, [0.0, -0.1, 0.10], [-1.0, 0.0, 0.05])
        self.assertEqual(grid["values"][0], [None, None, None])
        self.assertEqual(grid["values"][1], [None, None, None])
        self.assertIsNone(grid["values"][2][0])
        self.assertIsNotNone(grid["values"][2][1])
        self.assertIsNotNone(grid["values"][2][2])

    def test_sensitivity_grid_raises_on_bad_inputs(self):
        for kwargs in (
            dict(fcf_forecast=[], net_cash=50.0, shares=10.0, wacc_values=[0.10], growth_values=[0.02]),
            dict(fcf_forecast=[100.0], net_cash=float("nan"), shares=10.0, wacc_values=[0.10], growth_values=[0.02]),
            dict(fcf_forecast=[100.0], net_cash=50.0, shares=0.0, wacc_values=[0.10], growth_values=[0.02]),
            dict(fcf_forecast=[100.0], net_cash=50.0, shares=10.0, wacc_values=[], growth_values=[0.02]),
            dict(fcf_forecast=[100.0], net_cash=50.0, shares=10.0, wacc_values=[0.10], growth_values=[]),
            dict(fcf_forecast=[100.0], net_cash=50.0, shares=10.0, wacc_values=[float("nan")], growth_values=[0.02]),
            dict(fcf_forecast=[100.0], net_cash=50.0, shares=10.0, wacc_values=[0.10], growth_values=[float("inf")]),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                sensitivity_grid(**kwargs)


# ---------------------------------------------------------------------------
# 6. comps_stats
# ---------------------------------------------------------------------------


class TestCompsStats(unittest.TestCase):
    def test_basic_stats_only(self):
        stats = comps_stats([20.0, 10.0, 40.0])
        self.assertEqual(set(stats.keys()), {"mean", "median", "min", "max", "count"})
        self.assertAlmostEqual(stats["mean"], 70.0 / 3.0, places=12)
        self.assertEqual(stats["median"], 20.0)
        self.assertEqual(stats["min"], 10.0)
        self.assertEqual(stats["max"], 40.0)
        self.assertEqual(stats["count"], 3)
        even = comps_stats([10.0, 40.0, 20.0, 30.0])
        self.assertEqual(even["median"], 25.0)
        self.assertEqual(even["count"], 4)

    def test_implied_ev_values(self):
        stats = comps_stats([10.0, 20.0, 40.0, 30.0], target_metric=100.0)
        self.assertAlmostEqual(stats["mean"], 25.0, places=12)
        self.assertEqual(stats["median"], 25.0)
        self.assertEqual(stats["implied_ev_by_mean"], 2500.0)
        self.assertEqual(stats["implied_ev_by_median"], 2500.0)
        self.assertNotIn("implied_per_share_by_mean", stats)
        self.assertNotIn("implied_per_share_by_median", stats)
        uneven = comps_stats([10.0, 20.0, 40.0], target_metric=100.0)
        self.assertAlmostEqual(
            uneven["implied_ev_by_mean"], (70.0 / 3.0) * 100.0, places=9
        )
        self.assertEqual(uneven["implied_ev_by_median"], 2000.0)

    def test_implied_per_share_values(self):
        stats = comps_stats(
            [10.0, 20.0, 40.0], target_metric=100.0, net_cash=50.0, shares=10.0
        )
        self.assertAlmostEqual(
            stats["implied_ev_by_mean"], (70.0 / 3.0) * 100.0, places=9
        )
        self.assertEqual(stats["implied_ev_by_median"], 2000.0)
        self.assertAlmostEqual(
            stats["implied_per_share_by_mean"],
            ((70.0 / 3.0) * 100.0 + 50.0) / 10.0,
            places=9,
        )
        self.assertEqual(stats["implied_per_share_by_median"], 205.0)
        negative_cash = comps_stats(
            [10.0, 20.0, 40.0], target_metric=100.0, net_cash=-50.0, shares=10.0
        )
        self.assertEqual(negative_cash["implied_per_share_by_median"], 195.0)
        zero_cash = comps_stats([20.0], target_metric=100.0, shares=4.0)
        self.assertEqual(zero_cash["implied_per_share_by_mean"], 500.0)
        self.assertEqual(zero_cash["implied_per_share_by_median"], 500.0)

    def test_comps_stats_invalid_inputs(self):
        for kwargs in (
            dict(multiples=[]),
            dict(multiples=[10.0, 0.0]),
            dict(multiples=[10.0, -5.0]),
            dict(multiples=[10.0, float("nan")]),
            dict(multiples=[10.0, float("inf")]),
            dict(multiples=10.0),
            dict(multiples=[10.0], target_metric=0.0),
            dict(multiples=[10.0], target_metric=-5.0),
            dict(multiples=[10.0], target_metric=float("nan")),
            dict(multiples=[10.0], target_metric=100.0, net_cash=float("nan")),
            dict(multiples=[10.0], target_metric=100.0, shares=0.0),
            dict(multiples=[10.0], target_metric=100.0, shares=-1.0),
            dict(multiples=[10.0], target_metric=100.0, shares=float("inf")),
            dict(multiples=[10.0], shares=5.0),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                comps_stats(**kwargs)


# ---------------------------------------------------------------------------
# 7. make_figure
# ---------------------------------------------------------------------------


class TestMakeFigure(unittest.TestCase):
    def test_make_figure_rounds_and_formats(self):
        fig = make_figure(
            "FIG-REV-2025",
            "revenue",
            "reported",
            {"raw_value": 2.675},
            "CNY_per_share",
            "FY2025",
            "Reported value (synthetic)",
            decimals=2,
        )
        self.assertEqual(fig["figure_id"], "FIG-REV-2025")
        self.assertEqual(fig["metric"], "revenue")
        self.assertEqual(fig["value"], 2.68)
        self.assertEqual(fig["display"], "¥2.68")
        self.assertEqual(fig["unit"], "CNY_per_share")
        self.assertEqual(fig["period"], "FY2025")
        self.assertEqual(fig["formula"], "Reported value (synthetic)")
        self.assertEqual(fig["formula_id"], "reported")
        self.assertEqual(fig["inputs"], {"raw_value": 2.675})
        self.assertEqual(fig["computed_by"], COMPUTED_BY)
        self.assertEqual(fig["computed_by"], "app.tools.finance")
        self.assertEqual(fig["rounding"], {"mode": "half_up", "decimals": 2})
        self.assertEqual(fig["assumption_ids"], [])
        self.assertIsInstance(fig["value"], float)

        fig_neg = make_figure(
            "FIG-NEG-2025",
            "delta",
            "reported",
            {"raw_value": -1234.5},
            "CNY",
            "FY2025",
            "Negative synthetic value",
        )
        self.assertEqual(fig_neg["value"], -1234.5)
        self.assertEqual(fig_neg["display"], "¥-1,234.50")
        self.assertEqual(fig_neg["rounding"], {"mode": "half_up", "decimals": 2})

        fig_m = make_figure(
            "FIG-REV-2026",
            "revenue",
            "reported",
            {"raw_value": 1234.5},
            "CNY_m",
            "FY2026E",
            "Revenue",
            decimals=1,
        )
        self.assertEqual(fig_m["display"], "1,234.5 百万元")

        fig_shares = make_figure(
            "FIG-SHARES-2025",
            "shares",
            "reported",
            {"raw_value": 1000000},
            "shares",
            "FY2025",
            "Share count",
            decimals=0,
        )
        self.assertEqual(fig_shares["display"], "1,000,000 股")
        self.assertEqual(fig_shares["value"], 1000000.0)

    def test_formula_chain_matches_evaluator(self):
        inputs = _target_inputs()
        fig = make_figure(
            "FIG-TEST-SCENARIO",
            "scenario_value",
            "target_price",
            inputs,
            "ratio",
            "FY2026E",
            "Weighted scenario",
            decimals=3,
        )
        self.assertEqual(fig["value"], 97.5)
        self.assertEqual(fig["display"], "97.500")
        # Mutating caller-owned inputs must not alter the stored figure.
        inputs["weights"]["base"] = 0.0
        self.assertEqual(fig["inputs"]["weights"]["base"], 0.5)
        self.assertEqual(evaluate_formula("target_price", fig["inputs"]), 97.5)

    def test_extra_keys_preserved(self):
        target = make_figure(
            "FIG-TARGET-PRICE",
            "target_price_per_share",
            "target_price",
            _target_inputs(),
            "CNY_per_share",
            "FY2026E",
            "Scenario-weighted target price (illustrative)",
            decimals=2,
            assumption_ids=["ASM-01", "ASM-02"],
            is_illustrative=True,
            rating=None,
            method="Synthetic scenario-weighted blend (illustrative only)",
        )
        self.assertEqual(target["figure_id"], "FIG-TARGET-PRICE")
        self.assertEqual(target["formula_id"], "target_price")
        self.assertEqual(target["value"], 97.5)
        self.assertEqual(target["display"], "¥97.50")
        self.assertIs(target["is_illustrative"], True)
        self.assertIn("rating", target)
        self.assertIsNone(target["rating"])
        self.assertEqual(
            target["method"], "Synthetic scenario-weighted blend (illustrative only)"
        )
        self.assertEqual(target["assumption_ids"], ["ASM-01", "ASM-02"])
        self.assertEqual(target["computed_by"], COMPUTED_BY)
        self.assertEqual(target["rounding"], {"mode": "half_up", "decimals": 2})
        # rating: null and is_illustrative: true survive a JSON round-trip.
        text = json.dumps(target)
        self.assertIn('"rating": null', text)
        payload = json.loads(text)
        self.assertIsNone(payload["rating"])
        self.assertIs(payload["is_illustrative"], True)
        self.assertEqual(payload["value"], 97.5)
        # Arbitrary extra metadata is kept too.
        annotated = make_figure(
            "FIG-ANNOTATED",
            "metric",
            "reported",
            {"raw_value": 1.0},
            "x",
            "FY2025",
            "Annotated",
            decimals=1,
            custom_meta={"note": "kept"},
        )
        self.assertEqual(annotated["custom_meta"], {"note": "kept"})

    def test_make_figure_rejects_invalid_arguments(self):
        base = dict(
            figure_id="FIG-OK-1",
            metric="metric",
            formula_id="reported",
            inputs={"raw_value": 1.0},
            unit="CNY",
            period="FY2025",
            formula="Reported",
        )
        for bad_fid in (
            "",
            "FIG-",
            "FIG-lower",
            "fig-upper",
            "TARGET-PRICE",
            "FIG-BAD_ID",
            "FIG-BAD.ID",
            "FIG--A",
            "FIG-A-",
            "FIG-A B",
            "FIG-价格",
        ):
            with self.subTest(bad_fid=bad_fid), self.assertRaises(ValueError):
                make_figure(**dict(base, figure_id=bad_fid))
        for good_fid in ("FIG-A", "FIG-A1", "FIG-REV-2025", "FIG-TARGET-PRICE", "FIG-X9-Y8-Z7"):
            fig = make_figure(**dict(base, figure_id=good_fid))
            self.assertEqual(fig["figure_id"], good_fid)
        for key, bad_value in (
            ("unit", "USD"),
            ("unit", "cny"),
            ("unit", None),
            ("formula_id", "ebitda"),
            ("formula_id", None),
            ("formula_id", "DCF"),
            ("decimals", 7),
            ("decimals", -1),
            ("decimals", True),
            ("decimals", "2"),
            ("inputs", [("raw_value", 1.0)]),
            ("metric", ""),
            ("metric", "  "),
            ("metric", 5),
            ("period", ""),
            ("period", None),
            ("formula", ""),
            ("formula", "   "),
            ("assumption_ids", "ASM-01"),
            ("assumption_ids", ["ASM-1"]),
            ("assumption_ids", ["ASM-001"]),
            ("assumption_ids", ["asm-01"]),
            ("assumption_ids", [1]),
            ("assumption_ids", ["bad"]),
        ):
            kwargs = dict(base)
            kwargs[key] = bad_value
            with self.subTest(key=key, bad_value=bad_value), self.assertRaises(ValueError):
                make_figure(**kwargs)
        with self.assertRaises(ValueError):
            make_figure(
                **dict(
                    base,
                    formula_id="ratio",
                    inputs={"numerator": 1.0, "denominator": 0.0},
                )
            )
        for reserved in (
            {"value": 999.0},
            {"display": "fake"},
            {"computed_by": "someone.else"},
            {"rounding": {"mode": "bankers", "decimals": 2}},
        ):
            with self.subTest(reserved=reserved), self.assertRaises(ValueError):
                make_figure(**dict(base, **reserved))


# ---------------------------------------------------------------------------
# 8. verify_registry
# ---------------------------------------------------------------------------


class TestVerifyRegistry(unittest.TestCase):
    def assertFindingsShape(self, findings):
        self.assertIsInstance(findings, list)
        for finding in findings:
            self.assertEqual(
                set(finding.keys()),
                {
                    "code",
                    "severity",
                    "category",
                    "location",
                    "observation",
                    "required_fix",
                    "acceptance_check",
                },
            )
            self.assertIn(finding["severity"], ("BLOCKER", "MAJOR"))
            self.assertIn(finding["category"], ("numeric", "valuation", "assumption"))
            self.assertEqual(finding["location"]["artifact"], "model/outputs.json")
            self.assertIsInstance(finding["location"]["anchor"], str)
            self.assertTrue(finding["location"]["anchor"])
            for key in ("code", "observation", "required_fix", "acceptance_check"):
                self.assertIsInstance(finding[key], str)
                self.assertTrue(finding[key].strip())

    def assertFinding(
        self,
        findings,
        code,
        anchor=None,
        category=None,
        severity=None,
        contains=None,
    ):
        self.assertFindingsShape(findings)
        matches = [f for f in findings if f["code"] == code]
        self.assertTrue(
            matches, f"expected finding {code} in {[f['code'] for f in findings]}"
        )
        if anchor is not None:
            self.assertTrue(
                any(f["location"]["anchor"] == anchor for f in matches),
                f"expected anchor {anchor!r} for {code}, got "
                f"{[f['location']['anchor'] for f in matches]}",
            )
        if category is not None:
            self.assertTrue(any(f["category"] == category for f in matches))
        if severity is not None:
            self.assertTrue(any(f["severity"] == severity for f in matches))
        if contains is not None:
            self.assertTrue(
                any(contains in f["observation"] for f in matches),
                f"expected {contains!r} in observation of {code}",
            )

    def codes(self, findings):
        return [finding["code"] for finding in findings]

    # -- valid fixture -----------------------------------------------------

    def test_valid_registry_passes(self):
        registry = _build_registry()
        self.assertEqual(verify_registry(registry), [])
        self.assertEqual(verify_registry(copy.deepcopy(registry), _policy()), [])
        self.assertEqual(
            verify_registry(
                copy.deepcopy(registry), _policy(), copy.deepcopy(_assumptions())
            ),
            [],
        )
        self.assertEqual(
            verify_registry(copy.deepcopy(registry), {}, copy.deepcopy(_assumptions())),
            [],
        )
        # Empty policy object and omitted policy both mean zero tolerance.
        self.assertEqual(
            verify_registry(copy.deepcopy(registry), None, _assumptions()), []
        )

    def test_valid_registry_survives_json_round_trip(self):
        registry = _build_registry()
        payload = json.loads(json.dumps(registry))
        self.assertEqual(verify_registry(payload, _policy(), payload["assumptions"]), [])
        self.assertIn('"rating": null', json.dumps(payload))

    def test_target_price_generated_and_recomputable(self):
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        self.assertEqual(target["formula_id"], "target_price")
        self.assertEqual(
            target["inputs"],
            {
                "scenario_values": {"bear": 80.0, "base": 95.0, "bull": 120.0},
                "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
            },
        )
        raw = evaluate_formula("target_price", target["inputs"])
        self.assertEqual(raw, 97.5)
        self.assertEqual(round_half_up(raw, 2), 97.5)
        self.assertEqual(target["value"], 97.5)
        self.assertEqual(target["display"], format_display(97.5, "CNY_per_share", 2))
        self.assertEqual(target["display"], "¥97.50")
        self.assertIs(target["is_illustrative"], True)
        self.assertIn("rating", target)
        self.assertIsNone(target["rating"])
        self.assertTrue(isinstance(target["method"], str) and target["method"].strip())
        self.assertTrue(len(target["assumption_ids"]) > 0)
        self.assertEqual(target["computed_by"], COMPUTED_BY)
        self.assertEqual(target["rounding"], {"mode": "half_up", "decimals": 2})
        summary = registry["target_price"]
        for key in ("figure_id", "value", "display", "rating", "is_illustrative"):
            self.assertEqual(summary[key], target[key])
        self.assertEqual(verify_registry(registry, _policy(), _assumptions()), [])

    # -- value / display / NaN tampering ----------------------------------

    def test_value_tamper(self):
        registry = _build_registry()
        fig = _find_figure(registry, "FIG-DCF-PER-SHARE")
        fig["value"] = fig["value"] + 0.01
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_VALUE_MISMATCH"])
        self.assertFinding(
            findings,
            "FIGURE_VALUE_MISMATCH",
            anchor="FIG-DCF-PER-SHARE",
            category="valuation",
            severity="BLOCKER",
        )

    def test_target_value_and_summary_tamper(self):
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["value"] = target["value"] + 1.0
        registry["target_price"]["value"] = registry["target_price"]["value"] + 1.0
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_VALUE_MISMATCH"])
        self.assertFinding(
            findings,
            "FIGURE_VALUE_MISMATCH",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            severity="BLOCKER",
        )
        # Summary drift alone is flagged against the target price figure.
        registry = _build_registry()
        registry["target_price"]["value"] = 98.5
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_SUMMARY_MISMATCH"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_SUMMARY_MISMATCH",
            anchor="target_price",
            category="valuation",
        )

    def test_display_tamper(self):
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["display"] = "¥97.5"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(
            set(self.codes(findings)),
            {"FIGURE_DISPLAY_MISMATCH", "TARGET_PRICE_SUMMARY_MISMATCH"},
        )
        self.assertFinding(
            findings, "FIGURE_DISPLAY_MISMATCH", anchor="FIG-TARGET-PRICE"
        )
        self.assertFinding(
            findings, "TARGET_PRICE_SUMMARY_MISMATCH", anchor="target_price"
        )
        # Display drift on a non-target figure is isolated.
        registry = _build_registry()
        fig = _find_figure(registry, "FIG-REV-2025")
        fig["display"] = "1,234.6 百万元"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_DISPLAY_MISMATCH"])
        self.assertFinding(findings, "FIGURE_DISPLAY_MISMATCH", anchor="FIG-REV-2025")

    def test_nan_and_non_numeric_values_rejected(self):
        for bad_value in (float("nan"), float("inf"), float("-inf"), "148.18", True, None):
            registry = _build_registry()
            fig = _find_figure(registry, "FIG-DCF-PER-SHARE")
            fig["value"] = bad_value
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(bad_value=bad_value):
                self.assertEqual(self.codes(findings), ["FIGURE_VALUE_INVALID"])
                self.assertFinding(
                    findings, "FIGURE_VALUE_INVALID", anchor="FIG-DCF-PER-SHARE"
                )

    def test_nan_in_formula_inputs_gives_recompute_failure(self):
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["inputs"]["scenario_values"]["base"] = float("nan")
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_RECOMPUTE_FAILED"])
        self.assertFinding(
            findings,
            "FIGURE_RECOMPUTE_FAILED",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            severity="BLOCKER",
        )

    # -- target price rules ------------------------------------------------

    def test_missing_target_price(self):
        # Target figure removed; the table reference is then unknown too.
        registry = _build_registry()
        registry["figures"] = [
            f for f in registry["figures"] if f["figure_id"] != "FIG-TARGET-PRICE"
        ]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(
            set(self.codes(findings)),
            {"TARGET_PRICE_FIGURE_MISSING", "TABLE_UNKNOWN_FIGURE"},
        )
        self.assertFinding(
            findings,
            "TARGET_PRICE_FIGURE_MISSING",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            severity="BLOCKER",
        )
        self.assertFinding(
            findings, "TABLE_UNKNOWN_FIGURE", anchor="TBL-01", contains="FIG-TARGET-PRICE"
        )

        # Registry target_price summary removed alone.
        registry = _build_registry()
        del registry["target_price"]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_MISSING"])
        self.assertFinding(
            findings, "TARGET_PRICE_MISSING", anchor="target_price", category="valuation"
        )

        # Target figure and summary both removed (tables cleared to isolate).
        registry = _build_registry()
        registry["figures"] = [
            f for f in registry["figures"] if f["figure_id"] != "FIG-TARGET-PRICE"
        ]
        del registry["target_price"]
        registry.pop("tables")
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(
            set(self.codes(findings)),
            {"TARGET_PRICE_FIGURE_MISSING", "TARGET_PRICE_MISSING"},
        )

    def test_target_rating_not_null_or_missing(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-TARGET-PRICE")["rating"] = "buy"
        registry["target_price"]["rating"] = "buy"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_RATING_NOT_NULL"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_RATING_NOT_NULL",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            severity="BLOCKER",
        )
        # Missing rating key on the figure also fails.
        registry = _build_registry()
        del _find_figure(registry, "FIG-TARGET-PRICE")["rating"]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertFinding(
            findings, "TARGET_PRICE_RATING_NOT_NULL", anchor="FIG-TARGET-PRICE"
        )
        self.assertFinding(
            findings, "TARGET_PRICE_SUMMARY_MISMATCH", anchor="target_price"
        )

    def test_target_is_illustrative_rules(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-TARGET-PRICE")["is_illustrative"] = False
        registry["target_price"]["is_illustrative"] = False
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_NOT_ILLUSTRATIVE"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_NOT_ILLUSTRATIVE",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            severity="BLOCKER",
        )
        # Missing flag also fails (and the summary key is missing on the figure).
        registry = _build_registry()
        del _find_figure(registry, "FIG-TARGET-PRICE")["is_illustrative"]
        registry["target_price"]["is_illustrative"] = False
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(
            set(self.codes(findings)),
            {"TARGET_PRICE_NOT_ILLUSTRATIVE", "TARGET_PRICE_SUMMARY_MISMATCH"},
        )
        self.assertFinding(
            findings, "TARGET_PRICE_NOT_ILLUSTRATIVE", anchor="FIG-TARGET-PRICE"
        )
        # Summary drift alone: the figure stays valid, the summary is flagged.
        registry = _build_registry()
        registry["target_price"]["is_illustrative"] = False
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_SUMMARY_MISMATCH"])
        self.assertFinding(
            findings, "TARGET_PRICE_SUMMARY_MISMATCH", anchor="target_price"
        )

    def test_target_formula_method_and_assumption_ids(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-TARGET-PRICE")["formula_id"] = "dcf_per_share"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertFinding(
            findings, "TARGET_PRICE_FORMULA_INVALID", anchor="FIG-TARGET-PRICE"
        )
        self.assertFinding(
            findings, "FIGURE_RECOMPUTE_FAILED", anchor="FIG-TARGET-PRICE"
        )

        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["method"] = "   "
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_METHOD_MISSING"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_METHOD_MISSING",
            anchor="FIG-TARGET-PRICE",
            severity="MAJOR",
        )

        registry = _build_registry()
        _find_figure(registry, "FIG-TARGET-PRICE")["assumption_ids"] = []
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_ASSUMPTIONS_MISSING"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_ASSUMPTIONS_MISSING",
            anchor="FIG-TARGET-PRICE",
            category="assumption",
            severity="BLOCKER",
        )

    def test_target_summary_other_mismatches(self):
        cases = [
            ("figure_id", "FIG-OTHER"),
            ("display", "¥98.00"),
            ("rating", "buy"),
        ]
        for key, value in cases:
            registry = _build_registry()
            registry["target_price"][key] = value
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(key=key):
                self.assertEqual(self.codes(findings), ["TARGET_PRICE_SUMMARY_MISMATCH"])
                self.assertFinding(
                    findings, "TARGET_PRICE_SUMMARY_MISMATCH", anchor="target_price"
                )
        registry = _build_registry()
        del registry["target_price"]["display"]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_SUMMARY_MISMATCH"])
        self.assertFinding(findings, "TARGET_PRICE_SUMMARY_MISMATCH", anchor="target_price")

    def test_target_scenario_order_and_weight_errors(self):
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["inputs"]["scenario_values"]["bear"] = 110.0
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_RECOMPUTE_FAILED"])
        self.assertFinding(
            findings,
            "FIGURE_RECOMPUTE_FAILED",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            contains="bear <= base <= bull",
        )

        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["inputs"]["weights"] = {"bear": 0.2, "base": 0.5, "bull": 0.2}
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_RECOMPUTE_FAILED"])
        self.assertFinding(
            findings,
            "FIGURE_RECOMPUTE_FAILED",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
            contains="sum to 1",
        )

        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        target["inputs"]["weights"] = {"bear": -0.25, "base": 0.75, "bull": 0.5}
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_RECOMPUTE_FAILED"])
        self.assertFinding(
            findings,
            "FIGURE_RECOMPUTE_FAILED",
            anchor="FIG-TARGET-PRICE",
            contains="non-negative",
        )

    # -- assumptions -------------------------------------------------------

    def test_unknown_assumption_id(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-TARGET-PRICE")["assumption_ids"] = [
            "ASM-01",
            "ASM-99",
        ]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_ASSUMPTION_UNKNOWN"])
        self.assertFinding(
            findings,
            "FIGURE_ASSUMPTION_UNKNOWN",
            anchor="FIG-TARGET-PRICE",
            category="assumption",
            severity="BLOCKER",
            contains="ASM-99",
        )

    def test_assumption_not_estimate(self):
        registry = _build_registry()
        assumptions = _assumptions()
        assumptions[1]["is_estimate"] = False  # ASM-02
        findings = verify_registry(registry, _policy(), assumptions)
        non_target = [f for f in findings if f["code"] == "FIGURE_ASSUMPTION_NOT_ESTIMATE"]
        self.assertTrue(non_target)
        self.assertFindingsShape(findings)
        self.assertTrue(all(f["category"] == "assumption" for f in non_target))
        self.assertTrue(all(f["severity"] == "MAJOR" for f in non_target))
        anchors = {f["location"]["anchor"] for f in non_target}
        self.assertIn("FIG-TARGET-PRICE", anchors)
        self.assertIn("FIG-DCF-PER-SHARE", anchors)
        self.assertFinding(
            findings,
            "FIGURE_ASSUMPTION_NOT_ESTIMATE",
            anchor="FIG-TARGET-PRICE",
            contains="ASM-02",
        )
        # Only figures referencing ASM-02 are flagged (5 DCF figures + target).
        self.assertEqual(len(non_target), 6)
        self.assertTrue(all(f["code"] == "FIGURE_ASSUMPTION_NOT_ESTIMATE" for f in findings))

    def test_assumption_ids_format_validation(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-REV-2025")["assumption_ids"] = ["ASM-1"]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_ASSUMPTION_IDS_INVALID"])
        self.assertFinding(
            findings,
            "FIGURE_ASSUMPTION_IDS_INVALID",
            anchor="FIG-REV-2025",
            category="assumption",
        )
        registry = _build_registry()
        _find_figure(registry, "FIG-REV-2025")["assumption_ids"] = "ASM-01"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_ASSUMPTION_IDS_INVALID"])

    def test_invalid_assumptions_parameter(self):
        registry = _build_registry()
        findings = verify_registry(registry, _policy(), {"assumption_id": "ASM-01"})
        self.assertEqual(self.codes(findings), ["ASSUMPTIONS_INVALID"])
        self.assertFinding(findings, "ASSUMPTIONS_INVALID", anchor="assumptions")
        registry = _build_registry()
        findings = verify_registry(registry, _policy(), "bad")
        self.assertEqual(self.codes(findings), ["ASSUMPTIONS_INVALID"])
        registry = _build_registry()
        duplicate = _assumptions() + [
            {
                "assumption_id": "ASM-01",
                "text": "Duplicate synthetic assumption",
                "basis": "synthetic test fixture",
                "is_estimate": True,
            }
        ]
        findings = verify_registry(registry, _policy(), duplicate)
        self.assertEqual(self.codes(findings), ["ASSUMPTIONS_INVALID"])
        self.assertFinding(findings, "ASSUMPTIONS_INVALID", anchor="assumptions")

    # -- figure schema / duplicates ---------------------------------------

    def test_duplicate_figure_ids(self):
        registry = _build_registry()
        original = _find_figure(registry, "FIG-REV-2025")
        registry["figures"].append(copy.deepcopy(original))
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_ID_DUPLICATE"])
        self.assertFinding(
            findings,
            "FIGURE_ID_DUPLICATE",
            anchor="FIG-REV-2025",
            category="numeric",
            severity="BLOCKER",
        )
        registry = _build_registry()
        target = _find_figure(registry, "FIG-TARGET-PRICE")
        registry["figures"].append(copy.deepcopy(target))
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TARGET_PRICE_FIGURE_DUPLICATE"])
        self.assertFinding(
            findings,
            "TARGET_PRICE_FIGURE_DUPLICATE",
            anchor="FIG-TARGET-PRICE",
            category="valuation",
        )

    def test_figure_entry_schema_tamper(self):
        registry = _build_registry()
        registry["figures"].append("not-a-figure")
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_NOT_MAPPING"])
        self.assertFinding(
            findings, "FIGURE_NOT_MAPPING", anchor="figures[11]", category="numeric"
        )

        for field in ("metric", "value", "display", "period", "formula", "computed_by", "rounding", "assumption_ids"):
            registry = _build_registry()
            del _find_figure(registry, "FIG-REV-2025")[field]
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(missing_field=field):
                self.assertEqual(self.codes(findings), ["FIGURE_FIELD_MISSING"])
                self.assertFinding(
                    findings,
                    "FIGURE_FIELD_MISSING",
                    anchor="FIG-REV-2025",
                    contains=field,
                )

        schema_cases = [
            ("metric", "", "FIGURE_FIELD_INVALID", "numeric"),
            ("metric", "   ", "FIGURE_FIELD_INVALID", "numeric"),
            ("metric", 7, "FIGURE_FIELD_INVALID", "numeric"),
            ("period", "", "FIGURE_FIELD_INVALID", "numeric"),
            ("formula", None, "FIGURE_FIELD_INVALID", "numeric"),
            ("inputs", [("raw_value", 1234.5)], "FIGURE_FIELD_INVALID", "numeric"),
            ("computed_by", "manual", "FIGURE_COMPUTED_BY_INVALID", "numeric"),
            ("unit", "USD", "FIGURE_UNIT_INVALID", "numeric"),
            ("rounding", {"mode": "bankers", "decimals": 1}, "FIGURE_ROUNDING_INVALID", "numeric"),
            ("rounding", {"mode": "half_up", "decimals": 7}, "FIGURE_ROUNDING_INVALID", "numeric"),
            ("rounding", {"mode": "half_up", "decimals": True}, "FIGURE_ROUNDING_INVALID", "numeric"),
            ("rounding", "half_up", "FIGURE_ROUNDING_INVALID", "numeric"),
            ("formula_id", "magic_formula", "FIGURE_FORMULA_UNKNOWN", "numeric"),
            ("formula_id", 123, "FIGURE_FORMULA_UNKNOWN", "numeric"),
            ("assumption_ids", "ASM-01", "FIGURE_ASSUMPTION_IDS_INVALID", "assumption"),
        ]
        for field, bad_value, expected_code, expected_category in schema_cases:
            registry = _build_registry()
            _find_figure(registry, "FIG-REV-2025")[field] = bad_value
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(field=field, bad_value=bad_value):
                self.assertFindingsShape(findings)
                self.assertFinding(
                    findings,
                    expected_code,
                    anchor="FIG-REV-2025",
                    category=expected_category,
                )

    def test_invalid_figure_id_schema(self):
        registry = _build_registry()
        _find_figure(registry, "FIG-REV-2025")["figure_id"] = "fig-bad"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_ID_INVALID"])
        self.assertFinding(findings, "FIGURE_ID_INVALID", anchor="fig-bad")

    def test_dcf_wacc_le_growth_finding(self):
        registry = _build_registry()
        fig = _find_figure(registry, "FIG-DCF-PER-SHARE")
        fig["inputs"]["wacc"] = fig["inputs"]["terminal_growth"]  # 0.02 == 0.02
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_RECOMPUTE_FAILED"])
        self.assertFinding(
            findings,
            "FIGURE_RECOMPUTE_FAILED",
            anchor="FIG-DCF-PER-SHARE",
            category="valuation",
            severity="BLOCKER",
            contains="WACC > g",
        )

    # -- registry metadata -------------------------------------------------

    def test_registry_metadata_tamper(self):
        cases = [
            ("as_of", "", "AS_OF_INVALID", "as_of"),
            ("as_of", None, "AS_OF_INVALID", "as_of"),
            ("as_of", 20260930, "AS_OF_INVALID", "as_of"),
            ("currency", "USD", "CURRENCY_INVALID", "currency"),
            ("currency", None, "CURRENCY_INVALID", "currency"),
            ("units", "", "UNITS_INVALID", "units"),
            ("units", None, "UNITS_INVALID", "units"),
            ("figures", [], "FIGURES_EMPTY", "figures"),
            ("figures", {}, "FIGURES_INVALID", "figures"),
            ("figures", None, "FIGURES_INVALID", "figures"),
            ("assumptions", None, "ASSUMPTIONS_INVALID", "assumptions"),
            ("assumptions", "not-a-list", "ASSUMPTIONS_INVALID", "assumptions"),
            ("target_price", "not-an-object", "TARGET_PRICE_MISSING", "target_price"),
            ("target_price", None, "TARGET_PRICE_MISSING", "target_price"),
        ]
        for field, bad_value, expected_code, expected_anchor in cases:
            registry = _build_registry()
            registry[field] = bad_value
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(field=field, bad_value=bad_value):
                self.assertFindingsShape(findings)
                self.assertFinding(
                    findings, expected_code, anchor=expected_anchor
                )

    def test_non_mapping_registry_is_a_finding(self):
        for bad in (None, [], "registry", 42, ("figures",)):
            findings = verify_registry(bad, _policy(), _assumptions())
            with self.subTest(bad=bad):
                self.assertEqual(self.codes(findings), ["REGISTRY_NOT_MAPPING"])
                self.assertFinding(
                    findings, "REGISTRY_NOT_MAPPING", anchor="registry", severity="BLOCKER"
                )

    # -- policy ------------------------------------------------------------

    def test_policy_flags(self):
        registry = _build_registry()
        policy = _policy()
        policy["allow_rating"] = True
        findings = verify_registry(registry, policy, _assumptions())
        self.assertEqual(self.codes(findings), ["POLICY_ALLOW_RATING"])
        self.assertFinding(
            findings,
            "POLICY_ALLOW_RATING",
            anchor="policy.allow_rating",
            category="valuation",
        )

        registry = _build_registry()
        policy = _policy()
        policy["allow_target_price"] = False
        findings = verify_registry(registry, policy, _assumptions())
        self.assertEqual(self.codes(findings), ["POLICY_TARGET_PRICE_DISALLOWED"])
        self.assertFinding(
            findings,
            "POLICY_TARGET_PRICE_DISALLOWED",
            anchor="policy.allow_target_price",
            category="valuation",
        )

    def test_policy_tolerance(self):
        registry = _build_registry()
        fig = _find_figure(registry, "FIG-DCF-PER-SHARE")
        fig["value"] = fig["value"] + 0.001  # 148.181818... rounds to 148.18 expected
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["FIGURE_VALUE_MISMATCH"])
        tolerant = {"numeric_tolerance_abs": 0.01, "allow_rating": False, "allow_target_price": True}
        self.assertEqual(verify_registry(registry, tolerant, _assumptions()), [])

        for bad_tolerance in (-0.01, float("nan"), float("inf"), "0", True, None):
            registry = _build_registry()
            policy = _policy()
            policy["numeric_tolerance_abs"] = bad_tolerance
            findings = verify_registry(registry, policy, _assumptions())
            with self.subTest(bad_tolerance=bad_tolerance):
                self.assertEqual(self.codes(findings), ["POLICY_INVALID"])
                self.assertFinding(
                    findings,
                    "POLICY_INVALID",
                    anchor="policy.numeric_tolerance_abs",
                )
        registry = _build_registry()
        findings = verify_registry(registry, "policy", _assumptions())
        self.assertEqual(self.codes(findings), ["POLICY_INVALID"])
        self.assertFinding(findings, "POLICY_INVALID", anchor="policy")

    # -- tables ------------------------------------------------------------

    def test_tables_structure_tamper(self):
        registry = _build_registry()
        registry["tables"] = {"table_id": "TBL-01"}
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TABLES_INVALID"])
        self.assertFinding(findings, "TABLES_INVALID", anchor="tables")

        registry = _build_registry()
        registry["tables"].append("not-a-table")
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TABLE_INVALID"])
        self.assertFinding(findings, "TABLE_INVALID", anchor="tables[1]")

        registry = _build_registry()
        registry["tables"][0]["title"] = 123
        registry["tables"][0]["columns"] = ["Item", 5]
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TABLE_INVALID"])
        self.assertFinding(findings, "TABLE_INVALID", anchor="TBL-01")

        registry = _build_registry()
        registry["tables"][0]["rows"][0] = "FIG-DCF-PER-SHARE"
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TABLE_INVALID"])
        self.assertFinding(findings, "TABLE_INVALID", anchor="TBL-01")

        registry = _build_registry()
        registry["tables"][0]["rows"][0].append(None)
        findings = verify_registry(registry, _policy(), _assumptions())
        self.assertEqual(self.codes(findings), ["TABLE_INVALID"])
        self.assertFinding(findings, "TABLE_INVALID", anchor="TBL-01")

    def test_tables_raw_numeric_cells(self):
        for cell in ("12.3", "12.3%", "-4.5%", "1,234.50", "¥1,234.50", "0.15x", "100", "12.3 百万元", "(1.2)"):
            registry = _build_registry()
            registry["tables"][0]["rows"].append(["Raw number", cell])
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(cell=cell):
                self.assertEqual(self.codes(findings), ["TABLE_RAW_NUMERIC"])
                self.assertFinding(
                    findings,
                    "TABLE_RAW_NUMERIC",
                    anchor="TBL-01",
                    category="numeric",
                    severity="BLOCKER",
                    contains=repr(cell),
                )
        for cell in (123, 12.5, 0):
            registry = _build_registry()
            registry["tables"][0]["rows"].append(["Raw number", cell])
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(cell=cell):
                self.assertEqual(self.codes(findings), ["TABLE_RAW_NUMERIC"])
                self.assertFinding(findings, "TABLE_RAW_NUMERIC", anchor="TBL-01")

    def test_tables_unknown_figure_reference(self):
        for cell in ("FIG-NOPE-1", "See FIG-NOPE-1 for detail"):
            registry = _build_registry()
            registry["tables"][0]["rows"].append(["Unknown", cell])
            findings = verify_registry(registry, _policy(), _assumptions())
            with self.subTest(cell=cell):
                self.assertEqual(self.codes(findings), ["TABLE_UNKNOWN_FIGURE"])
                self.assertFinding(
                    findings,
                    "TABLE_UNKNOWN_FIGURE",
                    anchor="TBL-01",
                    contains="FIG-NOPE-1",
                )

    def test_tables_plain_text_cells_allowed(self):
        registry = _build_registry()
        for label, cell in (
            ("Period label", "FY2026E"),
            ("Date label", "2026-09-30"),
            ("Ticker label", "688795.SH"),
            ("Source label", "SRC-Q1-2026-01"),
            ("Quarter label", "2026Q3"),
            ("Not applicable", "n/a"),
            ("Dash", "—"),
            ("Known figure", "FIG-REV-2025"),
            ("Figure in text", "See FIG-REV-2025 (reported revenue)"),
        ):
            registry["tables"][0]["rows"].append([label, cell])
        self.assertEqual(verify_registry(registry, _policy(), _assumptions()), [])
        # Tables are optional.
        registry = _build_registry()
        del registry["tables"]
        self.assertEqual(verify_registry(registry, _policy(), _assumptions()), [])

    # -- robustness --------------------------------------------------------

    def test_corrupt_structures_never_raise(self):
        junk_registries = [
            {"figures": "nope", "target_price": [], "assumptions": {}, "as_of": 5, "currency": 1, "units": 2, "tables": "bad"},
            {"figures": [None, 1, "x", []], "target_price": None, "assumptions": None, "tables": [None, 3]},
            {"figures": [{"figure_id": "FIG-X"}], "target_price": {}, "assumptions": []},
            {"figures": [{"figure_id": "FIG-X", "value": float("nan"), "inputs": {"raw_value": float("inf")}, "formula_id": "reported", "rounding": {"mode": "half_up", "decimals": 2}}]},
        ]
        for registry in junk_registries:
            with self.subTest(registry=registry):
                findings = verify_registry(registry, _policy(), _assumptions())
                self.assertTrue(findings)
                self.assertFindingsShape(findings)
        junk = {"figures": [{"figure_id": "FIG-X", "metric": "m", "value": float("nan"), "display": "¥1.00", "unit": "CNY", "period": "FY2025", "formula": "f", "formula_id": "reported", "inputs": {"raw_value": 1.0}, "computed_by": COMPUTED_BY, "rounding": {"mode": "half_up", "decimals": 2}, "assumption_ids": []}], "target_price": {}, "assumptions": [], "as_of": "2026-09-30", "currency": "CNY", "units": "u"}
        findings = verify_registry(junk)
        self.assertEqual(
            set(self.codes(findings)),
            {"FIGURE_VALUE_INVALID", "TARGET_PRICE_FIGURE_MISSING"},
        )
        self.assertFindingsShape(findings)


if __name__ == "__main__":
    unittest.main()
