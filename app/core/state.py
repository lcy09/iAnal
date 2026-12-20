"""Run state schema and the 8-state machine for iAnal.

States: READY → GENERATING → REVIEWING → AWAITING_APPROVAL → DELIVERED, plus
PAUSED / EXHAUSTED / CANCELLED.  Only the Python Controller mutates persisted
state; every mutation bumps ``state_revision`` and callers may pass
``expected_revision`` for optimistic-concurrency guards (single-writer lock is
still enforced by the store).
"""

from __future__ import annotations

import time

from . import budget as budget_mod
from .errors import StateTransitionError

STATES: tuple[str, ...] = (
    "READY",
    "GENERATING",
    "REVIEWING",
    "AWAITING_APPROVAL",
    "DELIVERED",
    "PAUSED",
    "EXHAUSTED",
    "CANCELLED",
)
ACTIVE_STATES = frozenset({"READY", "GENERATING", "REVIEWING", "AWAITING_APPROVAL"})
TERMINAL_STATES = frozenset({"DELIVERED", "EXHAUSTED", "CANCELLED"})

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "READY": frozenset({"GENERATING", "PAUSED", "EXHAUSTED", "CANCELLED"}),
    "GENERATING": frozenset({"REVIEWING", "PAUSED", "EXHAUSTED", "CANCELLED"}),
    "REVIEWING": frozenset({"AWAITING_APPROVAL", "GENERATING", "PAUSED", "EXHAUSTED", "CANCELLED"}),
    "AWAITING_APPROVAL": frozenset({"DELIVERED", "GENERATING", "PAUSED", "EXHAUSTED", "CANCELLED"}),
    "PAUSED": frozenset({"READY", "GENERATING", "REVIEWING", "AWAITING_APPROVAL", "EXHAUSTED", "CANCELLED"}),
    "DELIVERED": frozenset(),
    "EXHAUSTED": frozenset(),
    "CANCELLED": frozenset(),
}

STEPS: tuple[str, ...] = ("orchestrator", "evidence", "model", "draft", "reviewer")


def new_state(
    *,
    run_id: str,
    request_id: str,
    run_type: str,
    as_of: str,
    brief_hash: str,
    config_hash: str,
    data_manifest_hash: str,
    limits: dict,
    update_manifest_hash: str | None = None,
    parent_run_id: str | None = None,
    update: dict | None = None,
    project_id: str = "evident-research",
    company_id: str = "ianal",
    template_version: str = "memo-zh-en-v1",
    prompt_version: str = "v1.0",
    package_version: str = "0.2.0",
    mode: str = "LIVE",
    now_ts: float | None = None,
    created_at: str | None = None,
) -> dict:
    """Create a fresh READY run state (with empty budget ledger)."""

    now_ts = time.time() if now_ts is None else float(now_ts)
    from .artifacts import utc_now_iso  # local import to avoid cycles

    created = created_at or utc_now_iso(now_ts)
    ledger = budget_mod.init_ledger(limits, active_since=now_ts, round_no=0)
    return {
        "schema_version": "1.0",
        "project_id": project_id,
        "company_id": company_id,
        "run_id": run_id,
        "request_id": request_id,
        "parent_run_id": parent_run_id,
        "run_type": run_type,
        "state": "READY",
        "state_revision": 0,
        "round": 0,
        "attempts": {},
        "budgets": ledger,
        "current_step": None,
        "substep": None,
        "pause_requested": False,
        "resume_state": None,
        "next_step": None,
        "paused_from": None,
        "brief_hash": brief_hash,
        "config_hash": config_hash,
        "data_manifest_hash": data_manifest_hash,
        "update_manifest_hash": update_manifest_hash,
        "as_of": as_of,
        "package_version": package_version,
        "prompt_version": prompt_version,
        "template_version": template_version,
        "mode": mode,
        "update": update,
        "candidate": None,
        "clean_streak": 0,
        "findings": [],
        "open_findings": [],
        "known_limitations": [],
        "resolved_findings": [],
        "repair_packet": None,
        "pending_work": [],
        "reviews": [],
        "gate_results": {},
        "owner_signoff": {"required": True, "status": "pending"},
        "outcome": None,
        "delivered_at": None,
        "last_error": None,
        "created_at": created,
        "updated_at": created,
    }


def can_transition(current: str, target: str) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def transition(
    state: dict,
    target: str,
    *,
    now_iso: str,
    expected_revision: int | None = None,
    event: str = "",
) -> dict:
    """Apply a validated state transition in place and return ``state``.

    Raises :class:`StateTransitionError` for unknown targets, illegal
    transitions, resume-state mismatches, or a stale ``expected_revision``.
    """

    current = state.get("state")
    if target not in STATES:
        raise StateTransitionError(f"unknown target state: {target!r}")
    if current not in ALLOWED_TRANSITIONS:
        raise StateTransitionError(f"unknown current state: {current!r}")
    if expected_revision is not None and int(expected_revision) != int(state.get("state_revision", 0)):
        raise StateTransitionError(
            f"revision conflict: expected {expected_revision}, actual {state.get('state_revision')}"
        )
    if target not in ALLOWED_TRANSITIONS[current]:
        raise StateTransitionError(f"illegal transition: {current} -> {target}" + (f" ({event})" if event else ""))
    if current == "PAUSED" and target not in {"CANCELLED", "EXHAUSTED"}:
        resume_state = state.get("resume_state")
        if target != resume_state:
            raise StateTransitionError(f"illegal resume: PAUSED can only resume to {resume_state!r}, got {target!r}")
    if target == "PAUSED" and current in ACTIVE_STATES:
        if state.get("resume_state") != current:
            raise StateTransitionError("entering PAUSED requires resume_state == current state")
    state["state"] = target
    state["state_revision"] = int(state.get("state_revision", 0)) + 1
    state["updated_at"] = now_iso
    return state
