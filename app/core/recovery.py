"""Crash-consistency reconciliation for paused / interrupted runs.

``reconcile_run`` inspects the run directory and classifies state files,
trace chain, registered artifacts, frozen candidate, input hashes and
left-over temporary files.  It never trusts half-written files: an unreadable
``state.json`` falls back to the last good ``state.bak.json`` (the corrupt copy
is quarantined), and an incomplete trailing trace line is ignored and reported.

The function returns a JSON-serialisable report and writes it to
``runs/<run_id>/recovery/recovery-<timestamp>.json``.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import canonical_json, load_candidate, sha256_hex, verify_frozen_candidate
from .errors import StoreError
from .store import RunStore

TRACE_KEYS = ("seq", "ts", "event", "data", "prev_hash")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _entry_hash(entry: dict) -> str:
    payload = {k: entry.get(k) for k in TRACE_KEYS}
    return sha256_hex(canonical_json(payload).encode("utf-8"))


def _scan_trace(path: Path) -> dict:
    """Parse and verify a trace file, tolerating only a trailing partial line."""

    result = {
        "exists": path.is_file(),
        "ok": True,
        "entries": 0,
        "valid_entries": [],
        "partial_tail": False,
        "issues": [],
        "last_seq": 0,
        "last_hash": None,
    }
    if not path.is_file():
        return result
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    nonempty = [(idx + 1, line) for idx, line in enumerate(lines) if line.strip()]
    prev_hash = "GENESIS"
    for pos, (lineno, raw) in enumerate(nonempty):
        is_last = pos == len(nonempty) - 1
        try:
            entry = json.loads(raw)
        except Exception:
            if is_last:
                result["partial_tail"] = True
                result["issues"].append(f"trace_partial_tail:line {lineno} ignored")
                break
            result["ok"] = False
            result["issues"].append(f"trace_invalid_json:line {lineno}")
            break
        if not isinstance(entry, dict):
            result["ok"] = False
            result["issues"].append(f"trace_bad_entry:line {lineno}")
            break
        expected_seq = len(result["valid_entries"]) + 1
        if entry.get("seq") != expected_seq:
            result["ok"] = False
            result["issues"].append(f"trace_seq_mismatch:line {lineno}")
            break
        if entry.get("prev_hash") != prev_hash:
            result["ok"] = False
            result["issues"].append(f"trace_prev_hash_mismatch:line {lineno}")
            break
        if entry.get("hash") != _entry_hash(entry):
            result["ok"] = False
            result["issues"].append(f"trace_hash_mismatch:line {lineno}")
            break
        prev_hash = entry["hash"]
        result["valid_entries"].append(entry)
    result["entries"] = len(result["valid_entries"])
    if result["valid_entries"]:
        result["last_seq"] = result["valid_entries"][-1]["seq"]
        result["last_hash"] = result["valid_entries"][-1]["hash"]
    return result


def repair_trace_tail(store: RunStore, run_id: str, report: dict) -> bool:
    """Drop an ignored trailing partial trace line (only when no other issues)."""

    trace = report.get("trace") or {}
    if not trace.get("partial_tail") or not trace.get("ok", False):
        return False
    entries = trace.get("valid_entries") or []
    path = store.trace_path(run_id)
    from .artifacts import atomic_write_text

    content = "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in entries)
    atomic_write_text(path, content)
    return True


def reconcile_run(
    store: RunStore,
    run_id: str,
    *,
    expected_input_hashes: dict | None = None,
) -> dict:
    """Reconcile a run directory and return a detailed report (never raises for
    corrupt run contents)."""

    rdir = store.run_dir(run_id)
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report: dict = {
        "run_id": run_id,
        "checked_at": checked_at,
        "ok": False,
        "status": "inconsistent",
        "state_source": None,
        "state": None,
        "issues": [],
        "warnings": [],
        "ignored": [],
        "quarantined": [],
        "trace": {},
        "candidate": {"checked": False, "ok": True, "issues": []},
        "inputs": {"ok": True, "issues": []},
        "pending_work": [],
        "ignored_temp_files": [],
        "report_file": None,
    }
    if not rdir.is_dir():
        report["status"] = "missing"
        report["issues"].append("run directory missing")
        return report

    # ------------------------------------------------------------- state files
    state_path = store.state_path(run_id)
    bak_path = store.backup_state_path(run_id)
    state = None
    state_source = None

    def _try_read(path: Path):
        if not path.is_file():
            return None, "missing"
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            return None, f"unreadable: {exc}"
        valid_states = {"READY", "GENERATING", "REVIEWING", "AWAITING_APPROVAL", "DELIVERED", "PAUSED", "EXHAUSTED", "CANCELLED"}
        if (
            not isinstance(obj, dict)
            or obj.get("run_id") != run_id
            or obj.get("state") not in valid_states
            or not isinstance(obj.get("budgets"), dict)
            or not isinstance(obj.get("state_revision"), int)
            or not obj.get("as_of")
        ):
            return None, "invalid schema or run_id mismatch"
        return obj, None

    state, err = _try_read(state_path)
    if state is not None:
        state_source = "state.json"
    else:
        if state_path.is_file():
            stamp = _stamp()
            try:
                store.write_recovery_file(run_id, f"corrupt-state-{stamp}.json", state_path.read_bytes())
                report["quarantined"].append(f"recovery/corrupt-state-{stamp}.json")
            except Exception:
                pass
            report["warnings"].append(f"state.json {err}; trying state.bak.json")
        backup, berr = _try_read(bak_path)
        if backup is not None:
            state = backup
            state_source = "state.bak.json"
            report["warnings"].append("recovered state from state.bak.json (previous checkpoint)")
        else:
            if not state_path.is_file() and not bak_path.is_file():
                report["status"] = "missing"
                report["issues"].append("state.json and state.bak.json are missing")
            else:
                report["status"] = "inconsistent"
                report["issues"].append(f"no valid state file (state.json: {err}; state.bak.json: {berr})")
            report["report_file"] = _write_report(store, run_id, report)
            return report
    report["state_source"] = state_source
    report["state"] = state

    # ------------------------------------------------------------------- trace
    trace = _scan_trace(store.trace_path(run_id))
    if not trace["exists"]:
        report["warnings"].append("trace.jsonl missing")
    if not trace["ok"]:
        report["issues"].extend(trace["issues"])
    else:
        for issue in trace["issues"]:
            report["ignored"].append(issue)
    report["trace"] = {
        "exists": trace["exists"],
        "ok": trace["ok"],
        "entries": trace["entries"],
        "partial_tail": trace["partial_tail"],
        "last_seq": trace["last_seq"],
        "last_hash": trace["last_hash"],
        "issues": list(trace["issues"]),
        "valid_entries": trace["valid_entries"] if trace["partial_tail"] else [],
    }

    # --------------------------------------------------------------- candidate
    cand = state.get("candidate")
    if isinstance(cand, dict) and cand.get("candidate_id"):
        cid = cand["candidate_id"]
        try:
            meta = load_candidate(rdir, cid)
            c_issues = verify_frozen_candidate(rdir, meta)
            if cand.get("candidate_hash") and meta.get("candidate_hash") != cand.get("candidate_hash"):
                c_issues.append("state candidate_hash differs from frozen candidate.json")
        except Exception as exc:
            c_issues = [f"candidate not loadable: {exc}"]
        report["candidate"] = {"checked": True, "ok": not c_issues, "issues": c_issues, "candidate_id": cid}
        if c_issues:
            report["issues"].extend(c_issues)

    # ------------------------------------------------------------------ inputs
    if expected_input_hashes is not None:
        actual = {
            "brief_hash": state.get("brief_hash"),
            "config_hash": state.get("config_hash"),
            "data_manifest_hash": state.get("data_manifest_hash"),
            "update_manifest_hash": state.get("update_manifest_hash"),
        }
        exp = {
            "brief_hash": expected_input_hashes.get("brief_hash"),
            "config_hash": expected_input_hashes.get("config_hash"),
            "data_manifest_hash": expected_input_hashes.get("data_manifest_hash"),
            "update_manifest_hash": expected_input_hashes.get("update_manifest_hash"),
        }
        in_issues = [f"input hash changed: {k}" for k in actual if actual.get(k) != exp.get(k)]
        report["inputs"] = {"ok": not in_issues, "issues": in_issues, "expected": exp, "actual": actual}
        if in_issues:
            report["issues"].extend(in_issues)

    # ------------------------------------------------------- temp / pending
    temp_files = []
    for p in rdir.rglob("*"):
        if p.is_file() and (p.name.endswith(".tmp") or p.name.endswith(".tmp.tmp")):
            try:
                temp_files.append(p.relative_to(rdir).as_posix())
            except ValueError:
                pass
    report["ignored_temp_files"] = sorted(temp_files)
    for rel in report["ignored_temp_files"]:
        report["ignored"].append(f"temp file ignored: {rel}")
    pw = state.get("pending_work")
    if isinstance(pw, list):
        report["pending_work"] = pw
        if pw:
            report["warnings"].append(f"pending work will be re-dispatched from checkpoint: {len(pw)} item(s)")

    # --------------------------------------------------------------- verdict
    if report["issues"]:
        report["ok"] = False
        report["status"] = "inconsistent"
    else:
        report["ok"] = True
        report["status"] = "verified"
    report["report_file"] = _write_report(store, run_id, report)
    return report


def _write_report(store: RunStore, run_id: str, report: dict) -> str | None:
    """Persist a slim copy of the report (without duplicated trace entries)."""

    slim = {k: v for k, v in report.items() if k not in {"state", "trace", "report_file"}}
    trace = report.get("trace") or {}
    slim["trace"] = {k: v for k, v in trace.items() if k != "valid_entries"}
    name = f"recovery-{_stamp()}.json"
    try:
        store.write_recovery_file(run_id, name, slim)
        return f"recovery/{name}"
    except Exception:
        return None
