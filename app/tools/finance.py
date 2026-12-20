"""Deterministic finance calculations for iAnal / evident-research.

Every numeric value that appears in a delivered report or in the figure
registry must be produced by this module.  The module is pure standard
library (``copy``, ``decimal``, ``math``, ``re``), performs no I/O and never
calls an LLM.

Public API
----------
Constants: ``COMPUTED_BY``, ``ALLOWED_UNITS``, ``FORMULA_IDS``.
Functions: ``round_half_up``, ``format_display``, ``evaluate_formula``,
``dcf_value``, ``sensitivity_grid``, ``comps_stats``, ``make_figure`` and
``verify_registry``.

Rounding policy is ``ROUND_HALF_UP`` on ``Decimal(str(value))`` with 0..6
decimals (default 2).  Display strings are produced only by
``format_display`` so the Chinese and English memos render identical values
from the same registry.

``verify_registry`` performs an independent recomputation of every figure
(with zero tolerance by default) and returns a list of finding dicts shaped
like Reviewer findings (``code``, ``severity``, ``category``, ``location``,
``observation``, ``required_fix``, ``acceptance_check``).  It never raises
for malformed registry content.  Finding codes currently emitted:

Registry / policy (all BLOCKER)
    ``REGISTRY_NOT_MAPPING``, ``FIGURES_INVALID``, ``FIGURES_EMPTY``,
    ``TARGET_PRICE_MISSING``, ``AS_OF_INVALID``, ``CURRENCY_INVALID``,
    ``UNITS_INVALID``, ``ASSUMPTIONS_INVALID``, ``POLICY_INVALID``,
    ``POLICY_ALLOW_RATING``, ``POLICY_TARGET_PRICE_DISALLOWED``,
    ``VERIFY_INTERNAL_ERROR``.
Figures
    ``FIGURE_NOT_MAPPING``, ``FIGURE_FIELD_MISSING``, ``FIGURE_ID_INVALID``,
    ``FIGURE_ID_DUPLICATE``, ``FIGURE_FIELD_INVALID``,
    ``FIGURE_FORMULA_UNKNOWN``, ``FIGURE_UNIT_INVALID``,
    ``FIGURE_COMPUTED_BY_INVALID``, ``FIGURE_ROUNDING_INVALID``,
    ``FIGURE_VALUE_INVALID``, ``FIGURE_ASSUMPTION_IDS_INVALID``,
    ``FIGURE_RECOMPUTE_FAILED``, ``FIGURE_VALUE_MISMATCH``,
    ``FIGURE_DISPLAY_MISMATCH``, ``FIGURE_ASSUMPTION_UNKNOWN``,
    ``FIGURE_ASSUMPTION_NOT_ESTIMATE`` (MAJOR; all other figure findings
    are BLOCKER except where noted in the code).
Target price (category ``valuation`` unless noted)
    ``TARGET_PRICE_FIGURE_MISSING``, ``TARGET_PRICE_FIGURE_DUPLICATE``,
    ``TARGET_PRICE_FORMULA_INVALID``, ``TARGET_PRICE_NOT_ILLUSTRATIVE``,
    ``TARGET_PRICE_RATING_NOT_NULL``, ``TARGET_PRICE_METHOD_MISSING``
    (MAJOR), ``TARGET_PRICE_ASSUMPTIONS_MISSING`` (category ``assumption``),
    ``TARGET_PRICE_SUMMARY_MISMATCH``.
Tables
    ``TABLES_INVALID``, ``TABLE_INVALID``, ``TABLE_UNKNOWN_FIGURE``,
    ``TABLE_RAW_NUMERIC``.
"""

from __future__ import annotations

import copy
import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

#: Identifier recorded on every figure produced by this module.
COMPUTED_BY = "app.tools.finance"

#: Unit codes accepted by ``format_display`` / ``make_figure`` / registry.
ALLOWED_UNITS = ("CNY", "CNY_m", "CNY_per_share", "x", "%", "ratio", "shares")

#: Every supported ``formula_id`` (order is the documented API order).
FORMULA_IDS = (
    "reported",
    "ratio",
    "growth_pct",
    "difference",
    "sum",
    "weighted_average",
    "comps_mean",
    "comps_median",
    "comps_implied_per_share",
    "dcf_pv_fcf",
    "dcf_pv_terminal",
    "dcf_enterprise_value",
    "dcf_equity_value",
    "dcf_per_share",
    "sensitivity_per_share",
    "target_price",
)

__all__ = [
    "COMPUTED_BY",
    "ALLOWED_UNITS",
    "FORMULA_IDS",
    "round_half_up",
    "format_display",
    "evaluate_formula",
    "dcf_value",
    "sensitivity_grid",
    "comps_stats",
    "make_figure",
    "verify_registry",
]

# ---------------------------------------------------------------------------
# Private constants
# ---------------------------------------------------------------------------

_TARGET_PRICE_FIGURE_ID = "FIG-TARGET-PRICE"
_TARGET_PRICE_SCENARIO_KEYS = ("bear", "base", "bull")
_WEIGHT_SUM_TOL = 1e-9
_DECIMALS_MIN = 0
_DECIMALS_MAX = 6

_DCF_FORMULA_RESULT_KEYS = {
    "dcf_pv_fcf": "pv_fcf",
    "dcf_pv_terminal": "pv_terminal",
    "dcf_enterprise_value": "enterprise_value",
    "dcf_equity_value": "equity_value",
    "dcf_per_share": "value_per_share",
    "sensitivity_per_share": "value_per_share",
}
_DCF_REQUIRED_INPUTS = ("fcf_forecast", "wacc", "terminal_growth", "net_cash", "shares")

_FORMULA_ID_SET = frozenset(FORMULA_IDS)
_VALUATION_FORMULAS = frozenset(
    {
        "comps_mean",
        "comps_median",
        "comps_implied_per_share",
        "dcf_pv_fcf",
        "dcf_pv_terminal",
        "dcf_enterprise_value",
        "dcf_equity_value",
        "dcf_per_share",
        "sensitivity_per_share",
        "target_price",
    }
)

_FIGURE_ID_PATTERN = r"^FIG-[A-Z0-9]+(?:-[A-Z0-9]+)*$"
_FIGURE_ID_RE = re.compile(_FIGURE_ID_PATTERN)
_ASSUMPTION_ID_PATTERN = r"^ASM-\d{2}$"
_ASSUMPTION_ID_RE = re.compile(_ASSUMPTION_ID_PATTERN)
_FIG_REF_RE = re.compile(r"FIG-[A-Z0-9]+(?:-[A-Z0-9]+)*")

# A cell that is essentially just a formatted number: optional currency or
# CNY/RMB marker, optional sign, thousands separators, decimals, optional
# percent/x/Chinese unit suffix, or accounting parentheses.  Plain text such
# as "FY2025", "2026Q3", "688795.SH", "2026-09-30" or "SRC-Q1-2026-01" does
# NOT match because it is not a full numeric expression.
_RAW_NUMERIC_CELL_RE = re.compile(
    r"^\s*"
    r"(?:[-+−]?\s*)?"
    r"(?:(?:CNY|RMB|人民币)\s*)?"
    r"(?:[¥￥$]\s*)?"
    r"(?:[-+−]?\s*)?"
    r"(?:\(\s*)?"
    r"(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
    r"(?:\s*\))?"
    r"\s*"
    r"(?:%|％|x|X|倍|股|元|万元|百万元|亿元)?"
    r"\s*$"
)

_REQUIRED_FIGURE_KEYS = (
    "figure_id",
    "metric",
    "value",
    "display",
    "unit",
    "period",
    "formula",
    "formula_id",
    "inputs",
    "computed_by",
    "rounding",
    "assumption_ids",
)
_RESERVED_FIGURE_KEYS = frozenset(_REQUIRED_FIGURE_KEYS)

_FINDING_ARTIFACT = "model/outputs.json"


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------


def _validate_decimals(decimals, name: str = "decimals") -> int:
    if isinstance(decimals, bool) or not isinstance(decimals, int):
        raise ValueError(f"{name} must be an integer between 0 and 6, got {decimals!r}")
    if decimals < _DECIMALS_MIN or decimals > _DECIMALS_MAX:
        raise ValueError(
            f"{name} must be between {_DECIMALS_MIN} and {_DECIMALS_MAX}, got {decimals}"
        )
    return decimals


def _to_decimal(value, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    try:
        dec_value = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}") from exc
    if not dec_value.is_finite():
        raise ValueError(f"{name} must be finite, got {value!r}")
    return dec_value


