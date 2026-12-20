#!/usr/bin/env python3
"""Audit a delivered run export and write a compact verification-evidence record.

Usage (project root):
    python scripts/export_evidence.py --run-id run-20261220-123456-abcdef
    python scripts/export_evidence.py --run-id <id> --root <project_root> --out <path.json>

- Re-verifies ``output/<run_id>/`` with G-MAN-01 (manifest hashes, bindings,
  clean review, Owner sign-off, all 10 gates) and ``delivery-manifest.sha256``.
- Writes a JSON audit record (default ``docs/verification-evidence/<run_id>.json``)
  without modifying the delivery export and without printing any secrets.
- Exit code 0 when valid, 1 when the manifest/export fails verification.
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
    parser = argparse.ArgumentParser(description="Verify a delivered run and export an evidence audit record")
    parser.add_argument("--run-id", required=True, help="delivered run id under output/<run_id>/")
    parser.add_argument("--root", default=str(REPO_ROOT), help="project root (default: repository root)")
    parser.add_argument("--out", default=None, help="output JSON path (default: docs/verification-evidence/<run_id>.json)")
    args = parser.parse_args(argv)
    root = Path(args.root)

    from app.core import manifest as manifest_mod
    from app.core.artifacts import atomic_write_json, read_json, sha256_file, utc_now_iso
    from app.core.inputs import load_subject_inputs
    from app.core.recorded import RECORDED_RUN_ID_RE

    run_id = args.run_id
    if not RECORDED_RUN_ID_RE.match(run_id):
        print(json.dumps({"ok": False, "error": f"invalid run_id: {run_id!r}"}, ensure_ascii=False))
        return 1
    out_dir = root / "output" / run_id
    man_path = out_dir / "delivery-manifest.json"
    sha_path = out_dir / "delivery-manifest.sha256"
    if not man_path.is_file() or not sha_path.is_file():
        print(json.dumps({"ok": False, "error": "output/<run_id>/delivery-manifest.json or .sha256 missing"}, ensure_ascii=False))
        return 1
    try:
        manifest = read_json(man_path)
        request_type = (manifest.get("run") or {}).get("request_type")
        inputs = load_subject_inputs(root, for_update=(request_type == "update"))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"cannot load inputs/manifest: {type(exc).__name__}: {exc}"[:300]}, ensure_ascii=False))
        return 1
    findings = manifest_mod.check_manifest(
        manifest, out_dir, inputs.config, manifest_file=man_path, manifest_sha_file=sha_path
    )
    audit: dict = {
        "schema_version": "1.0",
        "kind": "verification-evidence-record",
        "exported_at": utc_now_iso(),
        "run_id": run_id,
        "manifest_sha256": sha256_file(man_path),
        "verification": {
            "gate": "G-MAN-01",
            "status": "pass" if not findings else "fail",
            "finding_count": len(findings),
            "findings": [
                {"code": f.get("code"), "severity": f.get("severity"), "location": f.get("location"), "observation": f.get("observation")}
                for f in findings[:20]
            ],
        },
    }
    if not findings:
        outputs = read_json(out_dir / "model" / "outputs.json")
        tp = outputs.get("target_price") or {}
        evidence = read_json(out_dir / "evidence/index.json")
        run = manifest.get("run") or {}
        audit.update(
            {
                "mode": run.get("mode"),
                "request_type": run.get("request_type"),
                "parent_run_id": run.get("parent_run_id"),
                "event_id": run.get("event_id"),
                "as_of": run.get("as_of"),
                "workflow_outcome": manifest.get("workflow_outcome"),
                "candidate": manifest.get("candidate"),
                "evidence": {"count": manifest.get("evidence", {}).get("count"), "set_hash": manifest.get("evidence", {}).get("evidence_set_hash"), "origin": manifest.get("evidence", {}).get("origin"), "items_in_export": len(evidence.get("evidence_items") or [])},
                "model": {
                    "figures": len(outputs.get("figures") or []),
                    "tables": [t.get("table_id") for t in (outputs.get("tables") or []) if isinstance(t, dict)],
                    "target_price_figure": manifest.get("model", {}).get("target_price_figure"),
                    "rating": manifest.get("model", {}).get("rating"),
                    "target_price_display": tp.get("display"),
                    "target_price_value": tp.get("value"),
                    "target_price_is_illustrative": tp.get("is_illustrative"),
                    "target_price_rating": tp.get("rating"),
                    "target_price_method": tp.get("method"),
                },
                "reviews": [{"round": r.get("round"), "report_id": r.get("report_id"), "verdict": r.get("verdict"), "clean": r.get("clean")} for r in (manifest.get("reviews") or [])],
                "clean_review_streak": manifest.get("clean_review_streak"),
                "owner_signoff": manifest.get("owner_signoff"),
                "checks": [{"gate_id": c.get("gate_id"), "status": c.get("status")} for c in (manifest.get("checks") or [])],
                "known_limitations_count": len(manifest.get("known_limitations") or []),
                "open_findings": [{"finding_id": f.get("finding_id"), "severity": f.get("severity"), "observation": f.get("observation")} for f in (manifest.get("open_findings") or []) if isinstance(f, dict)],
                "artifacts": manifest.get("artifacts"),
            }
        )
    out_path = Path(args.out) if args.out else root / "docs" / "verification-evidence" / f"{run_id}.json"
    try:
        atomic_write_json(out_path, audit)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"cannot write audit file: {exc}"}, ensure_ascii=False))
        return 1
    summary = {
        "ok": not findings,
        "run_id": run_id,
        "manifest_sha256": audit["manifest_sha256"],
        "gate": "G-MAN-01",
        "status": audit["verification"]["status"],
        "findings": len(findings),
        "out": str(out_path),
    }
    if not findings:
        summary.update(
            {
                "as_of": audit.get("as_of"),
                "workflow_outcome": audit.get("workflow_outcome"),
                "evidence_count": audit.get("evidence", {}).get("count"),
                "target_price_display": audit.get("model", {}).get("target_price_display"),
                "clean_review_streak": audit.get("clean_review_streak"),
            }
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
