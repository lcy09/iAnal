"""RECORDED-REFERENCE snapshots: read-only replay of a real delivered run.

``save_recorded_snapshot`` copies a delivered ``output/<run_id>/`` directory into
``data/recorded/<run_id>/`` together with a ``recorded.json`` metadata file and
updates ``data/recorded/index.json``.  Recorded snapshots are static snapshots
of real completed runs — never live executions — and the UI labels them
"RECORDED-REFERENCE（只读回放，非实时）".
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from . import manifest as manifest_mod
from .artifacts import atomic_write_json, read_json, sha256_file, sha256_hex, utc_now_iso
from .errors import IAnalError, ValidationError
from .inputs import load_subject_inputs

RECORDED_DIR_REL = "data/recorded"
RECORDED_RUN_ID_RE = re.compile(r"^run-[A-Za-z0-9][A-Za-z0-9-]{5,60}$")
RECORDED_LABEL = "RECORDED-REFERENCE（只读回放，非实时）"


def recorded_root(root: str | Path) -> Path:
    return Path(root) / RECORDED_DIR_REL


def _safe_run_id(run_id: str) -> str:
    if not isinstance(run_id, str) or not RECORDED_RUN_ID_RE.match(run_id):
        raise ValidationError(f"invalid recorded run id: {run_id!r}")
    return run_id


def load_recorded_index(root: str | Path) -> list[dict]:
    base = recorded_root(root)
    idx = base / "index.json"
    items: list[dict] = []
    if idx.is_file():
        try:
            raw = read_json(idx)
            if isinstance(raw, list):
                items = [x for x in raw if isinstance(x, dict) and x.get("run_id")]
        except Exception:
            items = []
    if not items and base.is_dir():
        for d in sorted(base.iterdir()):
            if d.is_dir() and RECORDED_RUN_ID_RE.match(d.name) and (d / "recorded.json").is_file():
                try:
                    meta = read_json(d / "recorded.json")
                    if isinstance(meta, dict):
                        items.append(meta)
                except Exception:
                    continue
        items.sort(key=lambda m: str(m.get("recorded_at") or ""), reverse=True)
    return items


def load_recorded(root: str | Path, run_id: str) -> dict | None:
    try:
        rid = _safe_run_id(run_id)
    except ValidationError:
        return None
    p = recorded_root(root) / rid / "recorded.json"
    if not p.is_file():
        return None
    try:
        meta = read_json(p)
    except Exception:
        return None
    if not isinstance(meta, dict) or meta.get("run_id") != rid:
        return None
    return meta


def recorded_file(root: str | Path, run_id: str, relpath: str) -> Path | None:
    """Resolve an allowed file inside a recorded snapshot (read-only)."""

    try:
        rid = _safe_run_id(run_id)
    except ValidationError:
        return None
    if not manifest_mod.is_safe_relative_path(relpath):
        return None
    base = (recorded_root(root) / rid).resolve()
    p = (base / relpath).resolve()
    try:
        p.relative_to(base)
    except ValueError:
        return None
    return p if p.is_file() else None


def save_recorded_snapshot(root: str | Path, run_id: str, *, label: str | None = None, notes: str | None = None) -> dict:
    """Copy a verified delivered export into ``data/recorded/<run_id>/``."""

    root = Path(root)
    run_id = _safe_run_id(run_id)
    out_dir = root / "output" / run_id
    manifest_file = out_dir / "delivery-manifest.json"
    sha_file = out_dir / "delivery-manifest.sha256"
    if not manifest_file.is_file() or not sha_file.is_file():
        raise IAnalError(
            "交付导出不存在：请先对真实完成的 run 执行 Owner 批准（output/<run_id>/delivery-manifest.json）",
            code="export_not_found",
        )
    manifest = read_json(manifest_file)
    inputs = load_subject_inputs(root, for_update=(manifest.get("run", {}).get("request_type") == "update"))
    findings = manifest_mod.check_manifest(manifest, out_dir, inputs.config, manifest_file=manifest_file, manifest_sha_file=sha_file)
    if findings:
        raise IAnalError(
            "交付 manifest 未通过 G-MAN-01，不能生成回放快照",
            code="manifest_invalid",
            findings=findings,
        )
    if manifest.get("workflow_outcome") != "DELIVERED":
        raise IAnalError("仅 DELIVERED 的 run 可以生成 RECORDED-REFERENCE 快照", code="not_delivered")

    dest_root = recorded_root(root)
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / run_id
    tmp_dir = Path(tempfile.mkdtemp(prefix=f".{run_id}.", dir=str(dest_root)))
    try:
        staged = tmp_dir / "snapshot"
        shutil.copytree(out_dir, staged)
        meta = {
            "schema_version": "1.0",
            "mode": "RECORDED-REFERENCE",
            "label": label or RECORDED_LABEL,
            "run_id": run_id,
            "title": f"{manifest.get('company', {}).get('name', 'iAnal')} · {manifest.get('project', 'evident-research')} 研究备忘录回放",
            "request_type": (manifest.get("run") or {}).get("request_type"),
            "as_of": (manifest.get("run") or {}).get("as_of"),
            "recorded_at": utc_now_iso(),
            "source_mode": (manifest.get("run") or {}).get("mode"),
            "outcome": manifest.get("workflow_outcome"),
            "is_live": False,
            "notes": notes or "来自真实完成 run 的只读离线快照；不是实时运行，不构成投资建议。",
            "manifest_sha256": sha256_file(manifest_file),
            "artifacts": [
                {"path": p.relative_to(staged).as_posix(), "sha256": sha256_hex(p.read_bytes()), "bytes": p.stat().st_size}
                for p in sorted(staged.rglob("*")) if p.is_file() and p.name != "recorded.json"
            ],
        }
        atomic_write_json(staged / "recorded.json", meta)
        if dest.exists():
            shutil.rmtree(dest)
        staged.replace(dest)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    index = [x for x in load_recorded_index(root) if x.get("run_id") != run_id]
    index.append(meta)
    index.sort(key=lambda m: str(m.get("recorded_at") or ""), reverse=True)
    atomic_write_json(dest_root / "index.json", index)
    return meta