def _to_finite_float(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return number


def _number_list(value, name: str, *, positive: bool = False) -> list[float]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{name} must be a list of numbers, got {type(value).__name__}")
    if not value:
        raise ValueError(f"{name} must be a non-empty list of numbers")
    numbers: list[float] = []
    for idx, item in enumerate(value):
        number = _to_finite_float(item, f"{name}[{idx}]")
        if positive and number <= 0:
            raise ValueError(f"{name}[{idx}] must be > 0, got {item!r}")
        numbers.append(number)
    return numbers


# ---------------------------------------------------------------------------
# 1-2. Rounding and display
# ---------------------------------------------------------------------------


def round_half_up(value: float, decimals: int) -> float:
    """Round ``value`` half-up using ``Decimal(str(value))``.

    ``decimals`` must be an int in 0..6 (bool rejected).  Booleans, NaN,
    +/-infinity and non-numeric values raise ``ValueError``.  Negative zero
    results are normalised to ``0.0`` so displays never show ``-0.00``.
    """
    _validate_decimals(decimals)
    dec_value = _to_decimal(value, "value")
    quantum = Decimal(1).scaleb(-decimals)
    try:
        with localcontext() as ctx:
            ctx.prec = max(28, abs(dec_value.adjusted()) + decimals + 5) if dec_value != 0 else 28
            quantized = dec_value.quantize(quantum, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError(f"value {value!r} cannot be rounded to {decimals} decimals") from exc
    if quantized == 0:
        return 0.0
    return float(quantized)


def format_display(value: float, unit: str, decimals: int) -> str:
    """Render a rounded number with the canonical unit prefix/suffix.

    ``CNY`` and ``CNY_per_share`` use the ``¥`` prefix (negative values render
    like ``¥-1,234.50``); ``CNY_m`` appends `` 百万元``; ``%``, ``x``,
    ``ratio`` and ``shares`` render as ``12.34%``, ``12.3x``, ``0.123`` and
    ``1,000,000 股``.
    """
    _validate_decimals(decimals)
    if not isinstance(unit, str) or unit not in ALLOWED_UNITS:
        raise ValueError(f"unit must be one of {ALLOWED_UNITS}, got {unit!r}")
    number = _to_finite_float(value, "value")
    if unit in ("CNY", "CNY_per_share"):
        return f"¥{number:,.{decimals}f}"
    if unit == "CNY_m":
        return f"{number:,.{decimals}f} 百万元"
    if unit == "%":
        return f"{number:,.{decimals}f}%"
    if unit == "x":
        return f"{number:,.{decimals}f}x"
    if unit == "ratio":
        return f"{number:,.{decimals}f}"
    # Only "shares" remains (guarded by ALLOWED_UNITS above).
    return f"{number:,.{decimals}f} 股"


# ---------------------------------------------------------------------------
# 3. Formula evaluation
# ---------------------------------------------------------------------------


def _require_input(inputs: dict, key: str, formula_id: str):
    if key not in inputs:
        raise ValueError(f"{formula_id}: missing required input '{key}'")
    return inputs[key]


def _number_input(inputs: dict, key: str, formula_id: str) -> float:
    return _to_finite_float(_require_input(inputs, key, formula_id), f"{formula_id}.{key}")


def _positive_input(inputs: dict, key: str, formula_id: str) -> float:
    number = _number_input(inputs, key, formula_id)
    if number <= 0:
        raise ValueError(f"{formula_id}.{key} must be > 0, got {number!r}")
    return number


def _optional_number_input(inputs: dict, key: str, default: float, formula_id: str) -> float:
    if key not in inputs:
        return float(default)
    return _to_finite_float(inputs[key], f"{formula_id}.{key}")


def _list_input(inputs: dict, key: str, formula_id: str, *, positive: bool = False) -> list[float]:
    raw = _require_input(inputs, key, formula_id)
    return _number_list(raw, f"{formula_id}.{key}", positive=positive)


def _median(numbers: list[float]) -> float:
    ordered = sorted(numbers)
    count = len(ordered)
    mid = count // 2
    if count % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _weighted_average(inputs: dict) -> float:
    formula_id = "weighted_average"
    raw_values = _require_input(inputs, "values", formula_id)
    raw_weights = _require_input(inputs, "weights", formula_id)
    if not isinstance(raw_values, dict):
        raise ValueError(f"{formula_id}: values must be an object mapping keys to numbers")
    if not isinstance(raw_weights, dict):
        raise ValueError(f"{formula_id}: weights must be an object mapping keys to numbers")
    if not raw_values:
        raise ValueError(f"{formula_id}: values must be non-empty")
    if set(raw_values.keys()) != set(raw_weights.keys()):
        raise ValueError(f"{formula_id}: values and weights must have identical keys")
    values: dict = {}
    weights: dict = {}
    for key in raw_values:
        values[key] = _to_finite_float(raw_values[key], f"{formula_id}.values[{key!r}]")
        weights[key] = _to_finite_float(raw_weights[key], f"{formula_id}.weights[{key!r}]")
        if weights[key] < 0:
            raise ValueError(
                f"{formula_id}: weights[{key!r}] must be non-negative, got {weights[key]!r}"
            )
    total_weight = math.fsum(weights.values())
    if abs(total_weight - 1.0) > _WEIGHT_SUM_TOL:
        raise ValueError(
            f"{formula_id}: weights must sum to 1 within {_WEIGHT_SUM_TOL} "
            f"(sum={total_weight!r})"
        )
    return math.fsum(values[key] * weights[key] for key in values)


def _target_price(inputs: dict) -> float:
    formula_id = "target_price"
    scenarios = _require_input(inputs, "scenario_values", formula_id)
    weights = _require_input(inputs, "weights", formula_id)
    if not isinstance(scenarios, dict):
        raise ValueError(f"{formula_id}: scenario_values must be an object with bear/base/bull")
    if not isinstance(weights, dict):
        raise ValueError(f"{formula_id}: weights must be an object with bear/base/bull")
    required = set(_TARGET_PRICE_SCENARIO_KEYS)
    if set(scenarios.keys()) != set(weights.keys()):
        raise ValueError(f"{formula_id}: scenario_values and weights keys must match")
    if set(scenarios.keys()) != required:
        raise ValueError(
            f"{formula_id}: scenario_values and weights must contain exactly the keys "
            f"bear, base and bull, got {sorted(str(k) for k in scenarios.keys())}"
        )
    values = {
        key: _to_finite_float(scenarios[key], f"{formula_id}.scenario_values[{key}]")
        for key in _TARGET_PRICE_SCENARIO_KEYS
    }
    weight_values = {
        key: _to_finite_float(weights[key], f"{formula_id}.weights[{key}]")
        for key in _TARGET_PRICE_SCENARIO_KEYS
    }
    for key in _TARGET_PRICE_SCENARIO_KEYS:
        if weight_values[key] < 0:
            raise ValueError(
                f"{formula_id}: weights[{key}] must be non-negative, got {weight_values[key]!r}"
            )
    total_weight = math.fsum(weight_values.values())
    if abs(total_weight - 1.0) > _WEIGHT_SUM_TOL:
        raise ValueError(
            f"{formula_id}: weights must sum to 1 within {_WEIGHT_SUM_TOL} "
            f"(sum={total_weight!r})"
        )
    if not (values["bear"] <= values["base"] <= values["bull"]):
        raise ValueError(
            f"{formula_id}: scenario_values must satisfy bear <= base <= bull, got "
            f"bear={values['bear']!r}, base={values['base']!r}, bull={values['bull']!r}"
        )
    return math.fsum(values[key] * weight_values[key] for key in _TARGET_PRICE_SCENARIO_KEYS)


def _dcf_components(
    fcf_forecast, wacc, terminal_growth, net_cash, shares
) -> dict[str, float | list[float]]:
    """Validate DCF inputs and compute every raw DCF component once.

    Forecast years are discounted end-of-year with ``t = 1..N``; the
    terminal value is ``f_N * (1 + g) / (w - g)`` and is discounted by
    ``(1 + w) ** N``.  Requires non-empty finite forecast, ``wacc > 0``,
    ``terminal_growth > -1``, ``wacc > terminal_growth``, finite net cash
    and ``shares > 0``.
    """
    forecast = _number_list(fcf_forecast, "fcf_forecast")
    w = _to_finite_float(wacc, "wacc")
    g = _to_finite_float(terminal_growth, "terminal_growth")
    c = _to_finite_float(net_cash, "net_cash")
    s = _to_finite_float(shares, "shares")
    if w <= 0:
        raise ValueError(f"wacc must be > 0, got {w!r}")
    if g <= -1:
        raise ValueError(f"terminal_growth must be > -1, got {g!r}")
    if g >= w:
        raise ValueError(
            f"wacc must be greater than terminal_growth (WACC > g), "
            f"got wacc={w!r}, terminal_growth={g!r}"
        )
    if s <= 0:
        raise ValueError(f"shares must be > 0, got {s!r}")
    years = len(forecast)
    try:
        pv_fcf = math.fsum(f / (1.0 + w) ** t for t, f in enumerate(forecast, start=1))
        terminal_value = forecast[-1] * (1.0 + g) / (w - g)
        pv_terminal = terminal_value / (1.0 + w) ** years
        enterprise_value = pv_fcf + pv_terminal
        equity_value = enterprise_value + c
        value_per_share = equity_value / s
    except OverflowError as exc:
        raise ValueError("dcf computation overflowed for the supplied inputs") from exc
    components = {
        "fcf_forecast": forecast,
        "wacc": w,
        "terminal_growth": g,
        "net_cash": c,
        "shares": s,
        "pv_fcf": pv_fcf,
        "pv_terminal": pv_terminal,
        "terminal_value": terminal_value,
        "enterprise_value": enterprise_value,
        "equity_value": equity_value,
        "value_per_share": value_per_share,
    }
    for key in (
        "pv_fcf",
        "pv_terminal",
        "terminal_value",
        "enterprise_value",
        "equity_value",
        "value_per_share",
    ):
        if not math.isfinite(components[key]):
            raise ValueError(f"dcf result '{key}' is not finite")
    return components


def _dcf_input_components(formula_id: str, inputs: dict) -> dict:
    raw = {}
    for key in _DCF_REQUIRED_INPUTS:
        if key not in inputs:
            raise ValueError(f"{formula_id}: missing required input '{key}'")
        raw[key] = inputs[key]
    try:
        return _dcf_components(
            raw["fcf_forecast"],
            raw["wacc"],
            raw["terminal_growth"],
            raw["net_cash"],
            raw["shares"],
        )
    except ValueError as exc:
        raise ValueError(f"{formula_id}: {exc}") from exc


def evaluate_formula(formula_id: str, inputs: dict) -> float:
    """Evaluate a supported formula and return the RAW (unrounded) result.

    ``inputs`` must be a dict with the fields documented for each formula:

    - ``reported``: ``raw_value``
    - ``ratio``: ``numerator``, ``denominator`` (!= 0), optional ``scale`` (1)
    - ``growth_pct``: ``current``, ``prior`` (!= 0)
      -> ``(current - prior) / abs(prior) * 100``
    - ``difference``: ``a``, ``b``, optional ``scale`` (1) -> ``(a - b) * scale``
    - ``sum``: non-empty ``values`` list
    - ``weighted_average``: ``values`` and ``weights`` objects with identical
      non-empty keys; weights >= 0 and summing to 1 within 1e-9
    - ``comps_mean`` / ``comps_median``: non-empty positive ``multiples``
    - ``comps_implied_per_share``: ``multiple`` > 0, ``target_metric`` > 0,
      finite ``net_cash``, ``shares`` > 0 -> ``(multiple*target_metric + net_cash)/shares``
    - DCF formulas (``dcf_pv_fcf``, ``dcf_pv_terminal``,
      ``dcf_enterprise_value``, ``dcf_equity_value``, ``dcf_per_share`` and
      the alias ``sensitivity_per_share``): ``fcf_forecast``, ``wacc``,
      ``terminal_growth``, ``net_cash``, ``shares``
    - ``target_price``: ``scenario_values`` and ``weights`` objects with
      exactly ``bear``/``base``/``bull`` keys; weights >= 0 summing to 1
      within 1e-9; ``bear <= base <= bull``; result is the weighted average
      of the scenario values.

    Missing, non-finite (NaN/inf), boolean or otherwise invalid inputs raise
    ``ValueError`` with a message naming the formula and the offending field.
    """
    if not isinstance(formula_id, str) or formula_id not in _FORMULA_ID_SET:
        raise ValueError(
            f"unsupported formula_id {formula_id!r}; supported: {', '.join(FORMULA_IDS)}"
        )
    if not isinstance(inputs, dict):
        raise ValueError(f"{formula_id}: inputs must be a dict/object, got {type(inputs).__name__}")

    if formula_id == "reported":
        result = _number_input(inputs, "raw_value", formula_id)
    elif formula_id == "ratio":
        numerator = _number_input(inputs, "numerator", formula_id)
        denominator = _number_input(inputs, "denominator", formula_id)
        scale = _optional_number_input(inputs, "scale", 1.0, formula_id)
        if denominator == 0:
            raise ValueError(f"{formula_id}: denominator must not be 0")
        result = numerator / denominator * scale
    elif formula_id == "growth_pct":
        current = _number_input(inputs, "current", formula_id)
        prior = _number_input(inputs, "prior", formula_id)
        if prior == 0:
            raise ValueError(f"{formula_id}: prior must not be 0")
        result = (current - prior) / abs(prior) * 100.0
    elif formula_id == "difference":
        a = _number_input(inputs, "a", formula_id)
        b = _number_input(inputs, "b", formula_id)
        scale = _optional_number_input(inputs, "scale", 1.0, formula_id)
        result = (a - b) * scale
    elif formula_id == "sum":
        result = math.fsum(_list_input(inputs, "values", formula_id))
    elif formula_id == "weighted_average":
        result = _weighted_average(inputs)
    elif formula_id in ("comps_mean", "comps_median"):
        multiples = _list_input(inputs, "multiples", formula_id, positive=True)
        if formula_id == "comps_mean":
            result = math.fsum(multiples) / len(multiples)
        else:
            result = _median(multiples)
    elif formula_id == "comps_implied_per_share":
        multiple = _positive_input(inputs, "multiple", formula_id)
        target_metric = _positive_input(inputs, "target_metric", formula_id)
        net_cash = _number_input(inputs, "net_cash", formula_id)
        shares = _positive_input(inputs, "shares", formula_id)
        result = (multiple * target_metric + net_cash) / shares
    elif formula_id in _DCF_FORMULA_RESULT_KEYS:
        components = _dcf_input_components(formula_id, inputs)
        result = components[_DCF_FORMULA_RESULT_KEYS[formula_id]]
    elif formula_id == "target_price":
        result = _target_price(inputs)
    else:  # pragma: no cover - guarded by _FORMULA_ID_SET
        raise ValueError(
            f"unsupported formula_id {formula_id!r}; supported: {', '.join(FORMULA_IDS)}"
        )

    if not isinstance(result, float) or not math.isfinite(result):
        raise ValueError(f"{formula_id}: result is not a finite number")
    return result


# ---------------------------------------------------------------------------
# 4-6. DCF, sensitivity grid and comps statistics
# ---------------------------------------------------------------------------


def dcf_value(
    fcf_forecast,
    wacc,
    terminal_growth,
    net_cash=0.0,
    shares=1.0,
) -> dict:
    """Return raw (unrounded) DCF components plus an echo of the inputs.

    Keys: ``fcf_forecast``, ``wacc``, ``terminal_growth``, ``net_cash``,
    ``shares``, ``pv_fcf``, ``pv_terminal``, ``terminal_value``,
    ``enterprise_value``, ``equity_value`` and ``value_per_share``.
    Invalid inputs (empty/NaN forecast, ``wacc <= 0``, ``terminal_growth <= -1``,
    ``wacc <= terminal_growth``, ``shares <= 0``, non-finite net cash) raise
    ``ValueError``.
    """
    components = _dcf_components(fcf_forecast, wacc, terminal_growth, net_cash, shares)
    return {
        "fcf_forecast": components["fcf_forecast"],
        "wacc": components["wacc"],
        "terminal_growth": components["terminal_growth"],
        "net_cash": components["net_cash"],
        "shares": components["shares"],
        "pv_fcf": components["pv_fcf"],
        "pv_terminal": components["pv_terminal"],
        "terminal_value": components["terminal_value"],
        "enterprise_value": components["enterprise_value"],
        "equity_value": components["equity_value"],
        "value_per_share": components["value_per_share"],
    }


def sensitivity_grid(fcf_forecast, net_cash, shares, wacc_values, growth_values) -> dict:
    """Compute a WACC x terminal-growth grid of raw per-share DCF values.

    Returns ``{"wacc_values": [...], "growth_values": [...], "values": [[...]]}``
    where rows follow ``wacc_values`` and columns follow ``growth_values``.
    A cell is ``None`` when that pair cannot produce a valid DCF
    (``wacc <= 0``, ``terminal_growth <= -1`` or, in particular,
    ``wacc <= terminal_growth``).  The forecast must be valid, shares > 0,
    net cash finite, and both axis lists non-empty lists of finite numbers.
    """
    forecast = _number_list(fcf_forecast, "fcf_forecast")
    cash = _to_finite_float(net_cash, "net_cash")
    share_count = _to_finite_float(shares, "shares")
    if share_count <= 0:
        raise ValueError(f"shares must be > 0, got {share_count!r}")
    wacc_list = _number_list(wacc_values, "wacc_values")
    growth_list = _number_list(growth_values, "growth_values")
    rows: list[list[float | None]] = []
    for wacc in wacc_list:
        row: list[float | None] = []
        for growth in growth_list:
            if wacc <= 0 or growth <= -1 or wacc <= growth:
                row.append(None)
            else:
                components = _dcf_components(forecast, wacc, growth, cash, share_count)
                row.append(components["value_per_share"])
        rows.append(row)
    return {
        "wacc_values": list(wacc_list),
        "growth_values": list(growth_list),
        "values": rows,
    }


def comps_stats(multiples, target_metric=None, net_cash=0.0, shares=None) -> dict:
    """Return stats for positive comps multiples and optional implied values.

    Always returns ``mean``, ``median``, ``min``, ``max`` and ``count``.
    When ``target_metric`` is given, also ``implied_ev_by_mean`` and
    ``implied_ev_by_median`` (``multiple * target_metric``).  When ``shares``
    is given (it requires ``target_metric``), also ``implied_per_share_by_mean``
    and ``implied_per_share_by_median`` computed as
    ``(multiple * target_metric + net_cash) / shares``.  Multiples must be a
    non-empty list of positive finite numbers; ``target_metric`` and
    ``shares`` must be positive and finite; ``net_cash`` must be finite.
    """
    values = _number_list(multiples, "multiples", positive=True)
    cash = _to_finite_float(net_cash, "net_cash")
    metric: float | None = None
    if target_metric is not None:
        metric = _to_finite_float(target_metric, "target_metric")
        if metric <= 0:
            raise ValueError(f"target_metric must be > 0, got {metric!r}")
    share_count: float | None = None
    if shares is not None:
        if metric is None:
            raise ValueError("comps_stats: target_metric is required when shares is provided")
        share_count = _to_finite_float(shares, "shares")
        if share_count <= 0:
            raise ValueError(f"shares must be > 0, got {share_count!r}")

    ordered = sorted(values)
    count = len(ordered)
    mean_value = math.fsum(ordered) / count
    median_value = _median(ordered)
    minimum = ordered[0]
    maximum = ordered[-1]
    stats: dict = {
        "mean": mean_value,
        "median": float(median_value),
        "min": minimum,
        "max": maximum,
        "count": count,
    }
    if metric is not None:
        implied_by_mean = mean_value * metric
        implied_by_median = median_value * metric
        stats["implied_ev_by_mean"] = implied_by_mean
        stats["implied_ev_by_median"] = implied_by_median
        if share_count is not None:
            stats["implied_per_share_by_mean"] = (implied_by_mean + cash) / share_count
            stats["implied_per_share_by_median"] = (implied_by_median + cash) / share_count
    return stats


# ---------------------------------------------------------------------------
# 7. Figure construction
# ---------------------------------------------------------------------------


def make_figure(
    figure_id,
    metric,
    formula_id,
    inputs,
    unit,
    period,
    formula,
    decimals=2,
    assumption_ids=None,
    **extra,
) -> dict:
    """Build one figure registry entry from a deterministic formula result.

    Validates ``figure_id`` against ``^FIG-[A-Z0-9]+(?:-[A-Z0-9]+)*$``, the
    unit, the formula id, a 0..6 integer ``decimals`` and ``assumption_ids``
    (list of ``ASM-\\d{2}`` strings, default ``[]``).  Evaluates the formula
    raw via ``evaluate_formula``, rounds half-up and renders the display via
    ``format_display``.  Every caller-supplied ``extra`` key (for example
    ``is_illustrative=True``, ``rating=None``, ``method="..."``) is preserved
    verbatim, except that overriding a computed field is rejected.

    Returned keys: ``figure_id``, ``metric``, ``value``, ``display``,
    ``unit``, ``period``, ``formula``, ``formula_id``, ``inputs``,
    ``computed_by``, ``rounding``, ``assumption_ids`` plus ``extra``.
    """
    if not isinstance(figure_id, str) or not _FIGURE_ID_RE.fullmatch(figure_id):
        raise ValueError(f"figure_id must match {_FIGURE_ID_PATTERN}, got {figure_id!r}")
    for name, text in (("metric", metric), ("period", period), ("formula", formula)):
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{name} must be a non-empty string, got {text!r}")
    if not isinstance(unit, str) or unit not in ALLOWED_UNITS:
        raise ValueError(f"unit must be one of {ALLOWED_UNITS}, got {unit!r}")
    if not isinstance(formula_id, str) or formula_id not in _FORMULA_ID_SET:
        raise ValueError(
            f"formula_id must be one of {FORMULA_IDS}, got {formula_id!r}"
        )
    if not isinstance(inputs, dict):
        raise ValueError(f"inputs must be a dict/object, got {type(inputs).__name__}")
    _validate_decimals(decimals)
    if assumption_ids is None:
        assumption_list: list[str] = []
    elif isinstance(assumption_ids, (list, tuple)):
        assumption_list = list(assumption_ids)
        for idx, aid in enumerate(assumption_list):
            if not isinstance(aid, str) or not _ASSUMPTION_ID_RE.fullmatch(aid):
                raise ValueError(
                    f"assumption_ids[{idx}] must match {_ASSUMPTION_ID_PATTERN}, got {aid!r}"
                )
    else:
        raise ValueError(
            f"assumption_ids must be a list of strings matching {_ASSUMPTION_ID_PATTERN}, "
            f"got {type(assumption_ids).__name__}"
        )
    collisions = sorted(set(extra) & _RESERVED_FIGURE_KEYS)
    if collisions:
        raise ValueError(
            "extra keys must not override computed figure fields: " + ", ".join(collisions)
        )

    raw_value = evaluate_formula(formula_id, inputs)
    value = round_half_up(raw_value, decimals)
    display = format_display(value, unit, decimals)
    figure = {
        "figure_id": figure_id,
        "metric": metric,
        "value": value,
        "display": display,
        "unit": unit,
        "period": period,
        "formula": formula,
        "formula_id": formula_id,
        "inputs": copy.deepcopy(inputs),
        "computed_by": COMPUTED_BY,
        "rounding": {"mode": "half_up", "decimals": decimals},
        "assumption_ids": assumption_list,
    }
    for key, val in extra.items():
        figure[key] = copy.deepcopy(val)
    return figure


# ---------------------------------------------------------------------------
# 8. Independent verification of a figure registry
# ---------------------------------------------------------------------------


def _finding(
    code: str,
    severity: str,
    category: str,
    anchor: str,
    observation: str,
    required_fix: str,
    acceptance_check: str,
) -> dict:
    return {
        "code": code,
        "severity": severity,
        "category": category,
        "location": {
            "artifact": _FINDING_ARTIFACT,
            "anchor": anchor if isinstance(anchor, str) and anchor else "registry",
        },
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": acceptance_check,
    }


def _formula_category(formula_id) -> str:
    return "valuation" if formula_id in _VALUATION_FORMULAS else "numeric"


def _values_equal(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if left is None or right is None:
        return left is right
    return left == right


def _check_policy(policy, findings: list[dict]) -> float:
    tolerance = 0.0
    if policy is None:
        return tolerance
    if not isinstance(policy, dict):
        findings.append(
            _finding(
                "POLICY_INVALID",
                "BLOCKER",
                "numeric",
                "policy",
                f"policy must be an object when provided, got {type(policy).__name__}",
                "pass the policy section of config.json (an object) or omit it",
                "policy is an object with numeric_tolerance_abs >= 0, "
                "allow_rating=false and allow_target_price=true",
            )
        )
        return tolerance
    if "numeric_tolerance_abs" in policy:
        try:
            tolerance = _to_finite_float(
                policy["numeric_tolerance_abs"], "policy.numeric_tolerance_abs"
            )
            if tolerance < 0:
                raise ValueError("must be >= 0")
        except ValueError as exc:
            tolerance = 0.0
            findings.append(
                _finding(
                    "POLICY_INVALID",
                    "BLOCKER",
                    "numeric",
                    "policy.numeric_tolerance_abs",
                    f"policy.numeric_tolerance_abs is invalid ({exc}); strict zero "
                    "tolerance was used for recomputation",
                    "set policy.numeric_tolerance_abs to a finite number >= 0 "
                    "(0.0 for this demo)",
                    "policy.numeric_tolerance_abs is a finite number >= 0",
                )
            )
    if policy.get("allow_rating") is True:
        findings.append(
            _finding(
                "POLICY_ALLOW_RATING",
                "BLOCKER",
                "valuation",
                "policy.allow_rating",
                "policy.allow_rating is true, but the demo policy forbids ratings "
                "(allow_rating=false); FIG-TARGET-PRICE must never become a rating",
                "set policy.allow_rating=false and keep rating=null on FIG-TARGET-PRICE",
                "policy.allow_rating is false and no figure carries a non-null rating",
            )
        )
    if policy.get("allow_target_price") is False:
        findings.append(
            _finding(
                "POLICY_TARGET_PRICE_DISALLOWED",
                "BLOCKER",
                "valuation",
                "policy.allow_target_price",
                "policy.allow_target_price is false, but the locked demo contract "
                "requires FIG-TARGET-PRICE as an illustrative model output",
                "set policy.allow_target_price=true so FIG-TARGET-PRICE "
                "(is_illustrative=true, rating=null) is allowed",
                "policy.allow_target_price is true and FIG-TARGET-PRICE passes all "
                "target-price checks",
            )
        )
    return tolerance


def _build_assumption_map(assumptions, findings: list[dict]):
    """Validate the optional ``assumptions`` parameter into an id -> dict map."""
    if assumptions is None:
        return None
    if not isinstance(assumptions, list):
        findings.append(
            _finding(
                "ASSUMPTIONS_INVALID",
                "BLOCKER",
                "assumption",
                "assumptions",
                f"assumptions must be a list of assumption objects, got "
                f"{type(assumptions).__name__}",
                "pass the assumptions.json list where each item is an object with "
                "assumption_id and is_estimate=true",
                "assumptions is a list whose items have assumption_id matching "
                "ASM-\\d{2} and boolean is_estimate",
            )
        )
        return None
    mapping: dict[str, dict] = {}
    for idx, item in enumerate(assumptions):
        if not isinstance(item, dict):
            findings.append(
                _finding(
                    "ASSUMPTIONS_INVALID",
                    "BLOCKER",
                    "assumption",
                    "assumptions",
                    f"assumptions[{idx}] must be an object, got {type(item).__name__}",
                    "represent each assumption as an object with assumption_id, text, "
                    "basis and is_estimate=true",
                    "every assumptions[] item is an object with a valid assumption_id",
                )
            )
            continue
        aid = item.get("assumption_id")
        if not isinstance(aid, str) or not _ASSUMPTION_ID_RE.fullmatch(aid):
            findings.append(
                _finding(
                    "ASSUMPTIONS_INVALID",
                    "BLOCKER",
                    "assumption",
                    "assumptions",
                    f"assumptions[{idx}].assumption_id must match "
                    f"{_ASSUMPTION_ID_PATTERN}, got {aid!r}",
                    "use sequential ids like ASM-01, ASM-02, ... in assumptions.json",
                    "every assumptions[] item has an assumption_id matching "
                    "^ASM-\\d{2}$",
                )
            )
            continue
        if aid in mapping:
            findings.append(
                _finding(
                    "ASSUMPTIONS_INVALID",
                    "BLOCKER",
                    "assumption",
                    "assumptions",
                    f"assumption_id {aid} appears more than once in assumptions",
                    f"keep exactly one definition for {aid} in assumptions.json",
                    "all assumption_id values in assumptions are unique",
                )
            )
            continue
        mapping[aid] = item
    return mapping


def _check_figure(
    idx: int,
    fig,
    tolerance: float,
    assumption_map,
    findings: list[dict],
) -> None:
    if not isinstance(fig, dict):
        findings.append(
            _finding(
                "FIGURE_NOT_MAPPING",
                "BLOCKER",
                "numeric",
                f"figures[{idx}]",
                f"figures[{idx}] must be an object, got {type(fig).__name__}",
                "represent every figure as a JSON object produced by make_figure",
                "every entry in figures is an object with the required keys",
            )
        )
        return

    raw_fid = fig.get("figure_id")
    anchor = raw_fid if isinstance(raw_fid, str) and raw_fid else f"figures[{idx}]"

    for key in _REQUIRED_FIGURE_KEYS:
        if key not in fig:
            findings.append(
                _finding(
                    "FIGURE_FIELD_MISSING",
                    "BLOCKER",
                    "numeric",
                    anchor,
                    f"figure {anchor} is missing required key '{key}'",
                    f"regenerate figure {anchor} with make_figure so '{key}' is present",
                    f"figure {anchor} contains all required figure keys",
                )
            )

    fid_ok = isinstance(raw_fid, str) and bool(_FIGURE_ID_RE.fullmatch(raw_fid))
    if "figure_id" in fig and not fid_ok:
        findings.append(
            _finding(
                "FIGURE_ID_INVALID",
                "BLOCKER",
                "numeric",
                anchor,
                f"figure_id {raw_fid!r} does not match {_FIGURE_ID_PATTERN}",
                "use an uppercase FIG-... identifier produced by make_figure",
                "every figure_id matches ^FIG-[A-Z0-9]+(?:-[A-Z0-9]+)*$ and is unique",
            )
        )

    formula_id = fig.get("formula_id")
    formula_ok = isinstance(formula_id, str) and formula_id in _FORMULA_ID_SET
    category = _formula_category(formula_id) if formula_ok else "numeric"

    for key in ("metric", "period", "formula"):
        if key in fig:
            text = fig[key]
            if not isinstance(text, str) or not text.strip():
                findings.append(
                    _finding(
                        "FIGURE_FIELD_INVALID",
                        "BLOCKER",
                        category,
                        anchor,
                        f"figure {anchor} field '{key}' must be a non-empty string, "
                        f"got {text!r}",
                        f"set '{key}' to a non-empty descriptive string",
                        f"figure {anchor} has non-empty strings for metric, period "
                        "and formula",
                    )
                )

    if "formula_id" in fig and not formula_ok:
        findings.append(
            _finding(
                "FIGURE_FORMULA_UNKNOWN",
                "BLOCKER",
                "numeric",
                anchor,
                f"figure {anchor} uses unsupported formula_id {formula_id!r}; "
                f"supported: {', '.join(FORMULA_IDS)}",
                "recompute the figure with one of the supported formula_id values",
                f"figure {anchor} formula_id is in FORMULA_IDS",
            )
        )

    unit = fig.get("unit")
    unit_ok = isinstance(unit, str) and unit in ALLOWED_UNITS
    if "unit" in fig and not unit_ok:
        findings.append(
            _finding(
                "FIGURE_UNIT_INVALID",
                "BLOCKER",
                "numeric",
                anchor,
                f"figure {anchor} unit {unit!r} is not allowed; allowed: "
                f"{', '.join(ALLOWED_UNITS)}",
                "use one of the allowed unit codes",
                f"figure {anchor} unit is in ALLOWED_UNITS",
            )
        )

    if "computed_by" in fig and fig["computed_by"] != COMPUTED_BY:
        findings.append(
            _finding(
                "FIGURE_COMPUTED_BY_INVALID",
                "BLOCKER",
                "numeric",
                anchor,
                f"figure {anchor} computed_by is {fig['computed_by']!r}, expected "
                f"{COMPUTED_BY!r}",
                f"regenerate figure {anchor} with make_figure so computed_by is "
                f"{COMPUTED_BY!r}",
                f"figure {anchor} computed_by == {COMPUTED_BY!r}",
            )
        )

    decimals = None
    rounding_ok = False
    rounding = fig.get("rounding")
    if isinstance(rounding, dict):
        mode = rounding.get("mode")
        dec = rounding.get("decimals")
        if (
            mode == "half_up"
            and isinstance(dec, int)
            and not isinstance(dec, bool)
            and _DECIMALS_MIN <= dec <= _DECIMALS_MAX
        ):
            rounding_ok = True
            decimals = dec
    if "rounding" in fig and not rounding_ok:
        findings.append(
            _finding(
                "FIGURE_ROUNDING_INVALID",
                "BLOCKER",
                "numeric",
                anchor,
                f"figure {anchor} rounding must be {{'mode': 'half_up', 'decimals': "
                f"<int 0..6>}}, got {rounding!r}",
                "set rounding to half_up with decimals between 0 and 6 and round "
                "the stored value accordingly",
                "figure rounding == {'mode': 'half_up', 'decimals': d} with "
                "0 <= d <= 6",
            )
        )

    value = fig.get("value")
    value_ok = False
    value_num = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            value_num = float(value)
        except (OverflowError, TypeError, ValueError):
            value_num = None
        if value_num is not None and math.isfinite(value_num):
            value_ok = True
    if "value" in fig and not value_ok:
        findings.append(
            _finding(
                "FIGURE_VALUE_INVALID",
                "BLOCKER",
                category,
                anchor,
                f"figure {anchor} value must be a finite number (no bool/NaN/"
                f"Infinity/string), got {value!r}",
                "recompute with make_figure from finite inputs; NaN and Infinity "
                "are never allowed in outputs.json",
                f"figure {anchor} value is a finite number equal to "
                "round_half_up(evaluate_formula(formula_id, inputs), decimals)",
            )
        )

    inputs = fig.get("inputs")
    inputs_ok = isinstance(inputs, dict)
    if "inputs" in fig and not inputs_ok:
        findings.append(
            _finding(
                "FIGURE_FIELD_INVALID",
                "BLOCKER",
                category,
                anchor,
                f"figure {anchor} inputs must be an object, got "
                f"{type(inputs).__name__}",
                "store the exact formula inputs as a JSON object",
                f"figure {anchor} inputs is an object accepted by "
                f"evaluate_formula({formula_id!r}, inputs)",
            )
        )

    aid_list = fig.get("assumption_ids")
    aid_list_ok = isinstance(aid_list, list) and all(
        isinstance(item, str) and _ASSUMPTION_ID_RE.fullmatch(item) for item in aid_list
    )
    if "assumption_ids" in fig and not aid_list_ok:
        findings.append(
            _finding(
                "FIGURE_ASSUMPTION_IDS_INVALID",
                "BLOCKER",
                "assumption",
                anchor,
                f"figure {anchor} assumption_ids must be a list of ASM-\\d{{2}} "
                f"strings, got {aid_list!r}",
                "list every assumption used by this figure as ASM-NN ids (empty "
                "list when none)",
                f"figure {anchor} assumption_ids is a list of strings matching "
                "^ASM-\\d{2}$",
            )
        )

    if assumption_map is not None and aid_list_ok:
        seen: set[str] = set()
        for aid in aid_list:
            if aid in seen:
                continue
            seen.add(aid)
            if aid not in assumption_map:
                findings.append(
                    _finding(
                        "FIGURE_ASSUMPTION_UNKNOWN",
                        "BLOCKER",
                        "assumption",
                        anchor,
                        f"figure {anchor} references unknown assumption {aid}",
                        f"add {aid} to assumptions.json or remove the reference "
                        f"from figure {anchor}",
                        f"every assumption_id referenced by figure {anchor} exists "
                        "in assumptions.json",
                    )
                )
            elif assumption_map[aid].get("is_estimate") is not True:
                findings.append(
                    _finding(
                        "FIGURE_ASSUMPTION_NOT_ESTIMATE",
                        "MAJOR",
                        "assumption",
                        anchor,
                        f"figure {anchor} references assumption {aid} whose "
                        f"is_estimate is {assumption_map[aid].get('is_estimate')!r}, "
                        "expected true",
                        f"mark {aid} as is_estimate=true with an explicit basis in "
                        "assumptions.json or stop relying on it",
                        f"every assumption referenced by figure {anchor} has "
                        "is_estimate=true",
                    )
                )

    expected_raw = None
    if formula_ok and inputs_ok:
        try:
            expected_raw = evaluate_formula(formula_id, inputs)
        except Exception as exc:  # noqa: BLE001 - every failure becomes a finding
            findings.append(
                _finding(
                    "FIGURE_RECOMPUTE_FAILED",
                    "BLOCKER",
                    category,
                    anchor,
                    f"figure {anchor} cannot be recomputed with formula_id "
                    f"{formula_id!r}: {exc}",
                    f"fix the inputs of figure {anchor} so evaluate_formula succeeds "
                    "(WACC > terminal_growth, non-zero denominators/shares, finite "
                    "values, bear <= base <= bull, weights summing to 1)",
                    f"evaluate_formula({formula_id!r}, inputs) succeeds for figure "
                    f"{anchor} and reproduces value/display",
                )
            )

    if expected_raw is not None and rounding_ok:
        expected = round_half_up(expected_raw, decimals)
        if value_ok and abs(value_num - expected) > tolerance:
            findings.append(
                _finding(
                    "FIGURE_VALUE_MISMATCH",
                    "BLOCKER",
                    category,
                    anchor,
                    f"figure {anchor} value {value_num!r} does not match independent "
                    f"recomputation {expected!r} (raw {expected_raw!r}, formula_id "
                    f"{formula_id!r}, decimals {decimals}, tolerance {tolerance!r}, "
                    f"diff {abs(value_num - expected)!r})",
                    f"regenerate figure {anchor} with make_figure so value equals "
                    "round_half_up(evaluate_formula(formula_id, inputs), decimals)",
                    f"abs(figure {anchor}.value - {expected!r}) <= {tolerance!r}",
                )
            )
        if unit_ok:
            expected_display = format_display(expected, unit, decimals)
            actual_display = fig.get("display")
            if "display" in fig and not (
                isinstance(actual_display, str) and actual_display == expected_display
            ):
                findings.append(
                    _finding(
                        "FIGURE_DISPLAY_MISMATCH",
                        "BLOCKER",
                        category,
                        anchor,
                        f"figure {anchor} display {actual_display!r} does not match "
                        f"expected display {expected_display!r} (unit {unit!r}, "
                        f"decimals {decimals})",
                        f"regenerate figure {anchor} with make_figure so display is "
                        "derived from the recomputed value, unit and rounding",
                        f"figure {anchor}.display == {expected_display!r}",
                    )
                )


def _check_target_price(
    registry: dict,
    figure_entries: list,
    findings: list[dict],
) -> None:
    target_figs = [
        entry
        for entry in figure_entries
        if isinstance(entry, dict) and entry.get("figure_id") == _TARGET_PRICE_FIGURE_ID
    ]
    tp_summary = registry.get("target_price")

    target_fig = None
    if not target_figs:
        findings.append(
            _finding(
                "TARGET_PRICE_FIGURE_MISSING",
                "BLOCKER",
                "valuation",
                _TARGET_PRICE_FIGURE_ID,
                f"figures[] must contain exactly one {_TARGET_PRICE_FIGURE_ID} entry "
                "computed with formula_id='target_price', but none was found",
                f"generate {_TARGET_PRICE_FIGURE_ID} with make_figure(..., "
                f"formula_id='target_price', is_illustrative=True, rating=None, "
                "method=..., assumption_ids=[...])",
                f"exactly one figure with figure_id {_TARGET_PRICE_FIGURE_ID} exists "
                "in figures[]",
            )
        )
    else:
        target_fig = target_figs[0]
        if len(target_figs) > 1:
            findings.append(
                _finding(
                    "TARGET_PRICE_FIGURE_DUPLICATE",
                    "BLOCKER",
                    "valuation",
                    _TARGET_PRICE_FIGURE_ID,
                    f"figures[] contains {len(target_figs)} entries with figure_id "
                    f"{_TARGET_PRICE_FIGURE_ID}; exactly one is required",
                    f"keep exactly one {_TARGET_PRICE_FIGURE_ID} entry in figures[]",
                    f"exactly one figure with figure_id {_TARGET_PRICE_FIGURE_ID} "
                    "exists in figures[]",
                )
            )

    if target_fig is not None:
        if target_fig.get("formula_id") != "target_price":
            findings.append(
                _finding(
                    "TARGET_PRICE_FORMULA_INVALID",
                    "BLOCKER",
                    "valuation",
                    _TARGET_PRICE_FIGURE_ID,
                    f"{_TARGET_PRICE_FIGURE_ID} formula_id is "
                    f"{target_fig.get('formula_id')!r}, must be 'target_price'",
                    "compute the target price only via the scenario-weighted "
                    "'target_price' formula",
                    f"{_TARGET_PRICE_FIGURE_ID}.formula_id == 'target_price'",
                )
            )
        if target_fig.get("is_illustrative") is not True:
            findings.append(
                _finding(
                    "TARGET_PRICE_NOT_ILLUSTRATIVE",
                    "BLOCKER",
                    "valuation",
                    _TARGET_PRICE_FIGURE_ID,
                    f"{_TARGET_PRICE_FIGURE_ID} is_illustrative is "
                    f"{target_fig.get('is_illustrative')!r}, must be True "
                    "(a missing key also fails)",
                    "regenerate the target price with is_illustrative=True so it is "
                    "clearly marked as an illustrative model output, not a rating",
                    f"{_TARGET_PRICE_FIGURE_ID}.is_illustrative is True",
                )
            )
        if "rating" not in target_fig or target_fig.get("rating") is not None:
            shown_rating = (
                "<missing>" if "rating" not in target_fig else repr(target_fig.get("rating"))
            )
            findings.append(
                _finding(
                    "TARGET_PRICE_RATING_NOT_NULL",
                    "BLOCKER",
                    "valuation",
                    _TARGET_PRICE_FIGURE_ID,
                    f"{_TARGET_PRICE_FIGURE_ID} rating must be present and null; got "
                    f"{shown_rating}",
                    "set rating=None on the target price figure; the demo must never "
                    "publish a rating",
                    f"{_TARGET_PRICE_FIGURE_ID}.rating is None (key present)",
                )
            )
        method = target_fig.get("method")
        if not isinstance(method, str) or not method.strip():
            findings.append(
                _finding(
                    "TARGET_PRICE_METHOD_MISSING",
                    "MAJOR",
                    "valuation",
                    _TARGET_PRICE_FIGURE_ID,
                    f"{_TARGET_PRICE_FIGURE_ID} must describe its derivation in a "
                    f"non-empty 'method' string, got {method!r}",
                    "add a non-empty method string explaining the illustrative "
                    "scenario-weighted derivation and its assumptions",
                    f"{_TARGET_PRICE_FIGURE_ID}.method is a non-empty string",
                )
            )
        t_assumptions = target_fig.get("assumption_ids")
        if not isinstance(t_assumptions, list) or len(t_assumptions) == 0:
            findings.append(
                _finding(
                    "TARGET_PRICE_ASSUMPTIONS_MISSING",
                    "BLOCKER",
                    "assumption",
                    _TARGET_PRICE_FIGURE_ID,
                    f"{_TARGET_PRICE_FIGURE_ID} must reference at least one explicit "
                    f"assumption in assumption_ids; got {t_assumptions!r}",
                    "list the scenario weights, valuation inputs and other estimates "
                    "as ASM-NN ids in assumption_ids",
                    f"{_TARGET_PRICE_FIGURE_ID}.assumption_ids is a non-empty list of "
                    "assumption ids that exist with is_estimate=true",
                )
            )

    if target_fig is not None and isinstance(tp_summary, dict):
        for key in ("figure_id", "value", "display", "rating", "is_illustrative"):
            if key not in tp_summary:
                findings.append(
                    _finding(
                        "TARGET_PRICE_SUMMARY_MISMATCH",
                        "BLOCKER",
                        "valuation",
                        "target_price",
                        f"registry.target_price is missing '{key}', which must "
                        f"mirror {_TARGET_PRICE_FIGURE_ID}.{key}",
                        f"regenerate registry.target_price from the "
                        f"{_TARGET_PRICE_FIGURE_ID} figure including figure_id, "
                        "value, display, rating and is_illustrative",
                        f"registry.target_price.{key} exactly matches "
                        f"{_TARGET_PRICE_FIGURE_ID}.{key}",
                    )
                )
            elif key not in target_fig or not _values_equal(
                tp_summary[key], target_fig[key]
            ):
                shown = target_fig[key] if key in target_fig else "<missing>"
                findings.append(
                    _finding(
                        "TARGET_PRICE_SUMMARY_MISMATCH",
                        "BLOCKER",
                        "valuation",
                        "target_price",
                        f"registry.target_price.{key} is {tp_summary[key]!r} but "
                        f"{_TARGET_PRICE_FIGURE_ID}.{key} is {shown!r}",
                        f"copy {key} from {_TARGET_PRICE_FIGURE_ID} into "
                        "registry.target_price so both agree",
                        f"registry.target_price.{key} == "
                        f"{_TARGET_PRICE_FIGURE_ID}.{key}",
                    )
                )


def _check_tables(registry: dict, known_figure_ids: set[str], findings: list[dict]) -> None:
    if "tables" not in registry:
        return
    tables = registry.get("tables")
    if not isinstance(tables, list):
        findings.append(
            _finding(
                "TABLES_INVALID",
                "BLOCKER",
                "numeric",
                "tables",
                f"registry.tables must be a list when present, got "
                f"{type(tables).__name__}",
                "export tables as a list of table objects whose cells contain "
                "figure ids or plain text",
                "registry.tables is a list and every table matches the table schema",
            )
        )
        return
    for t_idx, table in enumerate(tables):
        if not isinstance(table, dict):
            findings.append(
                _finding(
                    "TABLE_INVALID",
                    "BLOCKER",
                    "numeric",
                    f"tables[{t_idx}]",
                    f"tables[{t_idx}] must be an object with table_id, title, "
                    f"columns and rows, got {type(table).__name__}",
                    "represent every table as an object with table_id (str), title "
                    "(str), columns (list[str]) and rows (list[list[str]])",
                    f"tables[{t_idx}] has table_id, title, columns and rows with "
                    "valid types",
                )
            )
            continue
        tid = table.get("table_id")
        t_anchor = tid if isinstance(tid, str) and tid.strip() else f"tables[{t_idx}]"
        problems: list[str] = []
        if not isinstance(tid, str):
            problems.append(f"table_id must be a string, got {type(tid).__name__}")
        if not isinstance(table.get("title"), str):
            problems.append("title must be a string")
        columns = table.get("columns")
        if not isinstance(columns, list) or not all(isinstance(col, str) for col in columns):
            problems.append("columns must be a list of strings")
        rows = table.get("rows")
        if not isinstance(rows, list):
            problems.append("rows must be a list of lists of strings")
        if problems:
            findings.append(
                _finding(
                    "TABLE_INVALID",
                    "BLOCKER",
                    "numeric",
                    t_anchor,
                    f"table {t_anchor} structure is invalid: " + "; ".join(problems),
                    "export each table with table_id (str), title (str), columns "
                    "(list[str]) and rows (list[list[str]]) whose cells are plain "
                    "text or FIG-... figure ids",
                    f"table {t_anchor} has valid table_id/title/columns/rows types",
                )
            )
        if not isinstance(rows, list):
            continue
        for r_idx, row in enumerate(rows):
            if not isinstance(row, list):
                findings.append(
                    _finding(
                        "TABLE_INVALID",
                        "BLOCKER",
                        "numeric",
                        t_anchor,
                        f"table {t_anchor} rows[{r_idx}] must be a list, got "
                        f"{type(row).__name__}",
                        "encode every row as a list of string cells",
                        f"table {t_anchor} rows[{r_idx}] is a list of strings",
                    )
                )
                continue
            for c_idx, cell in enumerate(row):
                cell_ref = f"row {r_idx}, column {c_idx}"
                if isinstance(cell, str):
                    for ref in _FIG_REF_RE.findall(cell):
                        if ref not in known_figure_ids:
                            findings.append(
                                _finding(
                                    "TABLE_UNKNOWN_FIGURE",
                                    "BLOCKER",
                                    "numeric",
                                    t_anchor,
                                    f"table {t_anchor} cell at {cell_ref} ({cell!r}) "
                                    f"references unknown figure {ref}",
                                    f"register {ref} in figures[] via make_figure or "
                                    "replace the cell with an existing figure id",
                                    f"every FIG-... reference in table {t_anchor} "
                                    "resolves to an entry in figures[]",
                                )
                            )
                    if _RAW_NUMERIC_CELL_RE.fullmatch(cell):
                        findings.append(
                            _finding(
                                "TABLE_RAW_NUMERIC",
                                "BLOCKER",
                                "numeric",
                                t_anchor,
                                f"table {t_anchor} cell at {cell_ref} contains raw "
                                f"numeric text {cell!r}; tables may carry only figure "
                                "ids or plain non-numeric text",
                                f"replace raw numeric cell {cell!r} with the "
                                "figure_id registered in figures[] (for example "
                                "FIG-...) so the number comes only from finance.py",
                                f"table {t_anchor} contains no raw numeric cells; "
                                "every numeric value appears only as a registered "
                                "FIG-... id",
                            )
                        )
                elif isinstance(cell, (int, float, Decimal)) and not isinstance(cell, bool):
                    findings.append(
                        _finding(
                            "TABLE_RAW_NUMERIC",
                            "BLOCKER",
                            "numeric",
                            t_anchor,
                            f"table {t_anchor} cell at {cell_ref} is raw numeric "
                            f"value {cell!r} ({type(cell).__name__}); cells must be "
                            "strings holding figure ids or plain text",
                            f"replace raw numeric cell {cell!r} with the figure_id "
                            "registered in figures[]",
                            f"table {t_anchor} contains no raw numeric cells; every "
                            "numeric value appears only as a registered FIG-... id",
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            "TABLE_INVALID",
                            "BLOCKER",
                            "numeric",
                            t_anchor,
                            f"table {t_anchor} cell at {cell_ref} must be a string "
                            f"(figure id or plain text), got {type(cell).__name__}",
                            "encode cells as strings: FIG-... placeholders or plain "
                            "text labels",
                            f"every cell in table {t_anchor} is a string and "
                            "matches the table schema",
                        )
                    )


def _verify_registry(registry, policy, assumptions, findings: list[dict]) -> None:
    tolerance = _check_policy(policy, findings)
    if not isinstance(registry, dict):
        findings.append(
            _finding(
                "REGISTRY_NOT_MAPPING",
                "BLOCKER",
                "numeric",
                "registry",
                f"figure registry must be a JSON object, got {type(registry).__name__}",
                "export model/outputs.json as an object containing figures, "
                "target_price, as_of, currency, units and assumptions",
                "registry is an object and verify_registry(registry) returns no "
                "findings",
            )
        )
        return

    as_of = registry.get("as_of")
    if not isinstance(as_of, str) or not as_of.strip():
        findings.append(
            _finding(
                "AS_OF_INVALID",
                "BLOCKER",
                "numeric",
                "as_of",
                f"registry.as_of must be a non-empty string, got {as_of!r}",
                "record the run as_of date (YYYY-MM-DD) in outputs.json",
                "registry.as_of is a non-empty string",
            )
        )
    if registry.get("currency") != "CNY":
        findings.append(
            _finding(
                "CURRENCY_INVALID",
                "BLOCKER",
                "numeric",
                "currency",
                f"registry.currency must be 'CNY', got {registry.get('currency')!r}",
                "set registry.currency to 'CNY'",
                "registry.currency == 'CNY'",
            )
        )
    units = registry.get("units")
    if not isinstance(units, str) or not units.strip():
        findings.append(
            _finding(
                "UNITS_INVALID",
                "BLOCKER",
                "numeric",
                "units",
                f"registry.units must be a non-empty string, got {units!r}",
                "describe the registry units in a non-empty string",
                "registry.units is a non-empty string",
            )
        )
    reg_assumptions = registry.get("assumptions")
    if not isinstance(reg_assumptions, list):
        findings.append(
            _finding(
                "ASSUMPTIONS_INVALID",
                "BLOCKER",
                "assumption",
                "assumptions",
                f"registry.assumptions must be a list (possibly empty when no "
                f"assumptions are used), got {type(reg_assumptions).__name__}",
                "include assumptions[] in model/outputs.json as a list of assumption "
                "objects",
                "registry.assumptions is present and is a list",
            )
        )
    if not isinstance(registry.get("target_price"), dict):
        findings.append(
            _finding(
                "TARGET_PRICE_MISSING",
                "BLOCKER",
                "valuation",
                "target_price",
                "registry.target_price must be an object mirroring "
                f"{_TARGET_PRICE_FIGURE_ID} (figure_id, value, display, rating="
                "None, is_illustrative=true)",
                f"add target_price copied from the {_TARGET_PRICE_FIGURE_ID} figure "
                "to model/outputs.json",
                "registry.target_price is an object whose figure_id/value/display/"
                "rating/is_illustrative match the target price figure",
            )
        )

    figures = registry.get("figures")
    if not isinstance(figures, list):
        findings.append(
            _finding(
                "FIGURES_INVALID",
                "BLOCKER",
                "numeric",
                "figures",
                f"registry.figures must be a list, got {type(figures).__name__}",
                "export figures as a list of figure objects produced by make_figure",
                "registry.figures is a non-empty list of figure objects",
            )
        )
        figure_entries: list = []
    elif not figures:
        findings.append(
            _finding(
                "FIGURES_EMPTY",
                "BLOCKER",
                "numeric",
                "figures",
                "registry.figures is empty; at least one figure is required",
                "generate the model figures with make_figure and export them in "
                "figures[]",
                "registry.figures is a non-empty list of figure objects",
            )
        )
        figure_entries = []
    else:
        figure_entries = figures

    assumption_map = _build_assumption_map(assumptions, findings)

    figure_id_counts: dict[str, int] = {}
    for entry in figure_entries:
        if isinstance(entry, dict) and isinstance(entry.get("figure_id"), str):
            fid = entry["figure_id"]
            figure_id_counts[fid] = figure_id_counts.get(fid, 0) + 1
    known_figure_ids = set(figure_id_counts)
    for fid, count in figure_id_counts.items():
        if count > 1 and fid != _TARGET_PRICE_FIGURE_ID:
            findings.append(
                _finding(
                    "FIGURE_ID_DUPLICATE",
                    "BLOCKER",
                    "numeric",
                    fid,
                    f"figure_id {fid!r} appears {count} times in figures[]",
                    f"keep exactly one figure for {fid} and remove or rename "
                    "duplicates",
                    f"{fid} occurs exactly once in figures[] and all references "
                    "resolve to that entry",
                )
            )

    for idx, fig in enumerate(figure_entries):
        _check_figure(idx, fig, tolerance, assumption_map, findings)

    _check_target_price(registry, figure_entries, findings)
    _check_tables(registry, known_figure_ids, findings)


def verify_registry(registry: dict, policy: dict | None = None, assumptions: list | None = None) -> list[dict]:
    """Independently recompute and validate a figure registry.

    Returns a list of finding dicts (``[]`` when the registry is valid).  Each
    finding has ``code``, ``severity`` (``BLOCKER``/``MAJOR``), ``category``
    (``numeric``/``valuation``/``assumption``), ``location``
    (``{"artifact": "model/outputs.json", "anchor": <figure_id or registry
    field>}``), ``observation``, ``required_fix`` and ``acceptance_check``.

    Validation covers registry metadata (``as_of``, ``currency == 'CNY'``,
    ``units``, ``assumptions`` list, ``target_price`` object, non-empty
    ``figures``), per-figure schema, uniqueness and independent recomputation
    (``evaluate_formula`` -> ``round_half_up`` -> compare ``value`` within
    ``policy.numeric_tolerance_abs`` default 0.0 and ``display`` for exact
    equality), target-price rules (exactly one ``FIG-TARGET-PRICE``,
    ``formula_id == 'target_price'``, ``is_illustrative is True``,
    ``rating is None``, non-empty ``method`` and ``assumption_ids``, summary
    mirror fields, policy ``allow_rating``/``allow_target_price``) and
    ``tables`` (schema, known ``FIG-...`` references, no raw numeric cells).

    When ``assumptions`` is provided, every assumption id referenced by a
    figure must exist in it and the referenced assumption must have
    ``is_estimate is True``.  Malformed registry/policy/assumption content is
    reported as findings; this function does not raise for it.
    """
    findings: list[dict] = []
    try:
        _verify_registry(registry, policy, assumptions, findings)
    except Exception as exc:  # noqa: BLE001 - verification must never raise
        findings.append(
            _finding(
                "VERIFY_INTERNAL_ERROR",
                "BLOCKER",
                "numeric",
                "registry",
                f"unexpected error while verifying registry: {type(exc).__name__}: {exc}",
                "regenerate model/outputs.json with make_figure and rerun "
                "verify_registry",
                "verify_registry(registry) returns no findings",
            )
        )
    return findings


# ---------------------------------------------------------------------------
# Model-spec builder + CLI (P2 -> P3 integration)
# ---------------------------------------------------------------------------

_REPORTED_KEYS = {"figure_id", "metric", "raw_value", "value", "unit", "period", "formula", "decimals", "assumption_ids", "evidence_id"}
_EXTRA_FIGURE_KEYS = {"figure_id", "metric", "formula_id", "inputs", "unit", "period", "formula", "decimals", "assumption_ids"}
_SCENARIO_KEYS = {"figure_id", "metric", "unit", "period", "formula", "decimals", "assumption_ids", "inputs", "fcf_forecast", "wacc", "terminal_growth", "net_cash", "shares"}


def build_registry_from_spec(doc: dict) -> dict:
    """Build a complete, recomputable figure registry from an assumptions document.

    ``doc`` shape (also accepted as ``--input`` JSON for ``python -m app.tools.finance``)::

        {
          "substep": "model",
          "assumptions": [{assumption_id, text, basis, is_estimate: true}, ...],
          "model_spec": {
            "as_of": "YYYY-MM-DD", "currency": "CNY", "units": "CNY_m",
            "reported_figures": [{figure_id, metric, raw_value, unit, period,
                                  formula?, decimals?, assumption_ids?, evidence_id?}],
            "extra_figures": [{figure_id, metric, formula_id, inputs, unit,
                               period, formula, decimals?, assumption_ids?}],
            "scenarios": {"bear": {fcf_forecast, wacc, terminal_growth,
                                   net_cash, shares, ...}, "base": {...}, "bull": {...}},
            "target_price": {"weights": {"bear": .., "base": .., "bull": ..},
                             "method": "...", "assumption_ids": [...],
                             "metric"?, "unit"?, "period"?, "formula"?, "decimals"?},
            "tables": [{table_id, title, columns, rows}]
          }
        }

    Every figure is produced by :func:`make_figure`; DCF scenario figures use
    raw (unrounded) per-share values as inputs to the weighted target price so
    the target price can be independently recomputed with tolerance 0.
    """

    if not isinstance(doc, dict):
        raise ValueError("assumptions document must be a JSON object")
    spec = doc.get("model_spec") if isinstance(doc.get("model_spec"), dict) else doc
    assumptions = doc.get("assumptions") if isinstance(doc.get("assumptions"), list) else spec.get("assumptions", [])
    as_of = spec.get("as_of") or doc.get("as_of")
    if not as_of:
        raise ValueError("model_spec.as_of (or top-level as_of) is required")
    figures: list[dict] = []

    for i, item in enumerate(spec.get("reported_figures") or []):
        if not isinstance(item, dict):
            raise ValueError(f"reported_figures[{i}] must be an object")
        fid = item.get("figure_id")
        if not fid:
            raise ValueError(f"reported_figures[{i}].figure_id is required")
        raw = item.get("raw_value", item.get("value"))
        if raw is None:
            raise ValueError(f"reported_figures[{i}] ({fid}) requires raw_value")
        inputs = {"raw_value": raw}
        if item.get("evidence_id"):
            inputs["evidence_id"] = item["evidence_id"]
        figures.append(
            make_figure(
                fid,
                item.get("metric") or fid,
                "reported",
                inputs,
                item.get("unit"),
                item.get("period"),
                item.get("formula") or "Reported figure from frozen evidence",
                decimals=item.get("decimals", 2),
                assumption_ids=item.get("assumption_ids", []),
                **{k: v for k, v in item.items() if k not in _REPORTED_KEYS},
            )
        )

    for i, item in enumerate(spec.get("extra_figures") or []):
        if not isinstance(item, dict):
            raise ValueError(f"extra_figures[{i}] must be an object")
        for req in ("figure_id", "formula_id", "inputs", "unit", "period"):
            if req not in item:
                raise ValueError(f"extra_figures[{i}] missing {req}")
        figures.append(
            make_figure(
                item["figure_id"],
                item.get("metric") or item["figure_id"],
                item["formula_id"],
                item["inputs"],
                item["unit"],
                item["period"],
                item.get("formula") or item["formula_id"],
                decimals=item.get("decimals", 2),
                assumption_ids=item.get("assumption_ids", []),
                **{k: v for k, v in item.items() if k not in _EXTRA_FIGURE_KEYS},
            )
        )

    scenarios = spec.get("scenarios")
    target_figure = None
    if scenarios is not None:
        if not isinstance(scenarios, dict) or not scenarios:
            raise ValueError("model_spec.scenarios must be a non-empty object")
        scenario_raw: dict[str, float] = {}
        for key, cfg in scenarios.items():
            if not isinstance(cfg, dict):
                raise ValueError(f"scenario {key!r} must be an object")
            inputs = cfg.get("inputs") if isinstance(cfg.get("inputs"), dict) else {k: cfg[k] for k in ("fcf_forecast", "wacc", "terminal_growth", "net_cash", "shares") if k in cfg}
            raw = evaluate_formula("dcf_per_share", inputs)
            scenario_raw[str(key)] = raw
            figures.append(
                make_figure(
                    cfg.get("figure_id") or f"FIG-DCF-{str(key).upper()}",
                    cfg.get("metric") or f"dcf_value_per_share_{key}",
                    "dcf_per_share",
                    inputs,
                    cfg.get("unit", "CNY_per_share"),
                    cfg.get("period", "12-month"),
                    cfg.get("formula") or f"DCF per share ({key} scenario)",
                    decimals=cfg.get("decimals", 2),
                    assumption_ids=cfg.get("assumption_ids", []),
                    **{k: v for k, v in cfg.items() if k not in _SCENARIO_KEYS},
                )
            )
        tp = spec.get("target_price")
        if not isinstance(tp, dict):
            raise ValueError("model_spec.target_price is required when scenarios are provided")
        weights = tp.get("weights")
        if not isinstance(weights, dict) or not weights:
            raise ValueError("model_spec.target_price.weights is required")
        target_figure = make_figure(
            "FIG-TARGET-PRICE",
            tp.get("metric", "target_price_per_share"),
            "target_price",
            {"scenario_values": scenario_raw, "weights": weights},
            tp.get("unit", "CNY_per_share"),
            tp.get("period", "12-month"),
            tp.get("formula") or "Weighted scenario DCF per share (illustrative)",
            decimals=tp.get("decimals", 2),
            assumption_ids=tp.get("assumption_ids", []),
            is_illustrative=True,
            rating=None,
            method=tp.get("method", "Weighted scenario DCF (illustrative model output)"),
        )
        figures.append(target_figure)

    tables = spec.get("tables") if isinstance(spec.get("tables"), list) else []
    registry = {
        "schema_version": "1.0",
        "as_of": as_of,
        "currency": spec.get("currency", "CNY"),
        "units": spec.get("units", "CNY_m"),
        "figures": figures,
        "target_price": target_figure if target_figure is not None else {},
        "assumptions": assumptions,
        "tables": tables,
    }
    if "gaps" in doc:
        registry["gaps"] = doc["gaps"]
    return registry


def main(argv: list[str] | None = None) -> int:
    """CLI: ``python -m app.tools.finance --input assumptions.json --out outputs.json``.

    All numbers are computed deterministically here; the CLI prints only a
    compact summary (never any secret) and exits 0 on a verified registry,
    2 when the registry has verification findings (output still written for
    inspection), 1 on invalid input.
    """

    import argparse
    import json
    import os
    import sys
    import tempfile
    from pathlib import Path

    parser = argparse.ArgumentParser(prog="python -m app.tools.finance", description="Deterministic finance model builder for iAnal")
    parser.add_argument("--input", required=True, help="assumptions JSON (assumptions + model_spec)")
    parser.add_argument("--out", required=True, help="output figure registry JSON path")
    parser.add_argument("--policy", default=None, help="optional config.json path (uses its policy + checks)")
    args = parser.parse_args(argv)

    try:
        doc = json.loads(Path(args.input).read_text(encoding="utf-8"))
        registry = build_registry_from_spec(doc)
    except Exception as exc:  # invalid spec / IO
        print(json.dumps({"ok": False, "stage": "build", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    policy = None
    if args.policy:
        try:
            cfg = json.loads(Path(args.policy).read_text(encoding="utf-8"))
            policy = cfg.get("policy") if isinstance(cfg, dict) else None
        except Exception as exc:
            print(json.dumps({"ok": False, "stage": "policy", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
            return 1
    assumptions = doc.get("assumptions") if isinstance(doc, dict) else None
    findings = verify_registry(registry, policy=policy, assumptions=assumptions)
    out_path = Path(args.out)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{out_path.name}.", suffix=".tmp", dir=str(out_path.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(registry, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, out_path)
    except Exception as exc:
        print(json.dumps({"ok": False, "stage": "write", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    summary = {
        "ok": not findings,
        "file": str(args.out),
        "figures": len(registry.get("figures") or []),
        "target_price": (registry.get("target_price") or {}).get("display"),
        "assumptions": len(registry.get("assumptions") or []),
        "verify_findings": [{"code": f.get("code"), "location": f.get("location"), "observation": f.get("observation")} for f in findings],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not findings else 2


if __name__ == "__main__":
    raise SystemExit(main())
