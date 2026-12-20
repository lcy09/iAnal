"""File-based run store with a single-writer lock and hash-chained trace.

Layout (all under the gitignored ``runs/`` directory)::

    runs/<run_id>/state.json            authoritative state (atomic replace)
    runs/<run_id>/state.bak.json        previous good state
    runs/<run_id>/trace.jsonl           append-only hash-chained audit log
    runs/<run_id>/work/round-XX/        Researcher working artifacts
    runs/<run_id>/frozen/cand-<hash8>/  read-only frozen candidate snapshots
    runs/<run_id>/quarantine/           rejected Reviewer reports
    runs/<run_id>/recovery/             reconciliation reports / quarantined files
    runs/_trigger_index.json            update trigger_key -> run_id (idempotency)
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path

from .artifacts import (
    atomic_write_bytes,
    atomic_write_json,
    canonical_json,
    read_json,
    sha256_hex,
    utc_now_iso,
)
from .errors import ConflictError, NotFoundError, StoreError

RUN_ID_RE = re.compile(r"^run-[A-Za-z0-9][A-Za-z0-9_-]{5,60}$")
_TRACE_GENESIS = "GENESIS"


class RunStore:
    def __init__(self, root: str | Path, runs_dir: str = "runs"):
        self.root = Path(root)
        self.runs_dir = self.root / runs_dir
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        # Single-writer lock shared by every Controller operation (RLock so
        # helper methods can be called while already holding the lock).
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ paths
    def run_dir(self, run_id: str) -> Path:
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise NotFoundError(f"invalid run_id: {run_id!r}", code="invalid_run_id")
        return self.runs_dir / run_id

    def exists(self, run_id: str) -> bool:
        try:
            return self.run_dir(run_id).is_dir()
        except NotFoundError:
            return False

    def new_run_id(self, now_ts: float | None = None) -> str:
        dt = datetime.fromtimestamp(now_ts, tz=timezone.utc) if now_ts is not None else datetime.now(timezone.utc)
        stamp = dt.strftime("%Y%m%d-%H%M%S")
        for _ in range(32):
            run_id = f"run-{stamp}-{secrets.token_hex(3)}"
            if not (self.runs_dir / run_id).exists():
                return run_id
        raise StoreError("could not allocate a unique run_id")

    def list_run_ids(self) -> list[str]:
        ids = [
            p.name
            for p in self.runs_dir.iterdir()
            if p.is_dir() and RUN_ID_RE.match(p.name)
        ]
        ids.sort(reverse=True)
        return ids

    # ------------------------------------------------------------------ state
    def init_run(self, state: dict) -> Path:
        run_id = state["run_id"]
        rdir = self.run_dir(run_id)
        if rdir.exists():
            raise ConflictError(f"run already exists: {run_id}", code="run_exists")
        for sub in ("work", "frozen", "quarantine", "recovery"):
            (rdir / sub).mkdir(parents=True, exist_ok=True)
        atomic_write_json(rdir / "state.json", state)
        atomic_write_json(rdir / "state.bak.json", state)
        return rdir

    def state_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "state.json"

    def backup_state_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "state.bak.json"

    def load_state(self, run_id: str) -> dict:
        path = self.state_path(run_id)
        if not path.is_file():
            raise NotFoundError(f"run not found: {run_id}", code="run_not_found")
        try:
            state = read_json(path)
        except Exception as exc:
            raise ConflictError(
                f"state.json is unreadable for {run_id}: {exc}; run recovery", code="state_corrupt"
            ) from exc
        if not isinstance(state, dict) or state.get("run_id") != run_id:
            raise ConflictError(f"state.json is invalid for {run_id}", code="state_corrupt")
        return state

    def load_state_backup(self, run_id: str) -> dict | None:
        path = self.backup_state_path(run_id)
        if not path.is_file():
            return None
        try:
            state = read_json(path)
        except Exception:
            return None
        if isinstance(state, dict) and state.get("run_id") == run_id:
            return state
        return None

    def save_state(self, run_id: str, state: dict, *, backup_current: bool = True) -> None:
        """Persist state atomically; copy the previous good state to backup first."""

        rdir = self.run_dir(run_id)
        if not rdir.is_dir():
            raise NotFoundError(f"run not found: {run_id}", code="run_not_found")
        state_path = rdir / "state.json"
        bak_path = rdir / "state.bak.json"
        if backup_current and state_path.is_file():
            try:
                json.loads(state_path.read_text(encoding="utf-8"))
                atomic_write_bytes(bak_path, state_path.read_bytes())
            except Exception:
                # Never overwrite a good backup with a corrupt current file.
                pass
        atomic_write_json(state_path, state)

    # ------------------------------------------------------------------ trace
    def trace_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "trace.jsonl"

    @staticmethod
    def _entry_hash(entry_without_hash: dict) -> str:
        return sha256_hex(canonical_json(entry_without_hash).encode("utf-8"))

    def read_trace(self, run_id: str) -> list[dict]:
        """Read and fully verify the hash chain; raises on corruption."""

        path = self.trace_path(run_id)
        if not path.is_file():
            return []
        entries: list[dict] = []
        prev_hash = _TRACE_GENESIS
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not raw.strip():
                continue
            try:
                entry = json.loads(raw)
            except Exception as exc:
                raise ConflictError(f"trace line {lineno} is not valid JSON", code="trace_corrupt") from exc
            if not isinstance(entry, dict):
                raise ConflictError(f"trace line {lineno} is not an object", code="trace_corrupt")
            expected_seq = len(entries) + 1
            if entry.get("seq") != expected_seq:
                raise ConflictError(f"trace seq mismatch at line {lineno}", code="trace_corrupt")
            if entry.get("prev_hash") != prev_hash:
                raise ConflictError(f"trace prev_hash mismatch at line {lineno}", code="trace_corrupt")
            payload = {k: entry.get(k) for k in ("seq", "ts", "event", "data", "prev_hash")}
            if entry.get("hash") != self._entry_hash(payload):
                raise ConflictError(f"trace hash mismatch at line {lineno}", code="trace_corrupt")
            prev_hash = entry["hash"]
            entries.append(entry)
        return entries

    def append_trace(self, run_id: str, event: str, data: dict | None = None, *, ts: str | None = None) -> dict:
        """Append a hash-chained trace entry (requires a valid existing chain)."""

        with self.lock:
            path = self.trace_path(run_id)
            entries = self.read_trace(run_id)
            seq = len(entries) + 1
            prev_hash = entries[-1]["hash"] if entries else _TRACE_GENESIS
            payload = {
                "seq": seq,
                "ts": ts or utc_now_iso(),
                "event": event,
                "data": data or {},
                "prev_hash": prev_hash,
            }
            entry = dict(payload)
            entry["hash"] = self._entry_hash(payload)
            path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            return entry

    # ----------------------------------------------------------- trigger index
    @property
    def trigger_index_path(self) -> Path:
        return self.runs_dir / "_trigger_index.json"

    def load_trigger_index(self) -> dict:
        path = self.trigger_index_path
        if not path.is_file():
            return {}
        try:
            data = read_json(path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_trigger_index(self, index: dict) -> None:
        atomic_write_json(self.trigger_index_path, index)

    def get_run_by_trigger(self, trigger_key: str) -> str | None:
        if not trigger_key:
            return None
        index = self.load_trigger_index()
        run_id = index.get(trigger_key)
        if isinstance(run_id, str) and self.exists(run_id):
            return run_id
        # Fallback: scan states in case the index was lost/rebuilt.
        for rid in self.list_run_ids():
            try:
                st = self.load_state(rid)
            except Exception:
                continue
            upd = st.get("update") or {}
            if isinstance(upd, dict) and upd.get("trigger_key") == trigger_key:
                return rid
        return None

    def register_trigger(self, trigger_key: str, run_id: str) -> None:
        index = self.load_trigger_index()
        index[trigger_key] = run_id
        self.save_trigger_index(index)

    # --------------------------------------------------------------- feedback
    @property
    def feedback_path(self) -> Path:
        return self.root / "data" / "experiences.json"

    def load_feedback(self) -> dict:
        path = self.feedback_path
        if not path.is_file():
            return {"enabled": False, "injection": False, "records": []}
        try:
            data = read_json(path)
        except Exception:
            return {"enabled": False, "injection": False, "records": []}
        if isinstance(data, list):
            return {"enabled": False, "injection": False, "records": data}
        if isinstance(data, dict):
            data.setdefault("enabled", False)
            data.setdefault("injection", False)
            data.setdefault("records", [])
            return data
        return {"enabled": False, "injection": False, "records": []}

    def append_feedback(self, record: dict) -> dict:
        doc = self.load_feedback()
        doc["enabled"] = False
        doc["injection"] = False
        doc["records"].append(record)
        atomic_write_json(self.feedback_path, doc)
        return record

    # ------------------------------------------------------------ quarantine
    def write_quarantine(self, run_id: str, filename: str, payload: dict) -> Path:
        safe = Path(str(filename)).name
        if not safe or safe in {".", ".."}:
            safe = f"quarantine-{secrets.token_hex(4)}.json"
        if not safe.endswith(".json"):
            safe += ".json"
        target = self.run_dir(run_id) / "quarantine" / safe
        atomic_write_json(target, payload)
        return target

    def write_recovery_file(self, run_id: str, filename: str, content: bytes | str | dict) -> Path:
        safe = Path(str(filename)).name or f"recovery-{secrets.token_hex(4)}.json"
        target = self.run_dir(run_id) / "recovery" / safe
        if isinstance(content, dict):
            atomic_write_json(target, content)
        elif isinstance(content, str):
            atomic_write_bytes(target, content.encode("utf-8"))
        else:
            atomic_write_bytes(target, content)
        return target
