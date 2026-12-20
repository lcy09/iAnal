"""Python Controller for iAnal: state machine, gates, export and recovery.

The Controller is the only writer of run state and exports.  LLM agents (P3)
never mutate state directly; they submit artifacts/reviews through this class,
and every transition is guarded by deterministic gates + budget checks.
"""

from __future__ import annotations

import csv
import io
import json
import re
import secrets
import shutil
import time
from pathlib import Path

from ..tools import evidence as evidence_tool
from ..tools import report as report_tool
from . import artifacts
from . import budget as budget_mod
from . import gates
from . import inputs as inputs_mod
from . import manifest as manifest_mod
from . import recovery
from . import state as state_mod
from . import updates
from .artifacts import (
    atomic_write_json,
    atomic_write_text,
    canonical_json,
    read_json,
    sha256_file,
    sha256_hex,
    utc_now_iso,
)
from .errors import (
    BudgetExhausted,
    CandidateFreezeError,
    ConflictError,
    GateRejected,
    InputChangedError,
    NotFoundError,
    RecoveryError,
    StateTransitionError,
    ValidationError,
)
from .store import RunStore

_PUBLIC_FINDING_KEYS = (
    "finding_id", "gate", "source", "status", "severity", "category", "language",
    "location", "observation", "evidence_refs", "required_fix", "acceptance_check", "code",
)


