"""Reviewer agent (LLM, fresh context each round) — produces structured review.json."""

from __future__ import annotations

import json

from app.core import gates

from .common import AgentOutputError, json_user, load_prompt, with_output_spec

REVIEW_SPEC = """{
  "report_id": "REV-R<round>-01",
  "reviewer_role": "reviewer",
  "run_id": "...",
  "round": 1,
  "candidate_id": "cand-...",
  "candidate_hash": "sha256:...",
  "evidence_set_hash": "sha256:...",
  "input_version": {"data_manifest_hash": "...", "config_hash": "...", "brief_hash": "..."},
  "verdict": "clean|findings",
  "findings": [
    {"finding_id": "F-R1-001", "severity": "BLOCKER|MAJOR|MINOR|NOTE", "category": "citation|pit|numeric|valuation|assumption|risk|wording|completeness|bilingual|target_price",
     "language": "zh|en|both", "location": {"artifact": "draft.zh.md", "anchor": "§valuation"},
     "observation": "verifiable observation", "evidence_refs": ["EV-000001"],
     "required_fix": "minimal required fix", "acceptance_check": "verifiable acceptance check"}
  ],
  "checked_scope": ["citation", "pit", "numeric", "valuation", "target_price", "bilingual", "wording", "risks"],
  "summary": "one-line conclusion"
}"""

CHECKED_SCOPE = ["citation", "pit", "numeric", "valuation", "target_price", "bilingual", "wording", "risks"]


class Reviewer:
    """Builds the isolated Reviewer prompt from frozen candidate files only."""

    def review_request(self, inputs, state: dict, candidate: dict) -> tuple[str, str, str]:
        system_prompt = load_prompt("reviewer.md") + "\n\n" + load_prompt("review_rubric.md", subdir="references")
        system = with_output_spec(system_prompt, REVIEW_SPEC)
        evidence_doc = candidate["evidence"]
        outputs = candidate["outputs"]
        assumptions_doc = candidate["assumptions"]
        drafts = candidate["drafts"]
        cand = state["candidate"]
        payload = {
            "task": "reviewer_review",
            "run_id": state["run_id"],
            "run_type": state.get("run_type") or "initiation",
            "as_of": state.get("as_of"),
            "round": state["round"],
            "candidate_id": cand["candidate_id"],
            "candidate_hash": cand["candidate_hash"],
            "evidence_set_hash": cand["evidence_set_hash"],
            "input_version": {
                "data_manifest_hash": state["data_manifest_hash"],
                "config_hash": state["config_hash"],
                "brief_hash": state["brief_hash"],
            },
            "checked_scope": list(CHECKED_SCOPE),
            "candidate": {
                "draft_zh": drafts["zh"],
                "draft_en": drafts["en"],
                "evidence_items": evidence_doc.get("evidence_items", []),
                "assumptions": assumptions_doc.get("assumptions", []),
                "model_outputs": {
                    "as_of": outputs.get("as_of"),
                    "currency": outputs.get("currency"),
                    "units": outputs.get("units"),
                    "figures": outputs.get("figures", []),
                    "target_price": outputs.get("target_price"),
                    "tables": outputs.get("tables", []),
                },
            },
            "policy": {
                "blocking_severities": list((inputs.config.get("policy") or {}).get("blocking_severities", ["BLOCKER", "MAJOR"])),
                "required_clean_reviews": (inputs.config.get("policy") or {}).get("required_clean_reviews", 1),
                "allow_rating": False,
                "allow_target_price": True,
            },
            "rules": [
                "You are the independent Reviewer: use ONLY the frozen candidate bundle above and the review rules; do not assume access to any working drafts.",
                (
                    f"This review is a Controller-authorized linked UPDATE run (run_type='update') with as_of={state.get('as_of')} "
                    f"(the update event available_at; e.g. 2026-10-29). Evidence with available_at <= {state.get('as_of')} — including the 2026Q3 report and 2026-10-28/29 media — is in scope and valid. "
                    f"Do NOT apply the initial-run 2026-09-30 cutoff and do NOT claim this run's as_of is 2026-09-30. "
                    f"Check instead that the candidate reflects the authorized as_of={state.get('as_of')} and that no evidence with available_at > {state.get('as_of')} is used."
                    if (state.get("run_type") or "initiation") == "update"
                    else f"This review is an INITIAL run (run_type='initiation') with as_of={state.get('as_of')} (Controller-authorized cutoff 2026-09-30). Evidence or draft claims based on information available after as_of are point-in-time violations."
                ),
                "Check citation existence & semantic support, point-in-time, numbers/valuation/target-price assumptions, bilingual zh/en consistency, risks/counterarguments, structure/disclosures/wording.",
                "All figures were independently recomputed by Python `finance.verify_registry` with tolerance 0 (G-NUM-02 passed). Unit convention for DCF figures: `fcf_forecast` is in CNY million per year, `shares` is in MILLIONS of shares (e.g. 470.028217 means 470,028,217 shares), `net_cash` is in CNY million, and `dcf_per_share` = (PV(FCF years 1..N at WACC) + PV(FCF_N*(1+g)/(WACC-g) at year N) + net_cash) / shares in CNY per share. Example: base FCF [300,800,1500,2400,3600], WACC 10%, g 3%, shares 470.028217 million => equity value about 38,824 CNY million => about ¥82.60 per share. Do NOT treat `shares` as a share count and do NOT flag DCF/sensitivity arithmetic as inconsistent unless you can show a concrete formula error under these conventions; verify disclosure of assumptions, consistency, semantic citation support, period attribution, bilingual parity and risks.",
                "Only raise a finding when a concrete, verifiable requirement is violated; do not require content that the frozen candidate or evidence does not support.",
                "Return verdict 'clean' ONLY if there are zero unresolved BLOCKER/MAJOR findings (MINOR/NOTE allowed); otherwise verdict 'findings' with at least one finding.",
                "Each finding must be locatable and have observation, required_fix and a verifiable acceptance_check.",
                    "Echo run_id, round, candidate_id, candidate_hash, evidence_set_hash and input_version EXACTLY as provided; include all checked_scope categories; output one JSON object only.",
            ],
        }
        return system, json_user(payload), "reviewer_review"

    def validate_review(self, obj, inputs, state: dict) -> dict:
        if not isinstance(obj, dict):
            raise AgentOutputError("reviewer output must be a JSON object")
        res, findings = gates.validate_review_report(obj, gates.expected_review_binding(inputs, state))
        if res["status"] != "pass":
            msgs = [f"{f.get('code')}: {str(f.get('observation', ''))[:120]}" for f in findings[:6]]
            raise AgentOutputError("review.json failed G-RPT-01 validation: " + "; ".join(msgs))
        # persist only JSON-serialisable copy
        try:
            json.dumps(obj, ensure_ascii=False)
        except Exception as exc:
            raise AgentOutputError(f"review.json is not JSON serialisable: {exc}") from exc
        return obj
