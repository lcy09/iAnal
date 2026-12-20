#!/usr/bin/env python3
"""Create a RECORDED-REFERENCE read-only replay snapshot from a delivered run.

Usage (project root):
    python scripts/make_recorded.py --run-id run-20261220-123456-abcdef

The source must be a real delivered export in ``output/<run_id>/`` that passes
G-MAN-01 (manifest verified).  The snapshot is written to
``data/recorded/<run_id>/`` with mode RECORDED-REFERENCE（只读回放，非实时）
and registered in ``data/recorded/index.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="Export a delivered run as a RECORDED-REFERENCE snapshot")
    parser.add_argument("--run-id", required=True, help="delivered run_id under output/<run_id>/")
    parser.add_argument("--root", default=str(REPO_ROOT), help="project root (default: repository root)")
    parser.add_argument("--label", default=None, help="optional custom label")
    parser.add_argument("--notes", default=None, help="optional note stored in recorded.json")
    args = parser.parse_args(argv)
    root = Path(args.root)

    from app.core.recorded import save_recorded_snapshot

    try:
        meta = save_recorded_snapshot(root, args.run_id, label=args.label, notes=args.notes)
    except Exception as exc:  # surface findings/messages as JSON, never a traceback with secrets
        out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:400]}
        findings = getattr(exc, "findings", None)
        if findings:
            out["findings"] = [{"code": f.get("code"), "observation": f.get("observation")} for f in findings[:10]]
        print(json.dumps(out, ensure_ascii=False))
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "run_id": meta.get("run_id"),
                "mode": meta.get("mode"),
                "label": meta.get("label"),
                "outcome": meta.get("outcome"),
                "as_of": meta.get("as_of"),
                "recorded_at": meta.get("recorded_at"),
                "directory": f"data/recorded/{meta.get('run_id')}",
                "artifacts": len(meta.get("artifacts") or []),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