class Controller:
    def __init__(self, root: str | Path, *, store: RunStore | None = None, clock=None):
        self.root = Path(root)
        self.store = store or RunStore(self.root)
        self.clock = clock or time.time

    # ------------------------------------------------------------------ helpers
    def _now(self) -> float:
        return float(self.clock())

    def _now_iso(self) -> str:
        return utc_now_iso(self._now())

    def _modify(self, state: dict) -> None:
        state["updated_at"] = self._now_iso()

    def _sync_attempts(self, state: dict) -> None:
        state["attempts"] = dict((state.get("budgets") or {}).get("step_attempts") or {})

    def _finding(
        self,
        gate: str | None,
        code: str,
        observation: str,
        *,
        severity: str = "BLOCKER",
        category: str = "workflow",
        language: str = "n/a",
        artifact: str = "workflow",
        anchor: str = "",
        required_fix: str = "repair the issue and resubmit the candidate",
        acceptance_check: str = "the workflow gate passes after repair",
        finding_id: str | None = None,
        source: str = "gate",
        evidence_refs: list | None = None,
    ) -> dict:
        return {
            "finding_id": finding_id or f"{gate or 'WF'}-{secrets.token_hex(3)}",
            "gate": gate,
            "source": source,
            "status": "open",
            "severity": severity,
            "category": category,
            "language": language,
            "location": {"artifact": artifact, "anchor": anchor},
            "observation": observation,
            "evidence_refs": list(evidence_refs or []),
            "required_fix": required_fix,
            "acceptance_check": acceptance_check,
            "code": code,
        }

    def _public_finding(self, f: dict) -> dict:
        loc = f.get("location")
        return {
            "finding_id": f.get("finding_id"),
            "gate": f.get("gate"),
            "source": f.get("source", "gate"),
            "status": f.get("status", "open"),
            "severity": f.get("severity"),
            "category": f.get("category"),
            "language": f.get("language"),
            "location": loc if isinstance(loc, dict) else {"artifact": str(loc or ""), "anchor": ""},
            "observation": f.get("observation", ""),
            "evidence_refs": list(f.get("evidence_refs") or []),
            "required_fix": f.get("required_fix", ""),
            "acceptance_check": f.get("acceptance_check", ""),
            "code": f.get("code", ""),
        }

    def _summary(self, state: dict) -> dict:
        """Public state summary: no absolute paths, no secrets."""

        budgets = budget_mod.snapshot(state.get("budgets") or {})
        open_f = [self._public_finding(f) for f in (state.get("open_findings") or []) if isinstance(f, dict)]
        by_sev: dict[str, int] = {}
        for f in open_f:
            sev = str(f.get("severity") or "UNKNOWN")
            by_sev[sev] = by_sev.get(sev, 0) + 1
        cand = state.get("candidate")
        cand_pub = None
        if isinstance(cand, dict):
            cand_pub = {k: cand.get(k) for k in ("candidate_id", "candidate_hash", "round", "evidence_set_hash", "created_at") if k in cand}
        gate_pub = {}
        for gid, gr in (state.get("gate_results") or {}).items():
            if isinstance(gr, dict):
                gate_pub[gid] = {"status": gr.get("status"), "finding_count": len(gr.get("findings") or []), "checked_at": gr.get("checked_at")}
        update_pub = None
        if isinstance(state.get("update"), dict):
            u = state["update"]
            update_pub = {k: u.get(k) for k in ("event_id", "event_type", "event_natural_key", "event_title", "published_at", "available_at", "trigger_key", "parent_run_id", "invalidation") if k in u}
        return {
            "run_id": state.get("run_id"),
            "request_type": state.get("run_type"),
            "run_type": state.get("run_type"),
            "parent_run_id": state.get("parent_run_id"),
            "mode": state.get("mode", "LIVE"),
            "state": state.get("state"),
            "status": state.get("state"),
            "round": state.get("round", 0),
            "state_revision": state.get("state_revision", 0),
            "current_step": state.get("current_step"),
            "substep": state.get("substep"),
            "as_of": state.get("as_of"),
            "candidate": cand_pub,
            "clean_streak": state.get("clean_streak", 0),
            "pause_requested": bool(state.get("pause_requested")),
            "resume_state": state.get("resume_state"),
            "next_step": state.get("next_step"),
            "budgets": budgets,
            "findings_summary": {
                "open_count": len(open_f),
                "blocking_open": sum(1 for f in open_f if f.get("severity") in {"BLOCKER", "MAJOR"}),
                "by_severity": by_sev,
                "known_limitations": len(state.get("known_limitations") or []),
            },
            "open_findings": open_f[:50],
            "known_limitations": list(state.get("known_limitations") or []),
            "gate_results": gate_pub,
            "review_count": len(state.get("reviews") or []),
            "owner_signoff": state.get("owner_signoff"),
            "outcome": state.get("outcome"),
            "last_error": state.get("last_error"),
            "update": update_pub,
            "created_at": state.get("created_at"),
            "updated_at": state.get("updated_at"),
            "paused_at": state.get("paused_at"),
            "delivered_at": state.get("delivered_at"),
        }

    def _persist(self, state: dict, event: str | None = None, data: dict | None = None, *, trace: bool = True, backup: bool = True) -> None:
        self._modify(state)
        self.store.save_state(state["run_id"], state, backup_current=backup)
        if trace:
            self.store.append_trace(state["run_id"], event or "checkpoint", data or {})

    def _inputs_for_state(self, state: dict) -> inputs_mod.SubjectInputs:
        for_update = state.get("run_type") == "update"
        try:
            inputs = inputs_mod.load_subject_inputs(self.root, for_update=for_update)
        except Exception as exc:
            raise InputChangedError(f"cannot load frozen inputs: {exc}", code="inputs_unavailable") from exc
        mismatches = []
        if state.get("brief_hash") != inputs.brief_hash:
            mismatches.append("brief_hash")
        if state.get("config_hash") != inputs.config_hash:
            mismatches.append("config_hash")
        if state.get("data_manifest_hash") != inputs.data_manifest_hash:
            mismatches.append("data_manifest_hash")
        if for_update and state.get("update_manifest_hash") != inputs.update_manifest_hash:
            mismatches.append("update_manifest_hash")
        if mismatches:
            raise InputChangedError("frozen inputs changed since run creation: " + ", ".join(mismatches))
        return inputs

    def _current_input_hashes(self, *, for_update: bool) -> dict:
        inp = inputs_mod.load_subject_inputs(self.root, for_update=for_update)
        return {
            "brief_hash": inp.brief_hash,
            "config_hash": inp.config_hash,
            "data_manifest_hash": inp.data_manifest_hash,
            "update_manifest_hash": inp.update_manifest_hash,
        }

    def _find_by_request_id(self, request_id: str, request_type: str | None = None) -> str | None:
        if not request_id:
            return None
        for rid in self.store.list_run_ids():
            try:
                st = self.store.load_state(rid)
            except Exception:
                continue
            if st.get("request_id") == request_id and (request_type is None or st.get("run_type") == request_type):
                return rid
        return None

    # ------------------------------------------------------------------ create
    def create_run(
        self,
        *,
        company_id: str = "ianal",
        request_type: str = "initiation",
        parent_run_id: str | None = None,
        event_id: str | None = None,
        trigger_key: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        if request_type not in {"initiation", "update"}:
            raise ValidationError("request_type must be 'initiation' or 'update'")
        now = self._now()
        iso = self._now_iso()
        with self.store.lock:
            if request_id:
                existing_id = self._find_by_request_id(request_id, request_type)
                if existing_id:
                    st = self.store.load_state(existing_id)
                    return {"run_id": existing_id, "existing": True, "state": self._summary(st)}

            if request_type == "initiation":
                gate, inputs = gates.validate_inputs(self.root, for_update=False, now_iso=iso)
                if gate["status"] != "pass" or inputs is None:
                    raise GateRejected("input gate G-IN-01 failed", findings=gate["findings"], details={"gate_id": "G-IN-01"})
                if company_id != inputs.company_id:
                    raise GateRejected(
                        f"company_id {company_id!r} does not match frozen company {inputs.company_id!r}",
                        findings=[self._finding("G-IN-01", "IN_COMPANY_ID", f"company_id {company_id!r} != {inputs.company_id!r}", category="input")],
                    )
                run_id = self.store.new_run_id(now)
                limits = budget_mod.normalize_limits(inputs.limits)
                state = state_mod.new_state(
                    run_id=run_id,
                    request_id=request_id or f"req-{secrets.token_hex(4)}",
                    run_type="initiation",
                    as_of=inputs.as_of,
                    brief_hash=inputs.brief_hash,
                    config_hash=inputs.config_hash,
                    data_manifest_hash=inputs.data_manifest_hash,
                    limits=limits,
                    template_version=str(inputs.config.get("template_version", "memo-zh-en-v1")),
                    prompt_version=inputs_mod.PROMPT_VERSION,
                    package_version=inputs_mod.PACKAGE_VERSION,
                    project_id=inputs.project_id,
                    company_id=inputs.company_id,
                    now_ts=now,
                    created_at=iso,
                )
                state["gate_results"]["G-IN-01"] = gate
                state["gate_results"]["G-UPD-01"] = {
                    "gate_id": "G-UPD-01",
                    "status": "pass",
                    "findings": [],
                    "checked_at": iso,
                    "note": "initiation run: no update event involved",
                }
                self.store.init_run(state)
                self.store.append_trace(run_id, "run_created", {"run_type": "initiation", "as_of": inputs.as_of, "round": 0}, ts=iso)
                return {"run_id": run_id, "existing": False, "state": self._summary(state)}

            # ------------------------------------------------------------- update
            gate, inputs = gates.validate_inputs(self.root, for_update=True, now_iso=iso)
            if gate["status"] != "pass" or inputs is None:
                raise GateRejected("input gate G-IN-01 failed", findings=gate["findings"], details={"gate_id": "G-IN-01"})
            um = updates.load_update_manifest(self.root)
            ugate = gates.gate_update(um, self.root, project_id=inputs.project_id, now_iso=iso)
            if ugate["status"] != "pass":
                raise GateRejected("update gate G-UPD-01 failed", findings=ugate["findings"], details={"gate_id": "G-UPD-01"})
            ev = updates.event_info(um)
            calc_key = updates.compute_trigger_key(
                inputs.project_id, str(ev["event_type"]), str(ev["event_natural_key"]), str(ev["available_at"]), str(ev["payload_sha256"])
            )
            if trigger_key is not None and trigger_key != calc_key:
                raise GateRejected(
                    "trigger_key does not match the frozen update event",
                    findings=[self._finding("G-UPD-01", "UPD_TRIGGER_MISMATCH", "provided trigger_key differs from the recomputed event trigger_key", category="update", artifact="data/updates/moore_2026q3/manifest.json", anchor="trigger_key")],
                )
            if event_id is not None and ev.get("event_id") and event_id != ev.get("event_id"):
                raise GateRejected(
                    "event_id does not match the frozen update event",
                    findings=[self._finding("G-UPD-01", "UPD_EVENT_ID", f"event_id {event_id!r} != {ev.get('event_id')!r}", category="update", artifact="data/updates/moore_2026q3/manifest.json", anchor="event_id")],
                )
            existing_id = self.store.get_run_by_trigger(calc_key)
            if existing_id:
                existing_state = self.store.load_state(existing_id)
                if (existing_state.get("update") or {}).get("trigger_key") == calc_key:
                    return {"run_id": existing_id, "existing": True, "state": self._summary(existing_state)}
            if company_id != inputs.company_id:
                raise GateRejected(
                    f"company_id {company_id!r} does not match frozen company {inputs.company_id!r}",
                    findings=[self._finding("G-UPD-01", "UPD_COMPANY_ID", f"company_id {company_id!r} != {inputs.company_id!r}", category="update")],
                )
            if not parent_run_id:
                raise GateRejected(
                    "update run requires parent_run_id of the delivered initial run",
                    findings=[self._finding("G-UPD-01", "UPD_PARENT_REQUIRED", "parent_run_id missing for update run", category="update", artifact="request", anchor="parent_run_id")],
                )
            if not self.store.exists(parent_run_id):
                raise NotFoundError(f"parent run not found: {parent_run_id}", code="parent_not_found")
            parent = self.store.load_state(parent_run_id)
            if parent.get("state") != "DELIVERED" or parent.get("run_type") != "initiation":
                raise GateRejected(
                    "parent run must be a DELIVERED initiation run",
                    findings=[self._finding("G-UPD-01", "UPD_PARENT_STATE", f"parent run {parent_run_id} is {parent.get('state')} / {parent.get('run_type')}", category="update", artifact="request", anchor="parent_run_id")],
                )
            invalidation = updates.invalidation_plan(
                str(ev.get("event_type")), inputs.config, event_natural_key=ev.get("event_natural_key"), risk_disclosure_changed=False
            )
            run_id = self.store.new_run_id(now)
            limits = budget_mod.normalize_limits(inputs.limits)
            update_meta = {
                "event_id": ev.get("event_id"),
                "event_type": ev.get("event_type"),
                "event_natural_key": ev.get("event_natural_key"),
                "event_title": ev.get("event_title"),
                "published_at": ev.get("published_at"),
                "available_at": ev.get("available_at"),
                "payload_sha256": ev.get("payload_sha256"),
                "trigger_key": calc_key,
                "parent_run_id": parent_run_id,
                "invalidation": invalidation,
                "update_source_ids": list(inputs.update_source_ids),
            }
            state = state_mod.new_state(
                run_id=run_id,
                request_id=request_id or f"req-{secrets.token_hex(4)}",
                run_type="update",
                as_of=inputs.as_of,
                brief_hash=inputs.brief_hash,
                config_hash=inputs.config_hash,
                data_manifest_hash=inputs.data_manifest_hash,
                update_manifest_hash=inputs.update_manifest_hash,
                parent_run_id=parent_run_id,
                update=update_meta,
                limits=limits,
                template_version=str(inputs.config.get("template_version", "memo-zh-en-v1")),
                prompt_version=inputs_mod.PROMPT_VERSION,
                package_version=inputs_mod.PACKAGE_VERSION,
                project_id=inputs.project_id,
                company_id=inputs.company_id,
                now_ts=now,
                created_at=iso,
            )
            state["gate_results"]["G-IN-01"] = gate
            state["gate_results"]["G-UPD-01"] = ugate
            self.store.init_run(state)
            self.store.register_trigger(calc_key, run_id)
            self.store.append_trace(run_id, "run_created", {"run_type": "update", "as_of": inputs.as_of, "parent_run_id": parent_run_id, "trigger_key": calc_key, "invalidation": invalidation}, ts=iso)
            return {"run_id": run_id, "existing": False, "state": self._summary(state)}

    # ------------------------------------------------------------- transitions
    def _exhaust_inplace(self, state: dict, violations: list[str], *, outcome: str = "EXHAUSTED_BUDGET", at_step: str | None = None) -> None:
        """Mark active run EXHAUSTED (in place; caller persists)."""

        ledger = state["budgets"]
        budget_mod.stop_active(ledger, self._now())
        self._sync_attempts(state)
        state["outcome"] = outcome
        state["pending_work"] = []
        state["current_step"] = at_step or state.get("current_step")
        state["last_error"] = "; ".join(violations) if violations else outcome
        state["pause_requested"] = False
        if state["state"] not in state_mod.TERMINAL_STATES:
            if state["state"] == "PAUSED":
                state["resume_state"] = None
            state_mod.transition(state, "EXHAUSTED", now_iso=self._now_iso(), event="budget_or_round_exhausted")

    def _pause_inplace(self, state: dict, *, next_step: str | None = None) -> None:
        ledger = state["budgets"]
        budget_mod.stop_active(ledger, self._now())
        iso = self._now_iso()
        state["resume_state"] = state["state"]
        state["next_step"] = next_step
        state["paused_at"] = iso
        state["pause_requested"] = False
        state["paused_budget_snapshot"] = budget_mod.snapshot(ledger)
        state_mod.transition(state, "PAUSED", now_iso=iso, event="pause")
        self._sync_attempts(state)

    def start_round(self, run_id: str, *, expected_revision: int | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if state["state"] == "GENERATING" and state["round"] >= 1:
                return self._summary(state)
            if state["state"] != "READY":
                raise StateTransitionError(f"start_round requires READY, got {state['state']}")
            iso = self._now_iso()
            violations = budget_mod.check_boundary(state["budgets"], self._now(), next_round=1)
            if violations:
                self._exhaust_inplace(state, violations, outcome="EXHAUSTED_BUDGET", at_step="start")
                self._persist(state, "budget_exhausted", {"violations": violations})
                raise BudgetExhausted(violations)
            budget_mod.start_round(state["budgets"], 1)
            state["round"] = 1
            state["current_step"] = None
            state["substep"] = None
            self._sync_attempts(state)
            state_mod.transition(state, "GENERATING", now_iso=iso, event="start_round")
            self._persist(state, "round_started", {"round": 1})
            return self._summary(state)

    def begin_step(self, run_id: str, step: str, *, expected_revision: int | None = None) -> dict:
        if step not in state_mod.STEPS:
            raise ValidationError(f"unknown step: {step!r}")
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if step == "reviewer":
                if state["state"] != "REVIEWING":
                    raise StateTransitionError(f"step reviewer requires REVIEWING, got {state['state']}")
            elif state["state"] != "GENERATING":
                raise StateTransitionError(f"step {step} requires GENERATING, got {state['state']}")
            now = self._now()
            iso = self._now_iso()
            if state.get("pause_requested"):
                self._pause_inplace(state, next_step=step)
                self._persist(state, "paused", {"resume_state": state["resume_state"], "next_step": step})
                return self._summary(state)
            violations = budget_mod.check_boundary(state["budgets"], now, next_step=step)
            if violations:
                self._exhaust_inplace(state, violations, outcome="EXHAUSTED_BUDGET", at_step=step)
                self._persist(state, "budget_exhausted", {"violations": violations, "step": step})
                raise BudgetExhausted(violations)
            n = budget_mod.record_attempt(state["budgets"], step)
            self._sync_attempts(state)
            state["current_step"] = step
            state["substep"] = step if step in {"evidence", "model", "draft"} else None
            state["state_revision"] = int(state.get("state_revision", 0)) + 1
            self._persist(state, "step_started", {"step": step, "round": state["round"], "attempt": n})
            return self._summary(state)

    def checkpoint(self, run_id: str, *, next_step: str | None = None, expected_revision: int | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            iso = self._now_iso()
            if state.get("pause_requested") and state["state"] in state_mod.ACTIVE_STATES:
                self._pause_inplace(state, next_step=next_step)
                self._persist(state, "paused", {"resume_state": state["resume_state"], "next_step": next_step})
                return self._summary(state)
            budget_mod.accrue_active(state["budgets"], self._now())
            self._persist(state, "checkpoint", {"state": state["state"], "next_step": next_step, "round": state["round"]})
            return self._summary(state)

    def request_pause(self, run_id: str) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state["state"] in state_mod.TERMINAL_STATES:
                raise ConflictError(f"cannot pause a terminal run ({state['state']})", code="terminal_state")
            if state["state"] == "PAUSED" or state.get("pause_requested"):
                raise ConflictError("run is already paused or pause has been requested", code="already_paused")
            state["pause_requested"] = True
            iso = self._now_iso()
            if state["state"] in {"READY", "AWAITING_APPROVAL"}:
                # no in-flight step: safe to pause right away
                self._pause_inplace(state, next_step=state.get("current_step"))
                self._persist(state, "paused", {"resume_state": state["resume_state"], "next_step": state.get("next_step")})
            else:
                self._persist(state, "pause_requested", {"state": state["state"]})
            return self._summary(state)

    def resume(self, run_id: str) -> dict:
        with self.store.lock:
            if not self.store.exists(run_id):
                raise NotFoundError(f"run not found: {run_id}", code="run_not_found")
            state_hint = None
            try:
                state_hint = self.store.load_state(run_id)
            except (ConflictError, NotFoundError):
                state_hint = None
            if state_hint is not None and state_hint.get("state") != "PAUSED":
                raise ConflictError(f"run is not paused (state={state_hint.get('state')})", code="not_paused")
            expected = None
            if state_hint is not None:
                try:
                    expected = self._current_input_hashes(for_update=state_hint.get("run_type") == "update")
                except Exception:
                    expected = None
            report = recovery.reconcile_run(self.store, run_id, expected_input_hashes=expected)
            if not report.get("ok"):
                # keep PAUSED (do not modify the corrupted/unsafe run)
                raise RecoveryError(report)
            recovered = report["state"]
            assert isinstance(recovered, dict)
            if state_hint is None and recovered.get("state") in state_mod.TERMINAL_STATES:
                raise ConflictError(f"cannot resume a terminal run ({recovered.get('state')})", code="not_paused")
            now = self._now()
            iso = self._now_iso()
            ledger = recovered["budgets"]
            # If state.json was corrupt and we fell back to backup, repair state.json first.
            if report.get("state_source") == "state.bak.json":
                self.store.save_state(run_id, recovered, backup_current=False)
                try:
                    if self.store.trace_path(run_id).is_file():
                        pass
                except Exception:
                    pass
            was_paused = recovered.get("state") == "PAUSED"
            if was_paused:
                target = recovered.get("resume_state")
                if target not in state_mod.ACTIVE_STATES:
                    report["issues"] = list(report.get("issues") or []) + [f"invalid resume_state: {target!r}"]
                    report["ok"] = False
                    report["status"] = "inconsistent"
                    raise RecoveryError(report)
                state_mod.transition(recovered, target, now_iso=iso, event="resume")
            else:
                target = recovered.get("state")
                if target not in state_mod.ACTIVE_STATES:
                    raise ConflictError(f"cannot resume from state {target!r}", code="not_paused")
                recovered["state_revision"] = int(recovered.get("state_revision", 0)) + 1
            # If a trailing partial trace line was ignored, drop it now so appends work.
            if (report.get("trace") or {}).get("partial_tail"):
                recovery.repair_trace_tail(self.store, run_id, {"trace": {"ok": (report.get("trace") or {}).get("ok"), "partial_tail": True, "valid_entries": self._valid_trace_entries(report)}})
            recovered["resume_state"] = None
            recovered["next_step"] = None
            recovered["paused_at"] = None
            recovered["pause_requested"] = False
            budget_mod.start_active(ledger, now)
            recovered["paused_budget_snapshot"] = None
            recovered["updated_at"] = iso
            self._sync_attempts(recovered)
            self.store.save_state(run_id, recovered, backup_current=True)
            self.store.append_trace(run_id, "resumed", {"resumed_to": target, "recovery_report": report.get("report_file"), "state_source": report.get("state_source")})
            return self._summary(recovered)

    def _valid_trace_entries(self, report: dict) -> list[dict]:
        # trace.valid_entries is intentionally not serialized in the saved report;
        # re-read the run's trace and keep the verified prefix.
        run_id = report.get("run_id")
        trace = report.get("trace") or {}
        if not run_id:
            return []
        rdir = self.store.run_dir(run_id)
        raw = (rdir / "trace.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
        entries = []
        for line in raw[: int(trace.get("entries") or 0)]:
            try:
                entries.append(json.loads(line))
            except Exception:
                break
        return entries

    def cancel(self, run_id: str) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state["state"] in state_mod.TERMINAL_STATES:
                raise ConflictError(f"cannot cancel a terminal run ({state['state']})", code="terminal_state")
            iso = self._now_iso()
            budget_mod.stop_active(state["budgets"], self._now())
            state["pause_requested"] = False
            state["outcome"] = "CANCELLED_BY_OWNER"
            state_mod.transition(state, "CANCELLED", now_iso=iso, event="cancel")
            self._persist(state, "cancelled", {"by": "Owner"})
            return self._summary(state)

    # ----------------------------------------------------- candidate + review
    def write_work_file(self, run_id: str, round_no: int, relpath: str, content) -> str:
        """Write a Researcher artifact into ``work/round-XX/`` (pipeline helper)."""

        if not manifest_mod.is_safe_relative_path(relpath):
            raise ValidationError(f"unsafe work file path: {relpath!r}")
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state["state"] != "GENERATING":
                raise StateTransitionError(f"cannot write work files in state {state['state']}")
            if int(round_no) != int(state["round"]):
                raise StateTransitionError(f"round mismatch: writing round {round_no}, current round {state['round']}")
            work_dir = artifacts.candidate_work_dir(self.store.run_dir(run_id), round_no)
            target = work_dir / relpath
            target_resolved = target.resolve()
            try:
                target_resolved.relative_to(work_dir.resolve())
            except ValueError as exc:
                raise ValidationError(f"work file path escapes round directory: {relpath!r}") from exc
            if isinstance(content, (dict, list)):
                atomic_write_json(target, content)
            elif isinstance(content, str):
                atomic_write_text(target, content)
            elif isinstance(content, (bytes, bytearray)):
                artifacts.atomic_write_bytes(target, bytes(content))
            else:
                raise ValidationError("unsupported work file content type")
            return relpath

    def freeze_candidate(self, run_id: str, *, expected_revision: int | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if state["state"] != "GENERATING":
                raise StateTransitionError(f"freeze_candidate requires GENERATING, got {state['state']}")
            inputs = self._inputs_for_state(state)
            now = self._now()
            iso = self._now_iso()
            ledger = state["budgets"]
            violations = budget_mod.check_boundary(ledger, now)
            if violations:
                self._exhaust_inplace(state, violations, outcome="EXHAUSTED_BUDGET", at_step="freeze")
                self._persist(state, "budget_exhausted", {"violations": violations})
                raise BudgetExhausted(violations)
            round_no = int(state["round"] or 1)
            rdir = self.store.run_dir(run_id)
            try:
                meta = artifacts.freeze_candidate(rdir, round_no, frozen_at=iso)
            except FileNotFoundError as exc:
                f = self._finding(
                    None, "CAND_MISSING_ARTIFACTS", str(exc), category="candidate", artifact=f"runs/<run>/work/round-{round_no:02d}",
                    anchor="required candidate files", required_fix="complete evidence, model, draft.zh.md and draft.en.md outputs before freezing",
                    acceptance_check="all five required candidate files exist in work/round-XX",
                )
                self.store.append_trace(run_id, "candidate_freeze_failed", {"round": round_no, "reason": str(exc)}, ts=iso)
                raise CandidateFreezeError(str(exc), findings=[f]) from exc
            cdir = artifacts.candidate_frozen_dir(rdir, meta["candidate_id"])
            evidence_doc = read_json(cdir / "evidence.json")
            assumptions_doc = read_json(cdir / "assumptions.json")
            model_outputs = read_json(cdir / "model" / "outputs.json")
            drafts = {
                "zh": (cdir / "draft.zh.md").read_text(encoding="utf-8"),
                "en": (cdir / "draft.en.md").read_text(encoding="utf-8"),
            }
            results = gates.run_candidate_gates(inputs, evidence_doc, assumptions_doc, model_outputs, drafts, now_iso=iso)
            state["gate_results"].update(results)
            failed_ids = [gid for gid, res in results.items() if res["status"] != "pass"]
            gate_findings = [f for gid in failed_ids for f in results[gid]["findings"]]
            if gate_findings:
                state["findings"].extend(gate_findings)
                state["findings"] = state["findings"][-500:]
                state["open_findings"] = gate_findings
                state["repair_packet"] = gate_findings
                state["clean_streak"] = 0
                state["candidate"] = None
                next_round = round_no + 1
                max_rounds = int(ledger["limits"]["max_rounds"])
                viol = budget_mod.check_boundary(ledger, now, next_round=next_round)
                if not viol and next_round > max_rounds:
                    viol = [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"]
                if viol or next_round > max_rounds:
                    self._exhaust_inplace(state, viol or [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"], outcome="EXHAUSTED_GATE_FAILURES", at_step="freeze")
                    self._persist(state, "candidate_rejected_exhausted", {"round": round_no, "failed_gates": failed_ids, "findings": len(gate_findings)})
                    return {"status": "exhausted", "findings": gate_findings, "failed_gates": failed_ids, "state": self._summary(state)}
                budget_mod.start_round(ledger, next_round)
                state["round"] = next_round
                state["attempts"] = {}
                state["current_step"] = None
                state["substep"] = None
                state["state_revision"] = int(state.get("state_revision", 0)) + 1
                self._persist(state, "candidate_gate_failed_next_round", {"failed_gates": failed_ids, "findings": len(gate_findings), "next_round": next_round})
                return {"status": "repair_required", "round": next_round, "findings": gate_findings, "failed_gates": failed_ids, "state": self._summary(state)}
            # all deterministic gates passed
            ev_hash = evidence_tool.evidence_set_hash(evidence_doc)
            prev_open = state.get("open_findings") or []
            for old in prev_open:
                if isinstance(old, dict):
                    state["resolved_findings"].append({**old, "status": "resolved", "resolved_at": iso})
            state["resolved_findings"] = state["resolved_findings"][-500:]
            state["open_findings"] = []
            state["repair_packet"] = None
            state["clean_streak"] = 0  # a new candidate always resets the clean streak
            state["candidate"] = {
                "candidate_id": meta["candidate_id"],
                "candidate_hash": meta["candidate_hash"],
                "round": round_no,
                "evidence_set_hash": ev_hash,
                "created_at": meta.get("created_at", iso),
            }
            state["current_step"] = "reviewer"
            state["substep"] = None
            state_mod.transition(state, "REVIEWING", now_iso=iso, event="candidate_frozen")
            self._persist(state, "candidate_frozen", {"candidate_id": meta["candidate_id"], "candidate_hash": meta["candidate_hash"], "round": round_no, "evidence_set_hash": ev_hash})
            return {"status": "in_review", "candidate": dict(state["candidate"]), "failed_gates": [], "findings": [], "state": self._summary(state)}

    def _normalize_review_findings(self, review: dict) -> list[dict]:
        out = []
        for f in review.get("findings") or []:
            if not isinstance(f, dict):
                continue
            out.append({
                "finding_id": str(f.get("finding_id")),
                "gate": None,
                "source": "reviewer",
                "status": "open",
                "severity": f.get("severity"),
                "category": f.get("category"),
                "language": f.get("language"),
                "location": f.get("location"),
                "observation": f.get("observation", ""),
                "evidence_refs": list(f.get("evidence_refs") or []),
                "required_fix": f.get("required_fix", ""),
                "acceptance_check": f.get("acceptance_check", ""),
                "code": "",
                "report_id": review.get("report_id"),
            })
        return out

    def _quarantine_review(self, state: dict, review, findings: list[dict], *, reason: str, now_iso: str) -> str | None:
        run_id = state["run_id"]
        if review is None:
            return None
        fname = f"round-{int(state['round']):02d}-{secrets.token_hex(3)}.json"
        payload = {"run_id": run_id, "round": state["round"], "reason": reason, "findings": findings, "received_at": now_iso, "review": review}
        path = self.store.write_quarantine(run_id, fname, payload)
        return path.relative_to(self.store.run_dir(run_id)).as_posix()

    def submit_review(self, run_id: str, review, *, expected_revision: int | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if state["state"] != "REVIEWING":
                raise StateTransitionError(f"submit_review requires REVIEWING, got {state['state']}")
            if not isinstance(state.get("candidate"), dict):
                raise StateTransitionError("no frozen candidate to review")
            inputs = self._inputs_for_state(state)
            now = self._now()
            iso = self._now_iso()
            ledger = state["budgets"]
            gate = gates.gate_review(review, inputs, state, now_iso=iso)
            if gate["status"] != "pass":
                findings = gate["findings"]
                qrel = self._quarantine_review(state, review, findings, reason="G-RPT-01 failed", now_iso=iso)
                state["gate_results"]["G-RPT-01"] = gate
                state["state_revision"] = int(state.get("state_revision", 0)) + 1
                self._persist(state, "review_quarantined", {"round": state["round"], "quarantine_file": qrel, "missing": review is None, "findings": len(findings)})
                return {"status": "missing_report" if review is None else "quarantined", "review_valid": False, "findings": findings, "quarantine_file": qrel, "state": self._summary(state)}
            # duplicate valid report for the same report_id
            duplicate = any(
                review.get("report_id") and r.get("report_id") == review.get("report_id")
                for r in state.get("reviews", [])
            )
            if duplicate:
                finding = self._finding("G-RPT-01", "RPT_DUPLICATE", f"duplicate or stale review report {review.get('report_id')!r} for round {state['round']}", category="review", artifact="review.json", anchor="report_id", required_fix="submit only one valid report per round/candidate")
                qrel = self._quarantine_review(state, review, [finding], reason="duplicate/stale review report", now_iso=iso)
                state["state_revision"] = int(state.get("state_revision", 0)) + 1
                self._persist(state, "review_quarantined_duplicate", {"round": state["round"], "quarantine_file": qrel})
                return {"status": "quarantined", "review_valid": False, "findings": [finding], "quarantine_file": qrel, "state": self._summary(state)}
            # valid report: persist under runs/<run>/reviews/round-XX/review.json
            round_no = int(state["round"])
            rdir = self.store.run_dir(run_id)
            rel_review = f"reviews/round-{round_no:02d}/review.json"
            atomic_write_json(rdir / rel_review, review)
            norm_findings = self._normalize_review_findings(review)
            blocking = gates.blocking_findings(norm_findings, inputs.config)
            nonblocking = gates.nonblocking_findings(norm_findings, inputs.config)
            ctx = state["candidate"]
            clean = review.get("verdict") == "clean" and not blocking
            rev_summary = {
                "round": round_no,
                "report_id": review.get("report_id"),
                "reviewer_role": review.get("reviewer_role"),
                "verdict": review.get("verdict"),
                "clean": bool(clean),
                "candidate_id": ctx.get("candidate_id"),
                "candidate_hash": ctx.get("candidate_hash"),
                "open_blocking": len(blocking),
                "open_minor": len(nonblocking),
                "file": rel_review,
                "received_at": iso,
            }
            state["reviews"].append(rev_summary)
            state["gate_results"]["G-RPT-01"] = gate

            if blocking or review.get("verdict") != "clean":
                state["findings"].extend(norm_findings)
                state["findings"] = state["findings"][-500:]
                state["open_findings"] = norm_findings
                state["repair_packet"] = norm_findings
                state["clean_streak"] = 0
                state["candidate"] = None
                next_round = round_no + 1
                max_rounds = int(ledger["limits"]["max_rounds"])
                viol = budget_mod.check_boundary(ledger, now, next_round=next_round)
                if not viol and next_round > max_rounds:
                    viol = [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"]
                if viol or next_round > max_rounds:
                    self._exhaust_inplace(state, viol or [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"], outcome="EXHAUSTED_REVIEW_FINDINGS", at_step="review")
                    self._persist(state, "review_findings_exhausted", {"round": round_no, "findings": len(norm_findings)})
                    return {"status": "exhausted", "review_valid": True, "findings": norm_findings, "blocking_count": len(blocking), "state": self._summary(state)}
                budget_mod.start_round(ledger, next_round)
                state["round"] = next_round
                state["attempts"] = {}
                state["current_step"] = None
                state["substep"] = None
                state_mod.transition(state, "GENERATING", now_iso=iso, event="review_findings_repair")
                self._persist(state, "review_findings_repair", {"round": next_round, "blocking": len(blocking), "findings": len(norm_findings)})
                return {"status": "repair_required", "review_valid": True, "round": next_round, "findings": norm_findings, "blocking_count": len(blocking), "state": self._summary(state)}

            # clean valid report
            state["clean_streak"] = int(state.get("clean_streak", 0)) + 1
            for old in state.get("open_findings") or []:
                if isinstance(old, dict):
                    state["resolved_findings"].append({**old, "status": "resolved", "resolved_at": iso})
            state["resolved_findings"] = state["resolved_findings"][-500:]
            state["open_findings"] = nonblocking  # MINOR/NOTE only (none blocking)
            state["known_limitations"] = [
                {
                    "finding_id": f.get("finding_id"),
                    "severity": f.get("severity"),
                    "category": f.get("category"),
                    "language": f.get("language"),
                    "location": f.get("location"),
                    "observation": f.get("observation"),
                }
                for f in nonblocking
            ]
            state["repair_packet"] = None
            required = int((inputs.config.get("policy") or {}).get("required_clean_reviews", 1))
            if state["clean_streak"] >= required:
                state["current_step"] = "approval"
                state["substep"] = None
                state_mod.transition(state, "AWAITING_APPROVAL", now_iso=iso, event="clean_review")
                self._persist(state, "clean_review_awaiting_approval", {"round": round_no, "report_id": review.get("report_id"), "clean_streak": state["clean_streak"], "known_limitations": len(nonblocking)})
                return {"status": "awaiting_approval", "review_valid": True, "clean_streak": state["clean_streak"], "known_limitations": len(nonblocking), "state": self._summary(state)}
            state["state_revision"] = int(state.get("state_revision", 0)) + 1
            self._persist(state, "clean_review_recorded", {"round": round_no, "report_id": review.get("report_id"), "clean_streak": state["clean_streak"]})
            return {"status": "clean_recorded", "review_valid": True, "clean_streak": state["clean_streak"], "required": required, "state": self._summary(state)}

    # ------------------------------------------------------------- export/deliver
    def _build_export(self, state: dict, inputs: inputs_mod.SubjectInputs, signoff: dict, *, iso: str) -> tuple[Path, dict]:
        """Assemble deliverables in a staging dir; raises GateRejected on issues."""

        run_id = state["run_id"]
        rdir = self.store.run_dir(run_id)
        cand = state.get("candidate")
        if not isinstance(cand, dict) or not cand.get("candidate_id"):
            raise GateRejected("no frozen candidate to deliver", findings=[self._finding("G-MAN-01", "MAN_NO_CANDIDATE", "no frozen candidate in state", category="manifest")])
        cid = cand["candidate_id"]
        try:
            frozen_meta = artifacts.load_candidate(rdir, cid)
            issues = artifacts.verify_frozen_candidate(rdir, frozen_meta)
        except Exception as exc:
            frozen_meta, issues = {}, [f"candidate not loadable: {exc}"]
        if issues:
            findings = [self._finding("G-MAN-01", "MAN_CANDIDATE_CORRUPT", issue, category="manifest", artifact=f"candidate:{cid}") for issue in issues]
            raise GateRejected("frozen candidate integrity check failed", findings=findings)
        if frozen_meta.get("candidate_hash") != cand.get("candidate_hash"):
            raise GateRejected("candidate hash mismatch between state and frozen candidate", findings=[self._finding("G-MAN-01", "MAN_CANDIDATE_HASH", "state candidate_hash differs from frozen candidate.json", category="manifest")])
        # clean review bound to this candidate
        clean_reviews = [
            r for r in (state.get("reviews") or [])
            if isinstance(r, dict)
            and r.get("clean") is True
            and r.get("round") == state.get("round")
            and r.get("candidate_hash") == cand.get("candidate_hash")
            and r.get("candidate_id") == cid
        ]
        required_clean = int((inputs.config.get("policy") or {}).get("required_clean_reviews", 1))
        if not clean_reviews or int(state.get("clean_streak", 0)) < required_clean:
            raise GateRejected(
                "delivery requires a clean Reviewer report bound to the frozen candidate",
                findings=[self._finding("G-MAN-01", "MAN_NO_CLEAN_REVIEW", "no clean review bound to the current candidate", category="manifest", anchor="reviews")],
            )
        cdir = artifacts.candidate_frozen_dir(rdir, cid)
        evidence_doc = read_json(cdir / "evidence.json")
        outputs = read_json(cdir / "model" / "outputs.json")
        drafts = {"zh": (cdir / "draft.zh.md").read_text(encoding="utf-8"), "en": (cdir / "draft.en.md").read_text(encoding="utf-8")}
        ev_items = evidence_doc.get("evidence_items") if isinstance(evidence_doc, dict) else None
        if not isinstance(ev_items, list):
            raise GateRejected("evidence.json is malformed", findings=[self._finding("G-MAN-01", "MAN_EVIDENCE_MALFORMED", "evidence_items missing in frozen evidence.json", category="manifest")])
        ev_hash = evidence_tool.evidence_set_hash(evidence_doc)
        if cand.get("evidence_set_hash") and ev_hash != cand.get("evidence_set_hash"):
            raise GateRejected("evidence set hash mismatch between state and frozen evidence", findings=[self._finding("G-MAN-01", "MAN_EVIDENCE_HASH", "frozen evidence_set_hash differs from candidate metadata", category="manifest")])

        staging = rdir / "export"
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        (staging / "evidence").mkdir(parents=True, exist_ok=True)
        (staging / "model" / "tables").mkdir(parents=True, exist_ok=True)
        (staging / "reviews").mkdir(parents=True, exist_ok=True)

        # evidence index export
        evidence_export = {
            "schema_version": "1.0",
            "run_id": run_id,
            "as_of": state["as_of"],
            "origin": "public",
            "evidence_set_hash": ev_hash,
            "count": len(ev_items),
            "evidence_items": ev_items,
        }
        atomic_write_json(staging / "evidence" / "index.json", evidence_export)
        # model outputs (byte-identical copy preserves outputs_hash)
        shutil.copyfile(cdir / "model" / "outputs.json", staging / "model" / "outputs.json")
        figures = outputs.get("figures") if isinstance(outputs, dict) else None
        if not isinstance(figures, list):
            figures = []
        figures_by_id = {f.get("figure_id"): f for f in figures if isinstance(f, dict) and f.get("figure_id")}
        tp = outputs.get("target_price") if isinstance(outputs, dict) else None
        if isinstance(tp, dict) and tp.get("figure_id") and tp["figure_id"] not in figures_by_id:
            figures_by_id[tp["figure_id"]] = tp
        # tables -> CSV
        tables = outputs.get("tables") if isinstance(outputs, dict) else None
        tables = tables if isinstance(tables, list) else []
        table_export = []
        table_issues: list[dict] = []
        for t in tables:
            if not isinstance(t, dict):
                continue
            tid = str(t.get("table_id") or "")
            if not re.match(r"^[A-Za-z0-9_-]+$", tid):
                table_issues.append(self._finding("G-MAN-01", "MAN_TABLE_ID", f"invalid table_id {tid!r}", category="manifest", artifact="model/outputs.json", anchor="tables"))
                continue
            cols = t.get("columns") if isinstance(t.get("columns"), list) else []
            rows = t.get("rows") if isinstance(t.get("rows"), list) else []
            buf = io.StringIO(newline="")
            writer = csv.writer(buf)
            writer.writerow([str(c) for c in cols])
            for row in rows:
                if not isinstance(row, list):
                    row = [row]
                out_row = []
                for cell in row:
                    if isinstance(cell, str) and cell in figures_by_id:
                        out_row.append(str(figures_by_id[cell].get("display", cell)))
                    elif isinstance(cell, (int, float)) and not isinstance(cell, bool):
                        # raw numbers are not allowed in tables (G-NUM-02 checks); keep as string for audit
                        out_row.append(str(cell))
                    else:
                        out_row.append("" if cell is None else str(cell))
                writer.writerow(out_row)
            rel = f"model/tables/{tid}.csv"
            atomic_write_text(staging / rel, buf.getvalue())
            table_export.append({"table_id": tid, "file": rel})
        if table_issues:
            raise GateRejected("model tables failed manifest checks", findings=table_issues)
        # memos -> standalone HTML
        for lang, fname in (("zh", "memo.zh.html"), ("en", "memo.en.html")):
            company_name = (inputs.subject or {}).get("name_zh" if lang == "zh" else "name_en") or "Moore Threads"
            meta = {
                "project": inputs.project_id,
                "company_name": company_name,
                "ticker": (inputs.subject or {}).get("ticker", ""),
                "as_of": state["as_of"],
                "mode": state.get("mode", "LIVE"),
                "status": "DELIVERED",
                "round": state.get("round"),
                "disclaimer": ((inputs.config.get("disclaimers") or {}).get(lang) or ""),
            }
            try:
                html_doc = report_tool.render_memo_html(
                    drafts[lang], lang=lang, meta=meta, figures_by_id=figures_by_id, evidence_index=evidence_export, config=inputs.config
                )
            except Exception as exc:
                raise GateRejected(f"failed to render memo.{lang}.html: {exc}", findings=[self._finding("G-MAN-01", "MAN_RENDER", f"render failed for {lang}: {exc}", category="manifest", artifact=fname)]) from exc
            atomic_write_text(staging / fname, html_doc)
        # clean review files
        manifest_reviews = []
        for r in clean_reviews:
            rel = r.get("file")
            if not isinstance(rel, str) or not manifest_mod.is_safe_relative_path(rel):
                continue
            src = rdir / rel
            if not src.is_file():
                raise GateRejected("clean review file missing on disk", findings=[self._finding("G-MAN-01", "MAN_REVIEW_MISSING", f"missing review file {rel}", category="manifest", anchor=rel)])
            dst = staging / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            manifest_reviews.append({
                "round": r.get("round"),
                "report_id": r.get("report_id"),
                "reviewer_role": r.get("reviewer_role"),
                "verdict": r.get("verdict"),
                "clean": True,
                "candidate_id": r.get("candidate_id"),
                "candidate_hash": r.get("candidate_hash"),
                "open_blocking": 0,
                "open_minor": r.get("open_minor", 0),
                "file": rel,
            })
        # frozen candidate metadata
        shutil.copyfile(cdir / "candidate.json", staging / "candidate.json")

        # artifacts list from staged files
        role_map = {
            "memo.zh.html": "memo_zh",
            "memo.en.html": "memo_en",
            "evidence/index.json": "evidence_index",
            "model/outputs.json": "model_outputs",
            "candidate.json": "candidate",
        }
        artifacts_list = []
        for fp in sorted(staging.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(staging).as_posix()
            if rel.startswith("delivery-manifest"):
                continue
            raw = fp.read_bytes()
            role = role_map.get(rel)
            if role is None:
                if re.match(r"^model/tables/[A-Za-z0-9_-]+\.csv$", rel):
                    role = "model_table"
                elif re.match(r"^reviews/round-\d{2}/review\.json$", rel):
                    role = "review"
                else:
                    role = "artifact"
            artifacts_list.append({"path": rel, "role": role, "sha256": sha256_hex(raw), "bytes": len(raw)})

        # checks summary from stored gate results (G-MAN-01 pass is recorded after check)
        checks = []
        required_gates = list((inputs.config.get("checks") or {}).get("required") or gates.REQUIRED_GATES)
        for gid in required_gates:
            gr = (state.get("gate_results") or {}).get(gid)
            if gid == "G-MAN-01":
                checks.append({"gate_id": gid, "status": "pass", "checked_at": iso, "finding_count": 0})
            elif isinstance(gr, dict):
                checks.append({"gate_id": gid, "status": gr.get("status", "missing"), "checked_at": gr.get("checked_at", iso), "finding_count": len(gr.get("findings") or [])})
            else:
                checks.append({"gate_id": gid, "status": "missing", "checked_at": iso, "finding_count": 0})
        open_findings = [self._public_finding(f) for f in (state.get("open_findings") or []) if isinstance(f, dict)]
        manifest = {
            "manifest_version": "1.0",
            "company": {"id": "ianal", "name": "iAnal"},
            "project": "evident-research",
            "run": {
                "run_id": run_id,
                "request_type": state["run_type"],
                "parent_run_id": state.get("parent_run_id"),
                "event_id": (state.get("update") or {}).get("event_id") if state.get("run_type") == "update" else None,
                "outcome": "DELIVERED",
                "mode": state.get("mode", "LIVE"),
                "as_of": state["as_of"],
                "round": state.get("round"),
                "created_at": state.get("created_at"),
                "completed_at": iso,
            },
            "versions": {
                "prompt_version": state.get("prompt_version") or inputs_mod.PROMPT_VERSION,
                "config_hash": state["config_hash"],
                "template_version": inputs.config.get("template_version"),
                "report_languages": list(inputs.config.get("report_languages") or []),
                "package_version": state.get("package_version") or inputs_mod.PACKAGE_VERSION,
            },
            "inputs": {
                "data_manifest_hash": state["data_manifest_hash"],
                "brief_hash": state["brief_hash"],
                **({"update_manifest_hash": state["update_manifest_hash"]} if state.get("run_type") == "update" else {}),
            },
            "candidate": {"candidate_id": cid, "candidate_hash": cached_hash(cand)},
            "evidence": {"evidence_set_hash": ev_hash, "count": len(ev_items), "origin": "public"},
            "model": {"outputs_hash": sha256_file(staging / "model" / "outputs.json"), "tables": table_export, "target_price_figure": "FIG-TARGET-PRICE", "rating": None},
            "artifacts": artifacts_list,
            "checks": checks,
            "reviews": manifest_reviews,
            "clean_review_streak": int(state.get("clean_streak", 0)),
            "open_findings": open_findings,
            "known_limitations": list(state.get("known_limitations") or []),
            "owner_signoff": signoff,
            "workflow_outcome": "DELIVERED",
            "research_view_ref": ["memo.zh.html#summary", "memo.en.html#summary"],
            "generated_at": iso,
        }
        manifest_mod.write_manifest_bundle(staging, manifest)
        return staging, manifest

    def approve(self, run_id: str, *, signed_by: str = "Owner", expected_revision: int | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if state["state"] != "AWAITING_APPROVAL":
                raise StateTransitionError(f"approve requires AWAITING_APPROVAL, got {state['state']}")
            inputs = self._inputs_for_state(state)
            iso = self._now_iso()
            signoff = {
                "required": True,
                "status": "approved",
                "signed_by": (signed_by or "Owner").strip() or "Owner",
                "signed_at": iso,
                "decision_ref": f"owner-approve:{run_id}:rev{int(state['state_revision']) + 1}",
            }
            staging, manifest = self._build_export(state, inputs, signoff, iso=iso)
            # G-MAN-01 on staging
            gman = gates.gate_manifest(
                manifest,
                staging,
                inputs.config,
                manifest_file=staging / "delivery-manifest.json",
                manifest_sha_file=staging / "delivery-manifest.sha256",
                now_iso=iso,
            )
            if gman["status"] != "pass":
                state["gate_results"]["G-MAN-01"] = gman
                state["findings"].extend(gman["findings"])
                state["findings"] = state["findings"][-500:]
                state["last_error"] = "delivery blocked by G-MAN-01"
                self._persist(state, "delivery_blocked", {"failed_gate": "G-MAN-01", "findings": len(gman["findings"])})
                raise GateRejected("delivery blocked by G-MAN-01", findings=gman["findings"], details={"gate_id": "G-MAN-01"})
            # publish staging -> output/<run_id>
            target = self.root / "output" / run_id
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(staging), str(target))
            # final verify on published files (must still pass)
            gman_final = gates.gate_manifest(
                manifest,
                target,
                inputs.config,
                manifest_file=target / "delivery-manifest.json",
                manifest_sha_file=target / "delivery-manifest.sha256",
                now_iso=iso,
            )
            if gman_final["status"] != "pass":
                state["gate_results"]["G-MAN-01"] = gman_final
                state["last_error"] = "G-MAN-01 failed after publishing"
                self._persist(state, "delivery_blocked_post_publish", {"findings": len(gman_final["findings"])})
                raise GateRejected("delivery manifest verification failed after export", findings=gman_final["findings"], details={"gate_id": "G-MAN-01"})
            state["gate_results"]["G-MAN-01"] = gman_final
            state["owner_signoff"] = signoff
            state["outcome"] = "DELIVERED"
            state["delivered_at"] = iso
            state["current_step"] = "delivered"
            state["substep"] = None
            state["pending_work"] = []
            state["last_error"] = None
            budget_mod.stop_active(state["budgets"], self._now())
            state_mod.transition(state, "DELIVERED", now_iso=iso, event="owner_approved")
            self._persist(state, "delivered", {"run_id": run_id, "signed_by": signoff["signed_by"], "decision_ref": signoff["decision_ref"], "candidate_hash": cached_hash(state["candidate"])})
            return self._summary(state)

    def reject(self, run_id: str, comments: str, *, expected_revision: int | None = None) -> dict:
        comments = (comments or "").strip()
        if not comments:
            raise ValidationError("reject requires non-empty comments")
        with self.store.lock:
            state = self.store.load_state(run_id)
            if expected_revision is not None and expected_revision != state["state_revision"]:
                raise StateTransitionError(f"revision conflict: expected {expected_revision}, actual {state['state_revision']}")
            if state["state"] != "AWAITING_APPROVAL":
                raise StateTransitionError(f"reject requires AWAITING_APPROVAL, got {state['state']}")
            inputs = self._inputs_for_state(state)
            now = self._now()
            iso = self._now_iso()
            finding = self._finding(
                None, "OWNER_REJECT", comments, category="owner_feedback", language="both", artifact="owner", anchor="AWAITING_APPROVAL",
                finding_id=f"OWNER-REJECT-R{int(state['round']):02d}",
                source="owner",
                required_fix="Revise the candidate according to Owner comments, re-run all deterministic gates and obtain a new clean review",
                acceptance_check="new candidate passes all gates and receives a clean Reviewer report, then Owner approves",
            )
            state["findings"].append(finding)
            state["findings"] = state["findings"][-500:]
            state["open_findings"] = [finding]
            state["repair_packet"] = [finding]
            state["clean_streak"] = 0
            state["candidate"] = None
            state["owner_signoff"] = {"required": True, "status": "rejected", "signed_by": "Owner", "signed_at": iso, "decision_ref": f"owner-reject:{run_id}:rev{int(state['state_revision']) + 1}", "comments": comments[:1000]}
            next_round = int(state["round"]) + 1
            ledger = state["budgets"]
            max_rounds = int(ledger["limits"]["max_rounds"])
            viol = budget_mod.check_boundary(ledger, now, next_round=next_round)
            if not viol and next_round > max_rounds:
                viol = [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"]
            if viol or next_round > max_rounds:
                self._exhaust_inplace(state, viol or [f"rounds_exhausted:next_round={next_round}>max={max_rounds}"], outcome="EXHAUSTED_OWNER_REJECT", at_step="approval")
                self._persist(state, "owner_rejected_exhausted", {"comments_recorded": True})
                return self._summary(state)
            budget_mod.start_round(ledger, next_round)
            state["round"] = next_round
            state["attempts"] = {}
            state["current_step"] = None
            state["substep"] = None
            state["owner_signoff"] = {"required": True, "status": "pending"}
            state_mod.transition(state, "GENERATING", now_iso=iso, event="owner_rejected_repair")
            self._persist(state, "owner_rejected_repair", {"round": next_round, "comments_recorded": True})
            return self._summary(state)

    # -------------------------------------------------------------- budget/etc.
    def record_tool_call(self, run_id: str, tool_name: str, n: int = 1) -> list[str]:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state["state"] not in state_mod.ACTIVE_STATES:
                raise StateTransitionError(f"cannot record tool call in state {state['state']}")
            ledger = state["budgets"]
            budget_mod.record_tool_call(ledger, tool_name, n)
            violations = budget_mod.check_boundary(ledger, self._now())
            if violations:
                self._exhaust_inplace(state, violations, outcome="EXHAUSTED_BUDGET", at_step=state.get("current_step"))
                self._persist(state, "budget_exhausted", {"violations": violations, "tool": tool_name})
                return violations
            self._persist(state, "tool_call", {"tool": tool_name, "tool_calls_current_round": ledger["tool_calls_current_round"]}, trace=False)
            return []

    def record_llm_call(self, run_id: str, duration: float, usage: dict | None = None) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state["state"] not in state_mod.ACTIVE_STATES:
                raise StateTransitionError(f"cannot record LLM call in state {state['state']}")
            ledger = state["budgets"]
            budget_mod.record_llm_call(ledger, float(duration), usage)
            iso = self._now_iso()
            self._persist(state, "llm_call", {"duration_seconds": round(float(duration), 3), "llm_calls": ledger["llm_calls"], "llm_seconds": round(ledger["llm_seconds"], 3)}, trace=True)
            return budget_mod.snapshot(ledger)

    def record_error(self, run_id: str, message: str, *, fatal: bool = False) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            safe = str(message)[:500]
            state["last_error"] = safe
            if fatal and state["state"] in state_mod.ACTIVE_STATES:
                self._exhaust_inplace(state, [safe], outcome="EXHAUSTED_PIPELINE_ERROR", at_step=state.get("current_step"))
                self._persist(state, "pipeline_failed", {"message": safe})
            else:
                self._persist(state, "error_recorded", {"message": safe})
            return self._summary(state)

    # ------------------------------------------------------------- feedback/query
    def add_feedback(self, run_id: str, text: str, *, source: str = "owner") -> dict:
        text = (text or "").strip()
        if not text:
            raise ValidationError("feedback text must not be empty")
        with self.store.lock:
            state = self.store.load_state(run_id)
            record = {
                "feedback_id": f"FB-{secrets.token_hex(4)}",
                "run_id": run_id,
                "source": source,
                "text": text[:2000],
                "created_at": self._now_iso(),
                "enabled": False,
                "injection": False,
                "note": "recorded only; experience injection is disabled (D-09=A), full Evo not implemented",
            }
            self.store.append_feedback(record)
            self.store.append_trace(run_id, "feedback_recorded", {"feedback_id": record["feedback_id"], "injection": False})
            return record

    def get_state(self, run_id: str) -> dict:
        return self.store.load_state(run_id)

    def get_summary(self, run_id: str) -> dict:
        return self._summary(self.store.load_state(run_id))

    def list_runs(self) -> list[dict]:
        out = []
        for rid in self.store.list_run_ids():
            try:
                out.append(self._summary(self.store.load_state(rid)))
            except Exception:
                out.append({"run_id": rid, "state": "UNREADABLE", "status": "UNREADABLE", "mode": "LIVE"})
        out.sort(key=lambda s: (str(s.get("created_at") or ""), str(s.get("run_id") or "")), reverse=True)
        return out

    def list_feedback(self) -> dict:
        return self.store.load_feedback()

    # ---------------------------------------------------------------- artifacts
    _ARTIFACT_REVIEW_RE = re.compile(r"^reviews/round-\d{2}/review\.json$")
    _ARTIFACT_TABLE_RE = re.compile(r"^model/tables/[A-Za-z0-9_-]+\.csv$")
    _ARTIFACT_EXACT = {
        "memo.zh.html": "text/html; charset=utf-8",
        "memo.en.html": "text/html; charset=utf-8",
        "evidence/index.json": "application/json; charset=utf-8",
        "model/outputs.json": "application/json; charset=utf-8",
        "candidate.json": "application/json; charset=utf-8",
        "delivery-manifest.json": "application/json; charset=utf-8",
        "delivery-manifest.sha256": "text/plain; charset=utf-8",
    }

    def artifact_media_type(self, name: str) -> str | None:
        if name in self._ARTIFACT_EXACT:
            return self._ARTIFACT_EXACT[name]
        if self._ARTIFACT_REVIEW_RE.match(name) or self._ARTIFACT_TABLE_RE.match(name):
            return "application/json; charset=utf-8" if name.endswith(".json") else "text/csv; charset=utf-8"
        return None

    def resolve_artifact(self, run_id: str, name: str) -> tuple[Path, str]:
        if not isinstance(name, str) or not manifest_mod.is_safe_relative_path(name):
            raise ValidationError("invalid artifact name", code="invalid_artifact")
        media = self.artifact_media_type(name)
        if media is None:
            raise NotFoundError("artifact not found", code="artifact_not_found")
        state = self.store.load_state(run_id)
        if state.get("state") != "DELIVERED":
            raise ConflictError("artifacts are available after delivery (DELIVERED)", code="not_delivered")
        out_dir = (self.root / "output" / run_id).resolve()
        target = (out_dir / name).resolve()
        try:
            target.relative_to(out_dir)
        except ValueError as exc:
            raise ValidationError("invalid artifact name", code="invalid_artifact") from exc
        if not target.is_file():
            raise NotFoundError("artifact not found", code="artifact_not_found")
        return target, media

    # ------------------------------------------------------ read-only previews
    def _frozen_candidate_dir(self, run_id: str, state: dict) -> Path:
        cand = state.get("candidate")
        if not isinstance(cand, dict) or not cand.get("candidate_id"):
            raise NotFoundError("尚无候选产物（等待生成）", code="not_available")
        return artifacts.candidate_frozen_dir(self.store.run_dir(run_id), cand["candidate_id"])

    def preview_html(self, run_id: str, lang: str = "zh") -> str:
        if lang not in {"zh", "en"}:
            raise ValidationError("lang must be zh or en")
        with self.store.lock:
            state = self.store.load_state(run_id)
            if state.get("state") == "DELIVERED":
                p = self.root / "output" / run_id / f"memo.{lang}.html"
                if p.is_file():
                    return report_tool.display_evidence_labels_html(p.read_text(encoding="utf-8"))
            cand = state.get("candidate")
            if not isinstance(cand, dict) or not cand.get("candidate_id"):
                raise NotFoundError("尚无候选报告（等待生成）", code="preview_not_available")
            inputs = self._inputs_for_state(state)
            cdir = self._frozen_candidate_dir(run_id, state)
            evidence_doc = read_json(cdir / "evidence.json")
            outputs = read_json(cdir / "model" / "outputs.json")
            draft = (cdir / f"draft.{lang}.md").read_text(encoding="utf-8")
            figures = outputs.get("figures") if isinstance(outputs, dict) else []
            figures_by_id = {f.get("figure_id"): f for f in (figures or []) if isinstance(f, dict) and f.get("figure_id")}
            tp = outputs.get("target_price") if isinstance(outputs, dict) else None
            if isinstance(tp, dict) and tp.get("figure_id"):
                figures_by_id.setdefault(tp["figure_id"], tp)
            items = evidence_doc.get("evidence_items") if isinstance(evidence_doc, dict) else []
            items = items if isinstance(items, list) else []
            evidence_export = {
                "schema_version": "1.0",
                "run_id": run_id,
                "as_of": state["as_of"],
                "origin": "public",
                "evidence_set_hash": cand.get("evidence_set_hash"),
                "count": len(items),
                "evidence_items": items,
            }
            subject = inputs.subject or {}
            meta = {
                "project": inputs.project_id,
                "company_name": subject.get("name_zh" if lang == "zh" else "name_en", ""),
                "ticker": subject.get("ticker", ""),
                "as_of": state["as_of"],
                "mode": state.get("mode", "LIVE"),
                "round": state.get("round"),
                "status": state.get("state"),
                "disclaimer": ((inputs.config.get("disclaimers") or {}).get(lang) or ""),
            }
            return report_tool.render_memo_html(
                draft, lang=lang, meta=meta, figures_by_id=figures_by_id, evidence_index=evidence_export, config=inputs.config
            )

    def _view_json(self, run_id: str, state: dict, out_rel: str, frozen_rel: str, missing_code: str):
        if state.get("state") == "DELIVERED":
            p = self.root / "output" / run_id / out_rel
            if p.is_file():
                return read_json(p)
        cand = state.get("candidate")
        if isinstance(cand, dict) and cand.get("candidate_id"):
            p = artifacts.candidate_frozen_dir(self.store.run_dir(run_id), cand["candidate_id"]) / frozen_rel
            if p.is_file():
                return read_json(p)
        raise NotFoundError("尚未生成可查看的内容（等待候选/交付）", code=missing_code)

    def get_evidence_view(self, run_id: str) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            return self._view_json(run_id, state, "evidence/index.json", "evidence.json", "evidence_not_available")

    def get_model_view(self, run_id: str) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            return self._view_json(run_id, state, "model/outputs.json", "model/outputs.json", "model_not_available")

    def get_latest_review(self, run_id: str) -> dict:
        with self.store.lock:
            state = self.store.load_state(run_id)
            reviews = state.get("reviews") or []
            if not reviews:
                raise NotFoundError("尚无有效评审报告", code="review_not_available")
            latest = reviews[-1]
            rel = latest.get("file") if isinstance(latest, dict) else None
            if not isinstance(rel, str) or not manifest_mod.is_safe_relative_path(rel):
                raise NotFoundError("review file missing", code="review_not_available")
            p = self.store.run_dir(run_id) / rel
            if not p.is_file():
                raise NotFoundError("review file missing", code="review_not_available")
            return {"summary": latest, "review": read_json(p)}


def cached_hash(cand: dict | None) -> str | None:
    if isinstance(cand, dict):
        return cand.get("candidate_hash")
    return None
