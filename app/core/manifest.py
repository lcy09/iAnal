"""Delivery manifest schema, export helpers and G-MAN-01 verification.

The delivery manifest binds the delivered artifacts (bilingual memos, evidence
index, model outputs/tables, reviews, candidate metadata) to the frozen inputs,
candidate hash, gate results, clean review and Owner sign-off.  Verification
recomputes file hashes from disk and rejects any inconsistency.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from .artifacts import (
    atomic_write_text,
    canonical_json,
    compute_candidate_hash,
    sha256_hex,
)

REQUIRED_GATES = (
    "G-IN-01",
    "G-EVD-01",
    "G-PIT-01",
    "G-CIT-01",
    "G-NUM-01",
    "G-NUM-02",
    "G-CMP-01",
    "G-RPT-01",
    "G-MAN-01",
    "G-UPD-01",
)
_REQUIRED_ARTIFACTS = ("memo.zh.html", "memo.en.html", "evidence/index.json", "model/outputs.json")
_REVIEW_PATH_RE = re.compile(r"^reviews/round-\d{2}/review\.json$")
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def _mf(code: str, anchor: str, observation: str, required_fix: str, *, severity: str = "BLOCKER", category: str = "manifest") -> dict:
    return {
        "code": code,
        "severity": severity,
        "category": category,
        "language": "n/a",
        "location": {"artifact": "delivery-manifest.json", "anchor": anchor},
        "observation": observation,
        "required_fix": required_fix,
        "acceptance_check": "G-MAN-01 passes on the exported output directory",
    }


def is_safe_relative_path(path: object) -> bool:
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        return False
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return False
    if not _SAFE_PATH_RE.match(path):
        return False
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return False
    return True


def _is_iso(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    for parser in (date.fromisoformat, datetime.fromisoformat):
        try:
            parser(value)  # type: ignore[operator]
            return True
        except ValueError:
            continue
    return False


def verify_manifest_sha_file(manifest_file: Path, sha_file: Path) -> list[str]:
    issues: list[str] = []
    if not manifest_file.is_file():
        return ["delivery-manifest.json missing"]
    if not sha_file.is_file():
        return ["delivery-manifest.sha256 missing"]
    expected = sha256_hex(manifest_file.read_bytes())
    recorded = sha_file.read_text(encoding="utf-8").strip().split()[0] if sha_file.read_text(encoding="utf-8").strip() else ""
    if recorded != expected:
        issues.append("delivery-manifest.sha256 does not match delivery-manifest.json bytes")
    return issues


def check_manifest(
    manifest: dict,
    output_dir: str | Path,
    config: dict,
    *,
    manifest_file: str | Path | None = None,
    manifest_sha_file: str | Path | None = None,
) -> list[dict]:
    """G-MAN-01: return a list of findings (empty when the package is valid)."""

    out_dir = Path(output_dir)
    findings: list[dict] = []
    if not isinstance(manifest, dict):
        return [_mf("MAN_NOT_OBJECT", "manifest", "manifest is not a JSON object", "export a manifest object")]

    # ------------------------------------------------------------- top-level
    required_top = [
        "manifest_version", "company", "project", "run", "versions", "inputs", "candidate",
        "evidence", "model", "artifacts", "checks", "reviews", "clean_review_streak",
        "open_findings", "known_limitations", "owner_signoff", "workflow_outcome", "research_view_ref",
    ]
    for key in required_top:
        if key not in manifest:
            findings.append(_mf(f"MAN_MISSING_{key.upper()}", key, f"missing required manifest field: {key}", f"add {key} to the manifest"))

    company = manifest.get("company") if isinstance(manifest.get("company"), dict) else {}
    if company.get("id") != "ianal":
        findings.append(_mf("MAN_COMPANY_ID", "company.id", f"company.id must be 'ianal', got {company.get('id')!r}", "set company.id=ianal"))
    if manifest.get("project") != "evident-research":
        findings.append(_mf("MAN_PROJECT", "project", f"project must be 'evident-research', got {manifest.get('project')!r}", "set project=evident-research"))

    # -------------------------------------------------------------------- run
    run = manifest.get("run") if isinstance(manifest.get("run"), dict) else {}
    for key in ("run_id", "request_type", "outcome", "mode", "as_of", "created_at"):
        if not run.get(key):
            findings.append(_mf(f"MAN_RUN_{key.upper()}", f"run.{key}", f"run.{key} missing", f"set run.{key}"))
    if run.get("request_type") not in {"initiation", "update"}:
        findings.append(_mf("MAN_RUN_REQUEST_TYPE", "run.request_type", f"invalid request_type {run.get('request_type')!r}", "use initiation or update"))
    if run.get("outcome") != "DELIVERED":
        findings.append(_mf("MAN_RUN_OUTCOME", "run.outcome", f"run.outcome must be DELIVERED, got {run.get('outcome')!r}", "only delivered runs can be exported"))
    if manifest.get("workflow_outcome") != "DELIVERED":
        findings.append(_mf("MAN_WORKFLOW_OUTCOME", "workflow_outcome", f"workflow_outcome must be DELIVERED, got {manifest.get('workflow_outcome')!r}", "record workflow_outcome=DELIVERED only after approval"))
    if run.get("request_type") == "update" and not run.get("parent_run_id"):
        findings.append(_mf("MAN_UPDATE_PARENT", "run.parent_run_id", "update run manifest must record parent_run_id", "link linked update run to its parent run"))
    if run.get("as_of") and not _is_iso(run.get("as_of")):
        findings.append(_mf("MAN_RUN_ASOF", "run.as_of", f"run.as_of is not an ISO date: {run.get('as_of')!r}", "use YYYY-MM-DD"))

    # --------------------------------------------------------------- versions
    versions = manifest.get("versions") if isinstance(manifest.get("versions"), dict) else {}
    if not versions.get("prompt_version"):
        findings.append(_mf("MAN_PROMPT_VERSION", "versions.prompt_version", "versions.prompt_version missing", "record prompt version"))
    if not versions.get("config_hash"):
        findings.append(_mf("MAN_CONFIG_HASH", "versions.config_hash", "versions.config_hash missing", "record config hash"))
    if versions.get("template_version") != config.get("template_version"):
        findings.append(_mf("MAN_TEMPLATE_VERSION", "versions.template_version", f"template_version mismatch: {versions.get('template_version')!r} != {config.get('template_version')!r}", "use the configured template version"))
    if list(versions.get("report_languages") or []) != list(config.get("report_languages") or []):
        findings.append(_mf("MAN_LANGUAGES", "versions.report_languages", "report_languages must equal config.report_languages (zh-CN, en)", "record both required report languages"))

    inputs = manifest.get("inputs") if isinstance(manifest.get("inputs"), dict) else {}
    if not inputs.get("data_manifest_hash"):
        findings.append(_mf("MAN_INPUT_DATA_HASH", "inputs.data_manifest_hash", "inputs.data_manifest_hash missing", "record frozen data manifest hash"))
    if not inputs.get("brief_hash"):
        findings.append(_mf("MAN_INPUT_BRIEF_HASH", "inputs.brief_hash", "inputs.brief_hash missing", "record frozen brief hash"))

    # --------------------------------------------------------------- artifacts
    artifacts = manifest.get("artifacts")
    by_path: dict[str, dict] = {}
    if not isinstance(artifacts, list) or not artifacts:
        findings.append(_mf("MAN_ARTIFACTS_MISSING", "artifacts", "artifacts must be a non-empty list", "list all delivered artifacts with hashes"))
    else:
        out_resolved = out_dir.resolve()
        for idx, art in enumerate(artifacts):
            if not isinstance(art, dict):
                findings.append(_mf("MAN_ARTIFACT_ENTRY", f"artifacts[{idx}]", "artifact entry is not an object", "fix artifact entry"))
                continue
            path = art.get("path")
            anchor = str(path or f"artifacts[{idx}]")
            if not is_safe_relative_path(path):
                findings.append(_mf("MAN_ARTIFACT_PATH", anchor, f"unsafe or invalid artifact path: {path!r}", "use a safe relative POSIX path inside the output directory"))
                continue
            if path in by_path:
                findings.append(_mf("MAN_ARTIFACT_DUPLICATE", anchor, f"duplicate artifact path: {path}", "list each artifact once"))
                continue
            fp = out_dir / path
            try:
                fp.resolve().relative_to(out_resolved)
            except ValueError:
                findings.append(_mf("MAN_ARTIFACT_ESCAPE", anchor, f"artifact path escapes output directory: {path}", "keep artifacts inside output/<run_id>/"))
                continue
            if not isinstance(art.get("role"), str) or not art.get("role"):
                findings.append(_mf("MAN_ARTIFACT_ROLE", anchor, f"artifact {path} missing role", "add a role for the artifact"))
            if not fp.is_file():
                findings.append(_mf("MAN_ARTIFACT_FILE_MISSING", anchor, f"artifact file missing on disk: {path}", "export the artifact file"))
                continue
            raw = fp.read_bytes()
            if art.get("sha256") != sha256_hex(raw):
                findings.append(_mf("MAN_ARTIFACT_SHA_MISMATCH", anchor, f"sha256 mismatch for artifact {path}", "re-export artifact and rebuild the manifest"))
            if art.get("bytes") != len(raw):
                findings.append(_mf("MAN_ARTIFACT_SIZE_MISMATCH", anchor, f"byte size mismatch for artifact {path}", "re-export artifact and rebuild the manifest"))
            by_path[path] = art
        for req in _REQUIRED_ARTIFACTS:
            if req not in by_path:
                findings.append(_mf("MAN_REQUIRED_ARTIFACT", req, f"required artifact missing from manifest/disk: {req}", f"export {req} and register it"))
        if not any(_REVIEW_PATH_RE.match(p) for p in by_path):
            findings.append(_mf("MAN_NO_REVIEW_ARTIFACT", "reviews", "no review artifact (reviews/round-XX/review.json) delivered", "export the clean Reviewer report"))
        if "candidate.json" not in by_path:
            findings.append(_mf("MAN_NO_CANDIDATE_ARTIFACT", "candidate.json", "candidate.json artifact missing", "export frozen candidate metadata"))

    # ----------------------------------------------------------------- evidence
    ev = manifest.get("evidence") if isinstance(manifest.get("evidence"), dict) else {}
    if ev.get("origin") != "public":
        findings.append(_mf("MAN_EVIDENCE_ORIGIN", "evidence.origin", "evidence.origin must be 'public'", "use public sources only"))
    if not isinstance(ev.get("count"), int) or ev.get("count", 0) <= 0:
        findings.append(_mf("MAN_EVIDENCE_COUNT", "evidence.count", "evidence.count must be a positive integer", "record the delivered evidence count"))
    if not ev.get("evidence_set_hash"):
        findings.append(_mf("MAN_EVIDENCE_HASH", "evidence.evidence_set_hash", "evidence.evidence_set_hash missing", "record the evidence set hash"))
    if "evidence/index.json" in by_path:
        try:
            ev_doc = json.loads((out_dir / "evidence/index.json").read_text(encoding="utf-8"))
            items = ev_doc.get("evidence_items") if isinstance(ev_doc, dict) else None
            if not isinstance(items, list) or not items:
                findings.append(_mf("MAN_EVIDENCE_INDEX", "evidence/index.json", "evidence index has no evidence_items", "export evidence items"))
            else:
                if len(items) != ev.get("count"):
                    findings.append(_mf("MAN_EVIDENCE_COUNT_MISMATCH", "evidence.count", f"evidence.count {ev.get('count')} != evidence index items {len(items)}", "rebuild manifest from exported evidence index"))
                if any(not isinstance(it, dict) or it.get("origin") != "public" for it in items):
                    findings.append(_mf("MAN_EVIDENCE_ITEM_ORIGIN", "evidence/index.json", "evidence index contains non-public or malformed items", "use public evidence items only"))
                from ..tools.evidence import evidence_set_hash  # lazy import

                if evidence_set_hash(ev_doc) != ev.get("evidence_set_hash"):
                    findings.append(_mf("MAN_EVIDENCE_SET_HASH", "evidence.evidence_set_hash", "evidence_set_hash does not match exported evidence index", "recompute evidence_set_hash from evidence items"))
        except Exception as exc:
            findings.append(_mf("MAN_EVIDENCE_INDEX_UNREADABLE", "evidence/index.json", f"evidence index unreadable: {exc}", "re-export a valid JSON evidence index"))

    # -------------------------------------------------------------------- model
    model = manifest.get("model") if isinstance(manifest.get("model"), dict) else {}
    if model.get("target_price_figure") != "FIG-TARGET-PRICE":
        findings.append(_mf("MAN_MODEL_TARGET_FIGURE", "model.target_price_figure", "model.target_price_figure must be 'FIG-TARGET-PRICE'", "bind the illustrative target price figure"))
    if "rating" not in model or model.get("rating") is not None:
        findings.append(_mf("MAN_MODEL_RATING", "model.rating", "model.rating must be null (no rating)", "set model.rating=null; ratings are not allowed"))
    if "model/outputs.json" in by_path:
        try:
            outputs = json.loads((out_dir / "model/outputs.json").read_text(encoding="utf-8"))
            if sha256_hex((out_dir / "model/outputs.json").read_bytes()) != model.get("outputs_hash"):
                findings.append(_mf("MAN_MODEL_OUTPUTS_HASH", "model.outputs_hash", "model.outputs_hash does not match exported model/outputs.json", "recompute outputs_hash from the exported file"))
            tp = outputs.get("target_price") if isinstance(outputs, dict) else None
            if not isinstance(tp, dict):
                findings.append(_mf("MAN_MODEL_TARGET_PRICE", "model/outputs.json", "model outputs missing target_price object", "export a valid figure registry"))
            else:
                if tp.get("figure_id") != "FIG-TARGET-PRICE":
                    findings.append(_mf("MAN_MODEL_TARGET_PRICE_ID", "model.target_price.figure_id", "target price figure_id must be FIG-TARGET-PRICE", "use FIG-TARGET-PRICE"))
                if tp.get("rating") is not None:
                    findings.append(_mf("MAN_TARGET_PRICE_RATING", "model.target_price.rating", "target price rating must be null", "set rating=null; no investment rating is allowed"))
                if tp.get("is_illustrative") is not True:
                    findings.append(_mf("MAN_TARGET_PRICE_ILLUSTRATIVE", "model.target_price.is_illustrative", "target price must have is_illustrative=true", "mark the target price as illustrative"))
            figs = outputs.get("figures") if isinstance(outputs, dict) else None
            if not isinstance(figs, list) or not any(isinstance(f, dict) and f.get("figure_id") == "FIG-TARGET-PRICE" for f in figs):
                findings.append(_mf("MAN_TARGET_PRICE_FIGURE", "model/outputs.json", "figures[] must include FIG-TARGET-PRICE", "register the target price figure"))
        except Exception as exc:
            findings.append(_mf("MAN_MODEL_OUTPUTS_UNREADABLE", "model/outputs.json", f"model outputs unreadable: {exc}", "re-export valid model outputs"))

    # ------------------------------------------------------------------ candidate
    cand = manifest.get("candidate") if isinstance(manifest.get("candidate"), dict) else {}
    if not cand.get("candidate_id") or not cand.get("candidate_hash"):
        findings.append(_mf("MAN_CANDIDATE", "candidate", "candidate_id and candidate_hash are required", "bind the frozen candidate"))
    if "candidate.json" in by_path:
        try:
            cm = json.loads((out_dir / "candidate.json").read_text(encoding="utf-8"))
            if cm.get("candidate_id") != cand.get("candidate_id") or cm.get("candidate_hash") != cand.get("candidate_hash"):
                findings.append(_mf("MAN_CANDIDATE_MISMATCH", "candidate", "candidate.json does not match manifest.candidate", "export the candidate metadata of the approved candidate"))
            files = cm.get("files") if isinstance(cm, dict) else None
            if isinstance(files, list) and all(isinstance(f, dict) and f.get("path") and f.get("sha256") for f in files):
                digest, cid = compute_candidate_hash({f["path"]: f["sha256"] for f in files})
                if f"sha256:{digest}" != cm.get("candidate_hash") or cid != cm.get("candidate_id"):
                    findings.append(_mf("MAN_CANDIDATE_HASH", "candidate.json", "candidate.json hash does not recompute from its file list", "re-export the untampered frozen candidate metadata"))
        except Exception as exc:
            findings.append(_mf("MAN_CANDIDATE_UNREADABLE", "candidate.json", f"candidate.json unreadable: {exc}", "re-export candidate metadata"))

    # -------------------------------------------------------------------- reviews
    reviews = manifest.get("reviews")
    required_clean = int((config.get("policy") or {}).get("required_clean_reviews", 1))
    blocking = set((config.get("policy") or {}).get("blocking_severities", ["BLOCKER", "MAJOR"]))
    clean_ok = False
    if not isinstance(reviews, list) or not reviews:
        findings.append(_mf("MAN_NO_REVIEWS", "reviews", "manifest must list at least one valid review", "record the clean Reviewer report"))
    else:
        for idx, rev in enumerate(reviews):
            if not isinstance(rev, dict):
                findings.append(_mf("MAN_REVIEW_ENTRY", f"reviews[{idx}]", "review entry is not an object", "fix review entry"))
                continue
            path = rev.get("file") or rev.get("path")
            anchor = str(path or f"reviews[{idx}]")
            if path not in by_path:
                findings.append(_mf("MAN_REVIEW_FILE", anchor, f"review file missing from artifacts: {path!r}", "export the review JSON and register it"))
                continue
            if rev.get("candidate_hash") != cand.get("candidate_hash") or rev.get("candidate_id") != cand.get("candidate_id"):
                findings.append(_mf("MAN_REVIEW_CANDIDATE_BINDING", anchor, "review entry candidate binding differs from manifest.candidate", "only bind the clean review of the approved candidate"))
            try:
                rj = json.loads((out_dir / path).read_text(encoding="utf-8"))
            except Exception as exc:
                findings.append(_mf("MAN_REVIEW_UNREADABLE", anchor, f"review file unreadable: {exc}", "re-export the review JSON"))
                continue
            if rj.get("candidate_hash") != cand.get("candidate_hash") or rj.get("candidate_id") != cand.get("candidate_id"):
                findings.append(_mf("MAN_REVIEW_JSON_BINDING", anchor, "review.json candidate hash/id does not match manifest.candidate", "only export the review of the frozen candidate"))
            rfindings = rj.get("findings") if isinstance(rj.get("findings"), list) else []
            rev_blocking = [f for f in rfindings if isinstance(f, dict) and f.get("severity") in blocking]
            entry_bad = rev.get("verdict") != "clean" or rev.get("clean") is not True
            file_bad = rj.get("verdict") != "clean" or bool(rev_blocking)
            if rj.get("report_id") != rev.get("report_id"):
                findings.append(_mf("MAN_REVIEW_ENTRY_MISMATCH", anchor, f"manifest review entry report_id {rev.get('report_id')!r} differs from exported review.json {rj.get('report_id')!r}", "keep manifest.reviews consistent with exported review files"))
            if entry_bad or file_bad:
                findings.append(_mf("MAN_REVIEW_NOT_CLEAN", anchor, f"review {rv_id(rj)} is not clean (entry_verdict={rev.get('verdict')!r}, file_verdict={rj.get('verdict')!r}, blocking={len(rev_blocking)})", "deliver only after a valid clean review"))
            else:
                clean_ok = True
    if not isinstance(manifest.get("clean_review_streak"), int) or manifest.get("clean_review_streak", 0) < required_clean:
        findings.append(_mf("MAN_CLEAN_STREAK", "clean_review_streak", f"clean_review_streak must be >= {required_clean}", "record the clean review streak"))
    if manifest.get("reviews") and not clean_ok:
        findings.append(_mf("MAN_NO_CLEAN_REVIEW", "reviews", "no clean review bound to the approved candidate", "deliver only with a clean review for this candidate"))

    # -------------------------------------------------------------- open findings
    open_findings = manifest.get("open_findings")
    if not isinstance(open_findings, list):
        findings.append(_mf("MAN_OPEN_FINDINGS", "open_findings", "open_findings must be a list", "list unresolved findings (blocking must be empty)"))
    else:
        blocking_open = [f for f in open_findings if isinstance(f, dict) and f.get("severity") in blocking]
        if blocking_open:
            findings.append(_mf("MAN_BLOCKING_OPEN", "open_findings", f"unresolved blocking findings present: {len(blocking_open)}", "resolve all BLOCKER/MAJOR findings before delivery"))
    if not isinstance(manifest.get("known_limitations"), list):
        findings.append(_mf("MAN_KNOWN_LIMITATIONS", "known_limitations", "known_limitations must be a list", "record MINOR findings/known limitations"))

    # ------------------------------------------------------------- owner signoff
    signoff = manifest.get("owner_signoff") if isinstance(manifest.get("owner_signoff"), dict) else {}
    if signoff.get("required") is not True:
        findings.append(_mf("MAN_SIGNOFF_REQUIRED", "owner_signoff.required", "owner_signoff.required must be true", "require Owner sign-off"))
    if signoff.get("status") != "approved":
        findings.append(_mf("MAN_SIGNOFF_STATUS", "owner_signoff.status", f"owner_signoff.status must be 'approved', got {signoff.get('status')!r}", "obtain Owner approval before delivery"))
    if not signoff.get("signed_by"):
        findings.append(_mf("MAN_SIGNOFF_BY", "owner_signoff.signed_by", "owner_signoff.signed_by missing", "record who approved delivery"))
    if not signoff.get("signed_at") or not _is_iso(signoff.get("signed_at")):
        findings.append(_mf("MAN_SIGNOFF_AT", "owner_signoff.signed_at", "owner_signoff.signed_at missing or not ISO date", "record ISO approval date"))
    if not signoff.get("decision_ref"):
        findings.append(_mf("MAN_SIGNOFF_REF", "owner_signoff.decision_ref", "owner_signoff.decision_ref missing", "record the approval decision reference"))

    # --------------------------------------------------------------------- checks
    checks = manifest.get("checks")
    required_gates = list((config.get("checks") or {}).get("required") or REQUIRED_GATES)
    if not isinstance(checks, list):
        findings.append(_mf("MAN_CHECKS", "checks", "checks must be a list of gate results", "record all gate results"))
    else:
        status_by_gate = {}
        for c in checks:
            if isinstance(c, dict) and c.get("gate_id"):
                status_by_gate[c["gate_id"]] = c.get("status")
        for gid in required_gates:
            if status_by_gate.get(gid) != "pass":
                findings.append(_mf("MAN_GATE_NOT_PASS", f"checks.{gid}", f"required gate {gid} is missing or not pass", "include passing results for all 10 gates"))
        for gid, status in status_by_gate.items():
            if status != "pass":
                findings.append(_mf("MAN_GATE_FAILED", f"checks.{gid}", f"gate {gid} status is {status!r}", "resolve failing gates before delivery"))

    # ---------------------------------------------------------- research view ref
    refs = manifest.get("research_view_ref")
    if not isinstance(refs, list) or "memo.zh.html#summary" not in refs or "memo.en.html#summary" not in refs:
        findings.append(_mf("MAN_VIEW_REF", "research_view_ref", "research_view_ref must reference both memo summary anchors", "include memo.zh.html#summary and memo.en.html#summary"))

    # ------------------------------------------------------- manifest sha file
    if manifest_file is not None and manifest_sha_file is not None:
        for issue in verify_manifest_sha_file(Path(manifest_file), Path(manifest_sha_file)):
            findings.append(_mf("MAN_SHA_FILE", "delivery-manifest.sha256", issue, "write delivery-manifest.sha256 as the sha256 of delivery-manifest.json"))
    return findings


def rv_id(review: dict) -> str:
    return str(review.get("report_id") or review.get("finding_id") or "review")


def write_manifest_bundle(output_dir: str | Path, manifest: dict) -> dict:
    """Write ``delivery-manifest.json`` and ``delivery-manifest.sha256``."""

    out = Path(output_dir)
    manifest_path = out / "delivery-manifest.json"
    atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    digest = sha256_hex(manifest_path.read_bytes())
    atomic_write_text(out / "delivery-manifest.sha256", digest + "\n")
    return {"manifest_file": manifest_path, "sha_file": out / "delivery-manifest.sha256", "sha256": digest}


def canonical_manifest_digest(manifest: dict) -> str:
    return sha256_hex(canonical_json(manifest).encode("utf-8"))
