#!/usr/bin/env python3
"""Build the read-only GitHub Pages static replay site from ``data/recorded/`` snapshots.

Usage (project root)::

    python -X utf8 scripts/build_pages.py --out _site

Output layout (all links are relative so the site works under ``https://<user>.github.io/iAnal/``)::

    _site/index.html
    _site/about.html
    _site/404.html
    _site/recorded/index.html
    _site/recorded/<run_id>/index.html
    _site/recorded/<run_id>/memo/zh.html  (frozen memo.zh.html; visible [EV-000001] labels compacted to [EV-001])
    _site/recorded/<run_id>/memo/en.html  (frozen memo.en.html; display labels compacted; anchors/data IDs unchanged)
    _site/recorded/<run_id>/manifest.json, manifest.sha256, evidence.json, model.json, review.json,
                               recorded.json, candidate.json, tables/*.csv
    _site/assets/style.css, static_pages.css, replay.js
    _site/.nojekyll

Every page is static, read-only and labelled ``STATIC 回放，非实时``.  The build never reads
``.env``, ``runs/`` or calls any LLM/API; it only uses committed ``data/recorded/`` snapshots.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

APP_DIR = REPO_ROOT / "app"
TEMPLATES_DIR = APP_DIR / "templates" / "static_pages"
STATIC_DIR = APP_DIR / "static"

REQUEST_TYPE_ZH = {"initiation": "首次覆盖", "update": "2026Q3 季报更新"}
SITE_NAME = "iAnal STATIC 回放（非实时）"


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"expected JSON object: {path.name}")
    return data


def _copy_exact(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def _copy_memo_display(src: Path, dst: Path) -> None:
    """Copy a frozen memo for static display, shortening only visible [EV-000001] labels."""

    from app.tools.report import display_evidence_labels_html

    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes().decode("utf-8")
    dst.write_bytes(display_evidence_labels_html(raw).encode("utf-8"))


def _prepare_out_dir(root: Path, out: Path) -> Path:
    root_r = root.resolve()
    out_r = out.resolve()
    if out_r == root_r or out_r == root_r.parent or out_r.parent == out_r:
        raise RuntimeError(f"refusing unsafe pages output directory: {out}")
    if out.exists():
        if not out.is_dir():
            raise RuntimeError(f"pages output path exists and is not a directory: {out}")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    return out


def _load_snapshot(root: Path, run_id: str) -> dict:
    from app.core import recorded as recorded_mod

    snapi = recorded_mod.recorded_root(root) / run_id
    meta = recorded_mod.load_recorded(root, run_id)
    if meta is None:
        raise RuntimeError(f"recorded snapshot metadata missing for {run_id}")
    required = [
        "recorded.json",
        "memo.zh.html",
        "memo.en.html",
        "delivery-manifest.json",
        "delivery-manifest.sha256",
        "evidence/index.json",
        "model/outputs.json",
    ]
    missing = [rel for rel in required if not (snapi / rel).is_file()]
    if missing:
        raise RuntimeError(f"recorded snapshot {run_id} incomplete: missing {', '.join(missing)}")

    manifest = _read_json(snapi / "delivery-manifest.json")
    model = _read_json(snapi / "model" / "outputs.json")
    evidence_doc = _read_json(snapi / "evidence" / "index.json")
    run_info = manifest.get("run") if isinstance(manifest.get("run"), dict) else {}
    rec = dict(meta)
    rec.setdefault("run_id", run_id)
    rec.setdefault("as_of", run_info.get("as_of"))
    rec.setdefault("outcome", run_info.get("outcome"))
    rec.setdefault("request_type", run_info.get("request_type"))

    request_type = str(run_info.get("request_type") or rec.get("request_type") or "")
    request_type_zh = REQUEST_TYPE_ZH.get(request_type, request_type or "交付快照")
    target_price = model.get("target_price") if isinstance(model.get("target_price"), dict) else {}
    figures = model.get("figures") if isinstance(model.get("figures"), list) else []
    items = evidence_doc.get("evidence_items") if isinstance(evidence_doc.get("evidence_items"), list) else []
    ev_summary = manifest.get("evidence") if isinstance(manifest.get("evidence"), dict) else {}
    evidence_count = ev_summary.get("count")
    if not isinstance(evidence_count, int):
        evidence_count = len(items)

    tables = []
    tables_dir = snapi / "model" / "tables"
    if tables_dir.is_dir():
        for p in sorted(tables_dir.glob("*.csv")):
            tables.append({"file": p.name, "name": p.name, "table_id": p.stem})

    reviews = sorted(snapi.glob("reviews/round-*/review.json"))
    review_path = reviews[-1] if reviews else None
    review_verdict = ""
    if review_path is not None:
        try:
            rv = _read_json(review_path)
            review_verdict = str(rv.get("verdict") or "")
        except Exception:
            review_verdict = ""

    checks = manifest.get("checks") if isinstance(manifest.get("checks"), list) else []
    checks_passed = sum(1 for c in checks if isinstance(c, dict) and c.get("status") == "pass")
    owner_signoff = manifest.get("owner_signoff") if isinstance(manifest.get("owner_signoff"), dict) else {}
    manifest_sha256 = (snapi / "delivery-manifest.sha256").read_text(encoding="utf-8").strip().splitlines()[0].strip()

    info = {
        "run_id": run_id,
        "request_type": request_type,
        "request_type_raw": request_type or "—",
        "request_type_zh": request_type_zh,
        "as_of": str(rec.get("as_of") or run_info.get("as_of") or "—"),
        "outcome": str(rec.get("outcome") or run_info.get("outcome") or "DELIVERED"),
        "recorded_at": str(rec.get("recorded_at") or "—"),
        "label": str(rec.get("label") or recorded_mod.RECORDED_LABEL),
        "notes": str(rec.get("notes") or ""),
        "source_mode": str(rec.get("source_mode") or "LIVE"),
        "mode": str(rec.get("mode") or "RECORDED-REFERENCE"),
        "is_live": False,
        "parent_run_id": str(run_info.get("parent_run_id") or ""),
        "event_id": str(run_info.get("event_id") or ""),
        "run_round": run_info.get("round"),
        "target_price_display": str(target_price.get("display") or "—"),
        "target_price_is_illustrative": bool(target_price.get("is_illustrative")),
        "target_price_rating": target_price.get("rating"),
        "evidence_count": evidence_count,
        "figures_count": len(figures),
        "table_count": len(tables),
        "tables": tables,
        "review_verdict": review_verdict,
        "has_review": review_path is not None,
        "checks_passed": checks_passed,
        "checks_total": len(checks),
        "owner_signoff": owner_signoff,
        "manifest_sha256": manifest_sha256,
        "rec": rec,
    }
    return {"info": info, "source_dir": snapi, "review_path": review_path}


def _copy_snapshot_artifacts(item: dict, snap_out: Path) -> None:
    src = item["source_dir"]
    _copy_memo_display(src / "memo.zh.html", snap_out / "memo" / "zh.html")
    _copy_memo_display(src / "memo.en.html", snap_out / "memo" / "en.html")
    _copy_exact(src / "delivery-manifest.json", snap_out / "manifest.json")
    _copy_exact(src / "delivery-manifest.sha256", snap_out / "manifest.sha256")
    _copy_exact(src / "evidence" / "index.json", snap_out / "evidence.json")
    _copy_exact(src / "model" / "outputs.json", snap_out / "model.json")
    _copy_exact(src / "recorded.json", snap_out / "recorded.json")
    if (src / "candidate.json").is_file():
        _copy_exact(src / "candidate.json", snap_out / "candidate.json")
    tables_dir = src / "model" / "tables"
    if tables_dir.is_dir():
        for p in sorted(tables_dir.glob("*.csv")):
            _copy_exact(p, snap_out / "tables" / p.name)
    if item.get("review_path") is not None:
        _copy_exact(item["review_path"], snap_out / "review.json")


def build_pages(root: str | Path | None = None, out: str | Path | None = None) -> dict:
    """Build the static replay site; returns a JSON-serialisable summary."""

    from jinja2 import Environment, FileSystemLoader, select_autoescape

    from app.core import recorded as recorded_mod

    root_p = Path(root) if root is not None else REPO_ROOT
    out_p = Path(out) if out is not None else (REPO_ROOT / "_site")
    if not TEMPLATES_DIR.is_dir():
        raise RuntimeError(f"static page templates missing: {TEMPLATES_DIR}")
    index = recorded_mod.load_recorded_index(root_p)
    if not index:
        raise RuntimeError("没有可用的 RECORDED-REFERENCE 快照：请先运行 scripts/make_recorded.py --run-id <delivered_run_id>")
    out_p = _prepare_out_dir(root_p, out_p)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    def write_html(rel: str, template: str, **context: object) -> None:
        p = out_p / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        html = env.get_template(template).render(**context)
        p.write_text(html.replace("\r\n", "\n").replace("\r", "\n") + ("" if html.endswith("\n") else "\n"), encoding="utf-8", newline="\n")

    items: list[dict] = []
    seen: set[str] = set()
    for meta in index:
        rid = str(meta.get("run_id") or "")
        if not rid or rid in seen:
            continue
        seen.add(rid)
        item = _load_snapshot(root_p, rid)
        items.append(item)
    if not items:
        raise RuntimeError("没有可用的 RECORDED-REFERENCE 快照")

    snapshots = [it["info"] for it in items]
    for it in items:
        info = it["info"]
        rid = info["run_id"]
        snap_out = out_p / "recorded" / rid
        snap_out.mkdir(parents=True, exist_ok=True)
        _copy_snapshot_artifacts(it, snap_out)
        write_html(
            f"recorded/{rid}/index.html",
            "snapshot.html",
            prefix="../../",
            rec=info["rec"],
            request_type_zh=info["request_type_zh"],
            request_type_raw=info["request_type_raw"],
            parent_run_id=info["parent_run_id"],
            event_id=info["event_id"],
            target_price_display=info["target_price_display"],
            evidence_count=info["evidence_count"],
            figures_count=info["figures_count"],
            table_count=info["table_count"],
            tables=info["tables"],
            review_verdict=info["review_verdict"],
            run_round=info["run_round"],
            checks_passed=info["checks_passed"],
            checks_total=info["checks_total"],
            owner_signoff=info["owner_signoff"],
            has_review=info["has_review"],
            manifest_sha256=info["manifest_sha256"],
        )

    write_html("index.html", "index.html", prefix="", snapshots=snapshots)
    write_html("recorded/index.html", "recorded_index.html", prefix="../", snapshots=snapshots)
    write_html("about.html", "about.html", prefix="")
    write_html("404.html", "404.html", prefix="")

    assets_dir = out_p / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for name in ("style.css", "static_pages.css", "replay.js"):
        src_asset = STATIC_DIR / name
        if not src_asset.is_file():
            raise RuntimeError(f"static asset missing: {src_asset}")
        _copy_exact(src_asset, assets_dir / name)

    (out_p / ".nojekyll").write_text("", encoding="ascii")
    files = sorted(p.relative_to(out_p).as_posix() for p in out_p.rglob("*") if p.is_file())
    return {
        "ok": True,
        "site": SITE_NAME,
        "mode": "STATIC",
        "is_live": False,
        "label": "STATIC 回放，非实时",
        "out": str(out_p),
        "snapshots": [
            {
                "run_id": s["run_id"],
                "request_type": s["request_type"],
                "as_of": s["as_of"],
                "outcome": s["outcome"],
                "page": f"recorded/{s['run_id']}/index.html",
            }
            for s in snapshots
        ],
        "files_count": len(files),
        "files": files,
    }


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="Build the read-only GitHub Pages static replay site")
    parser.add_argument("--root", default=str(REPO_ROOT), help="project root containing data/recorded/ (default: repo root)")
    parser.add_argument("--out", default=str(REPO_ROOT / "_site"), help="output directory (default: <repo>/_site)")
    args = parser.parse_args(argv)
    try:
        summary = build_pages(args.root, args.out)
    except Exception as exc:  # surface a compact JSON error, never a traceback with secrets
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}, ensure_ascii=False))
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
