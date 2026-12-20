"""Deterministic budget ledger for iAnal (D-08=A locked defaults).

Limits: max 3 rounds, max 2 attempts per step, 90 s per LLM call (enforced by
the LLM client in P3), max 25 tool calls per round, max 900 s total active time
(PAUSED time excluded).  Limits are checked at **step boundaries** only (before
dispatching a step / before advancing); an in-flight call is never pre-empted.

The ledger is a plain JSON-serialisable dict stored under ``state["budgets"]``
so checkpoints and crash recovery carry the counters with them.
"""

from __future__ import annotations

from .errors import BudgetExhausted

DEFAULT_LIMITS: dict = {
    "max_rounds": 3,
    "max_attempts_per_step": 2,
    "llm_timeout_seconds": 90,
    "max_tool_calls_per_round": 25,
    "max_total_active_seconds": 900,
    "limit_check": "step_boundary",
}
LIMIT_KEYS: tuple[str, ...] = tuple(DEFAULT_LIMITS)

STEPS = ("orchestrator", "evidence", "model", "draft", "reviewer")


def normalize_limits(config_budgets: dict | None) -> dict:
    """Merge config budgets over the locked defaults and validate types."""

    limits = dict(DEFAULT_LIMITS)
    for key in LIMIT_KEYS:
        if isinstance(config_budgets, dict) and key in config_budgets:
            limits[key] = config_budgets[key]
    for key in ("max_rounds", "max_attempts_per_step", "llm_timeout_seconds", "max_tool_calls_per_round", "max_total_active_seconds"):
        val = limits[key]
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val <= 0:
            raise ValueError(f"invalid budget limit {key}: {val!r}")
    if limits["limit_check"] != "step_boundary":
        raise ValueError("only limit_check='step_boundary' is supported")
    return limits


def init_ledger(limits: dict | None, *, active_since: float | None = None, round_no: int = 0) -> dict:
    normalized = normalize_limits(limits)
    return {
        "limits": normalized,
        "round": int(round_no),
        "rounds_started": int(round_no),
        "tool_calls_current_round": 0,
        "total_tool_calls": 0,
        "llm_calls": 0,
        "llm_seconds": 0.0,
        "step_attempts": {},
        "active_seconds": 0.0,
        "active_since": active_since,
        "paused_seconds": 0.0,
        "usage": [],
    }


def accrue_active(ledger: dict, now: float) -> float:
    """Add elapsed active wall time up to ``now`` and return accumulated seconds."""

    started = ledger.get("active_since")
    if started is not None:
        delta = float(now) - float(started)
        if delta > 0:
            ledger["active_seconds"] = round(float(ledger.get("active_seconds", 0.0)) + delta, 6)
        ledger["active_since"] = float(now)
    return float(ledger.get("active_seconds", 0.0))


def start_active(ledger: dict, now: float) -> None:
    if ledger.get("active_since") is None:
        ledger["active_since"] = float(now)


def stop_active(ledger: dict, now: float) -> float:
    accrue_active(ledger, now)
    ledger["active_since"] = None
    return float(ledger.get("active_seconds", 0.0))


def check_boundary(
    ledger: dict,
    now: float,
    *,
    next_step: str | None = None,
    next_round: int | None = None,
) -> list[str]:
    """Return budget violation strings checked at a step boundary."""

    accrue_active(ledger, now)
    limits = ledger["limits"]
    violations: list[str] = []
    active = float(ledger.get("active_seconds", 0.0))
    if active > float(limits["max_total_active_seconds"]):
        violations.append(
            f"active_seconds_exceeded:{active:.3f}>{float(limits['max_total_active_seconds']):g}"
        )
    if next_round is not None and int(next_round) > int(limits["max_rounds"]):
        violations.append(f"rounds_exhausted:next_round={next_round}>max={limits['max_rounds']}")
    elif int(ledger.get("rounds_started", 0)) > int(limits["max_rounds"]):
        violations.append(f"rounds_exhausted:{ledger.get('rounds_started')}>{limits['max_rounds']}")
    if int(ledger.get("tool_calls_current_round", 0)) > int(limits["max_tool_calls_per_round"]):
        violations.append(
            f"tool_calls_exceeded:{ledger.get('tool_calls_current_round')}>{limits['max_tool_calls_per_round']}"
        )
    if next_step is not None:
        used = int(ledger.get("step_attempts", {}).get(next_step, 0))
        if used >= int(limits["max_attempts_per_step"]):
            violations.append(
                f"attempts_exhausted:{next_step}:used={used}>=max={limits['max_attempts_per_step']}"
            )
    return violations


def start_round(ledger: dict, round_no: int) -> None:
    """Begin a generation round: reset per-round tool calls and attempts."""

    ledger["round"] = int(round_no)
    ledger["rounds_started"] = max(int(ledger.get("rounds_started", 0)), int(round_no))
    ledger["tool_calls_current_round"] = 0
    ledger["step_attempts"] = {}


def record_attempt(ledger: dict, step: str) -> int:
    attempts = ledger.setdefault("step_attempts", {})
    attempts[step] = int(attempts.get(step, 0)) + 1
    return attempts[step]


def record_tool_call(ledger: dict, tool_name: str, n: int = 1) -> int:
    ledger["tool_calls_current_round"] = int(ledger.get("tool_calls_current_round", 0)) + int(n)
    ledger["total_tool_calls"] = int(ledger.get("total_tool_calls", 0)) + int(n)
    return int(ledger["tool_calls_current_round"])


def record_llm_call(ledger: dict, duration: float, usage: dict | None = None) -> None:
    ledger["llm_calls"] = int(ledger.get("llm_calls", 0)) + 1
    ledger["llm_seconds"] = round(float(ledger.get("llm_seconds", 0.0)) + float(duration), 6)
    summary: dict = {"duration_seconds": round(float(duration), 3)}
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cost", "allowance", "billing_source"):
            if key in usage and usage[key] is not None:
                summary[key] = usage[key]
    entries = ledger.setdefault("usage", [])
    entries.append(summary)
    if len(entries) > 100:
        del entries[:-100]


def snapshot(ledger: dict, now: float | None = None, *, accrue: bool = False) -> dict:
    """Public budget summary (no internal timestamps)."""

    if accrue and now is not None:
        accrue_active(ledger, now)
    limits = ledger.get("limits", {})
    return {
        "limits": {
            "max_rounds": limits.get("max_rounds"),
            "max_attempts_per_step": limits.get("max_attempts_per_step"),
            "llm_timeout_seconds": limits.get("llm_timeout_seconds"),
            "max_tool_calls_per_round": limits.get("max_tool_calls_per_round"),
            "max_total_active_seconds": limits.get("max_total_active_seconds"),
            "limit_check": limits.get("limit_check"),
        },
        "round": ledger.get("round", 0),
        "rounds_started": ledger.get("rounds_started", 0),
        "tool_calls_current_round": ledger.get("tool_calls_current_round", 0),
        "total_tool_calls": ledger.get("total_tool_calls", 0),
        "llm_calls": ledger.get("llm_calls", 0),
        "llm_seconds": round(float(ledger.get("llm_seconds", 0.0)), 3),
        "active_seconds": round(float(ledger.get("active_seconds", 0.0)), 3),
        "step_attempts": dict(ledger.get("step_attempts", {})),
    }


def raise_if_violations(violations: list[str]) -> None:
    if violations:
        raise BudgetExhausted(violations)
