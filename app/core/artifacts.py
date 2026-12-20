"""Atomic file I/O, canonical hashing and frozen-candidate helpers.

Everything that writes state or artifacts in iAnal goes through these helpers so
that a crash can never leave a half-written *registered* file (temporary files
are written, fsync'ed and then moved into place with ``os.replace``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_CANDIDATE_FILES: tuple[str, ...] = (
    "evidence.json",
    "assumptions.json",
    "model/outputs.json",
    "draft.zh.md",
    "draft.en.md",
)

CANDIDATE_DIR_RE = re.compile(r"^cand-[0-9a-f]{8}$")


def canonical_json(obj: object) -> str:
    """Deterministic compact JSON used for all hashing."""

    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + sha256_hex(data)


def sha256_text(text: str) -> str:
    return sha256_hex(text.encode("utf-8"))


def sha256_file(path: str | Path) -> str:
    return sha256_hex(Path(path).read_bytes())


def file_meta(path: str | Path) -> dict:
    """Return ``{"sha256": hex, "size_bytes": n}`` for a file."""

    raw = Path(path).read_bytes()
    return {"sha256": sha256_hex(raw), "size_bytes": len(raw)}


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def utc_now_iso(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc) if ts is not None else datetime.now(timezone.utc)
    return dt.isoformat(timespec="seconds")


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def atomic_write_text(path: str | Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: str | Path, obj: object) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


# ---------------------------------------------------------------------------
# Candidate hashing / freezing
# ---------------------------------------------------------------------------


def compute_candidate_hash(file_hashes: dict[str, str]) -> tuple[str, str]:
    """Hash the candidate content (sorted ``path -> sha256`` pairs).

    Returns ``(sha256_hex_digest, candidate_id)`` where ``candidate_id`` is
    ``cand-<first 8 hex>``.  Git object hashes have nothing to do with this
    content hash.
    """

    payload = [{"path": rel, "sha256": file_hashes[rel]} for rel in sorted(file_hashes)]
    digest = sha256_hex(canonical_json(payload).encode("utf-8"))
    return digest, f"cand-{digest[:8]}"


def candidate_work_dir(run_dir: str | Path, round_no: int) -> Path:
    return Path(run_dir) / "work" / f"round-{int(round_no):02d}"


def candidate_frozen_dir(run_dir: str | Path, candidate_id: str) -> Path:
    if not CANDIDATE_DIR_RE.match(candidate_id):
        raise ValueError(f"invalid candidate id: {candidate_id!r}")
    return Path(run_dir) / "frozen" / candidate_id


def freeze_candidate(
    run_dir: str | Path,
    round_no: int,
    *,
    frozen_at: str | None = None,
) -> dict:
    """Freeze ``work/round-XX`` into ``frozen/cand-<hash8>`` (write-once snapshot).

    Returns the candidate metadata dict (also persisted as ``candidate.json``
    inside the frozen directory).  Raises :class:`FileNotFoundError` listing
    missing required files, and ``ValueError`` on integrity conflicts.
    """

    run_dir = Path(run_dir)
    work_dir = candidate_work_dir(run_dir, round_no)
    missing = [rel for rel in REQUIRED_CANDIDATE_FILES if not (work_dir / rel).is_file()]
    if missing:
        raise FileNotFoundError("missing required candidate files: " + ", ".join(missing))

    file_entries = []
    hashes: dict[str, str] = {}
    for rel in REQUIRED_CANDIDATE_FILES:
        raw = (work_dir / rel).read_bytes()
        digest = sha256_hex(raw)
        hashes[rel] = digest
        file_entries.append({"path": rel, "sha256": digest, "size_bytes": len(raw)})

    digest, candidate_id = compute_candidate_hash(hashes)
    candidate_hash = f"sha256:{digest}"
    dest = candidate_frozen_dir(run_dir, candidate_id)
    now = frozen_at or utc_now_iso()
    meta = {
        "schema_version": "1.0",
        "candidate_id": candidate_id,
        "candidate_hash": candidate_hash,
        "hash_hex": digest,
        "round": int(round_no),
        "created_at": now,
        "files": file_entries,
    }

    if dest.exists():
        existing = dest / "candidate.json"
        if existing.is_file():
            try:
                old = read_json(existing)
            except Exception:
                old = None
            if old and old.get("candidate_hash") == candidate_hash:
                # Be forgiving: ensure every frozen file still matches its hash.
                for entry in file_entries:
                    fp = dest / entry["path"]
                    if not fp.is_file() or sha256_file(fp) != entry["sha256"]:
                        raise ValueError(f"existing frozen candidate {candidate_id} is corrupted")
                return old
        # Different/incomplete directory with the same id cannot happen unless
        # tampered; keep it for audit via a quarantine copy and rebuild.
        audit = dest.parent / f".corrupt-{candidate_id}-{sha256_hex(now.encode())[:6]}"
        shutil.move(str(dest), str(audit))

    dest.mkdir(parents=True, exist_ok=False)
    for rel in REQUIRED_CANDIDATE_FILES:
        src = work_dir / rel
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        # fsync copied file to be safe on Windows
        with open(target, "rb+") as fh:
            fh.flush()
            os.fsync(fh.fileno())
    atomic_write_json(dest / "candidate.json", meta)
    return meta


def load_candidate(run_dir: str | Path, candidate_id: str) -> dict:
    meta_path = candidate_frozen_dir(run_dir, candidate_id) / "candidate.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"candidate metadata not found: {candidate_id}")
    return read_json(meta_path)


def verify_frozen_candidate(run_dir: str | Path, candidate_meta: dict) -> list[str]:
    """Verify frozen candidate files against metadata; returns list of issues."""

    issues: list[str] = []
    cid = candidate_meta.get("candidate_id")
    if not isinstance(cid, str) or not CANDIDATE_DIR_RE.match(cid):
        return [f"invalid candidate_id: {cid!r}"]
    cdir = candidate_frozen_dir(run_dir, cid)
    if not cdir.is_dir():
        return [f"candidate directory missing: {cid}"]
    meta_file = cdir / "candidate.json"
    if not meta_file.is_file():
        issues.append("candidate.json missing")
    else:
        try:
            on_disk = read_json(meta_file)
            if on_disk.get("candidate_hash") != candidate_meta.get("candidate_hash"):
                issues.append("candidate_hash differs between state and candidate.json")
        except Exception as exc:  # pragma: no cover - defensive
            issues.append(f"candidate.json unreadable: {exc}")
    hashes: dict[str, str] = {}
    listed = candidate_meta.get("files") or []
    listed_paths = [f.get("path") for f in listed if isinstance(f, dict)]
    if sorted(listed_paths) != sorted(REQUIRED_CANDIDATE_FILES):
        issues.append("candidate file list does not match required candidate files")
    for entry in listed:
        if not isinstance(entry, dict):
            continue
        rel = entry.get("path")
        if not isinstance(rel, str) or rel not in REQUIRED_CANDIDATE_FILES:
            issues.append(f"unexpected candidate file entry: {rel!r}")
            continue
        fp = cdir / rel
        if not fp.is_file():
            issues.append(f"frozen file missing: {rel}")
            continue
        raw = fp.read_bytes()
        digest = sha256_hex(raw)
        hashes[rel] = digest
        if digest != entry.get("sha256"):
            issues.append(f"frozen file hash mismatch: {rel}")
        if len(raw) != entry.get("size_bytes"):
            issues.append(f"frozen file size mismatch: {rel}")
    if not issues:
        digest, cid2 = compute_candidate_hash(hashes)
        if f"sha256:{digest}" != candidate_meta.get("candidate_hash"):
            issues.append("candidate_hash does not match frozen files")
        if cid2 != cid:
            issues.append("candidate_id does not match frozen files")
    return issues
