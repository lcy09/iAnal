"""Orchestrator agent (LLM): research plan + repair instructions (JSON only)."""

from __future__ import annotations

from .common import AgentOutputError, json_user, load_prompt, with_output_spec

PLAN_SPEC = """{
  "kind": "plan",
  "chapter_focus": {"summary": "...", "business": "...", "industry": "...", "financials": "...", "valuation": "...", "risks": "...", "appendix": "..."},
  "evidence_questions": ["4-8 concrete, checkable questions"],
  "model_scope": {
    "method": "DCF-led illustrative scenario model (explicit assumptions, no rating)",
    "scenarios": ["bear", "base", "bull"],
    "sensitivity_drivers": ["WACC", "terminal growth", "revenue growth", "margin"],
    "target_price_figure_id": "FIG-TARGET-PRICE",
    "rating_allowed": false
  },
  "notes": ["optional short notes"]
}"""

REPAIR_SPEC = """{
  "kind": "repair",
  "repair_items": [
    {"finding_ids": ["F-..."], "target_substep": "evidence|model|draft|all", "language": "zh|en|both|n/a",
     "instruction": "minimal concrete fix using only frozen evidence / tools",
     "acceptance_check": "directly verifiable acceptance condition"}
  ],
  "do_not_change": ["policy", "budgets", "source whitelist", "acceptance thresholds"],
  "notes": "..."
}"""

REPLACEMENT_REQUIRED = ("summary", "business", "industry", "financials", "valuation", "risks", "appendix")


class Orchestrator:
    """Builds prompts and validates the Orchestrator's structured JSON."""

    def plan_request(self, inputs, state: dict) -> tuple[str, str, str]:
        system = with_output_spec(load_prompt("orchestrator.md"), PLAN_SPEC)
        cfg = inputs.config
        payload = {
            "task": "orchestrator_plan",
            "project_id": inputs.project_id,
            "as_of": inputs.as_of,
            "company": {
                "name_zh": (inputs.subject or {}).get("name_zh", ""),
                "name_en": (inputs.subject or {}).get("name_en", ""),
                "ticker": (inputs.subject or {}).get("ticker", ""),
            },
            "report_languages": list(cfg.get("report_languages", [])),
            "required_sections": list((cfg.get("sections") or {}).get("required", [])),
            "removed_sections": list((cfg.get("sections") or {}).get("removed", [])),
            "round": int(state.get("round") or 1),
            "target_price_figure": "FIG-TARGET-PRICE",
            "rating_allowed": False,
            "instructions": [
                "chapter_focus must contain every required section with a short focus; never include catalysts.",
                "evidence_questions: 4-8 checkable questions grounded only in frozen public sources available by as_of.",
                "model_scope: illustrative DCF-led scenarios bear/base/bull, explicit target_price_figure_id=FIG-TARGET-PRICE, rating_allowed=false.",
                "Do not write report prose or invent numbers here; output one JSON object only.",
            ],
        }
        return system, json_user(payload), "orchestrator_plan"

    def validate_plan(self, obj, inputs, state: dict) -> dict:
        if not isinstance(obj, dict):
            raise AgentOutputError("plan must be a JSON object")
        if obj.get("kind") not in (None, "plan"):
            raise AgentOutputError("plan.kind must be 'plan'")
        required = list((inputs.config.get("sections") or {}).get("required") or REPLACEMENT_REQUIRED)
        focus = obj.get("chapter_focus")
        if not isinstance(focus, dict):
            raise AgentOutputError("chapter_focus must be an object")
        forbidden = set((inputs.config.get("sections") or {}).get("removed") or []) | {"catalysts"}
        if any(str(k).lower() in forbidden for k in focus):
            raise AgentOutputError("chapter_focus must not include removed sections (catalysts)")
        normalized_focus = {}
        for sec in required:
            val = focus.get(sec)
            if not isinstance(val, str) or not val.strip():
                raise AgentOutputError(f"chapter_focus.{sec} must be a non-empty string")
            normalized_focus[sec] = val.strip()
        extra = [k for k in focus if k not in normalized_focus]
        if extra:
            raise AgentOutputError(f"chapter_focus contains unknown sections: {', '.join(map(str, extra))}")
        questions = obj.get("evidence_questions")
        if not isinstance(questions, list) or not (4 <= len(questions) <= 8) or any(not isinstance(q, str) or not q.strip() for q in questions):
            raise AgentOutputError("evidence_questions must contain 4-8 non-empty strings")
        ms = obj.get("model_scope")
        if not isinstance(ms, dict):
            raise AgentOutputError("model_scope must be an object")
        if not isinstance(ms.get("method"), str) or not ms["method"].strip():
            raise AgentOutputError("model_scope.method must be a non-empty string")
        scenarios = ms.get("scenarios")
        if not isinstance(scenarios, list):
            raise AgentOutputError("model_scope.scenarios must be a list")
        low = [str(x).lower() for x in scenarios]
        for needed in ("bear", "base", "bull"):
            if needed not in low:
                raise AgentOutputError(f"model_scope.scenarios must include {needed}")
        if ms.get("target_price_figure_id") != "FIG-TARGET-PRICE":
            raise AgentOutputError("model_scope.target_price_figure_id must be FIG-TARGET-PRICE")
        if ms.get("rating_allowed") is not False:
            raise AgentOutputError("model_scope.rating_allowed must be false")
        drivers = ms.get("sensitivity_drivers")
        if not isinstance(drivers, list) or not drivers:
            raise AgentOutputError("model_scope.sensitivity_drivers must be a non-empty list")
        notes = obj.get("notes") if isinstance(obj.get("notes"), list) else []
        return {
            "kind": "plan",
            "round": int(state.get("round") or 1),
            "as_of": inputs.as_of,
            "chapter_focus": normalized_focus,
            "evidence_questions": [q.strip() for q in questions],
            "model_scope": {
                "method": ms["method"].strip(),
                "scenarios": [str(s).lower() for s in scenarios],
                "sensitivity_drivers": [str(d) for d in drivers],
                "target_price_figure_id": "FIG-TARGET-PRICE",
                "rating_allowed": False,
            },
            "notes": [str(n) for n in notes],
        }

    def repair_request(self, inputs, state: dict, findings: list[dict]) -> tuple[str, str, str]:
        system = with_output_spec(load_prompt("orchestrator.md"), REPAIR_SPEC)
        slim = []
        for f in (findings or [])[:20]:
            if not isinstance(f, dict):
                continue
            slim.append(
                {
                    "finding_id": f.get("finding_id"),
                    "severity": f.get("severity"),
                    "category": f.get("category"),
                    "gate": f.get("gate"),
                    "source": f.get("source"),
                    "language": f.get("language"),
                    "observation": str(f.get("observation", ""))[:400],
                    "required_fix": str(f.get("required_fix", ""))[:300],
                    "acceptance_check": str(f.get("acceptance_check", ""))[:240],
                }
            )
        payload = {
            "task": "orchestrator_repair",
            "as_of": inputs.as_of,
            "round": int(state.get("round") or 2),
            "findings": slim,
            "instructions": [
                "Map every open finding to a minimal repair item with target_substep in evidence|model|draft|all, language, instruction and acceptance_check.",
                "Never weaken policy, checks, budgets, source whitelist or acceptance thresholds; never add catalysts or ratings.",
                "Output one JSON object only.",
            ],
        }
        return system, json_user(payload), "orchestrator_repair"

    def validate_repair(self, obj, inputs, state: dict) -> dict:
        if not isinstance(obj, dict) or obj.get("kind") != "repair":
            raise AgentOutputError("repair.kind must be 'repair'")
        items = obj.get("repair_items")
        if not isinstance(items, list) or not items:
            raise AgentOutputError("repair_items must be a non-empty list")
        clean = []
        seen_ids: set[str] = set()
        for i, it in enumerate(items[:20]):
            if not isinstance(it, dict):
                raise AgentOutputError(f"repair_items[{i}] must be an object")
            fids = it.get("finding_ids")
            if not isinstance(fids, list) or not fids or any(not isinstance(x, str) or not x.strip() for x in fids):
                raise AgentOutputError(f"repair_items[{i}].finding_ids must be a non-empty list of strings")
            target = str(it.get("target_substep", "")).lower()
            if target not in {"evidence", "model", "draft", "all"}:
                raise AgentOutputError(f"repair_items[{i}].target_substep must be evidence|model|draft|all")
            instr = it.get("instruction")
            acc = it.get("acceptance_check")
            if not isinstance(instr, str) or not instr.strip():
                raise AgentOutputError(f"repair_items[{i}].instruction must be non-empty")
            if not isinstance(acc, str) or not acc.strip():
                raise AgentOutputError(f"repair_items[{i}].acceptance_check must be non-empty")
            lang = str(it.get("language") or "n/a").lower()
            if lang not in {"zh", "en", "both", "n/a"}:
                lang = "n/a"
            seen_ids.update(fids)
            clean.append(
                {
                    "finding_ids": [x.strip() for x in fids],
                    "target_substep": target,
                    "language": lang,
                    "instruction": instr.strip(),
                    "acceptance_check": acc.strip(),
                }
            )
        return {
            "kind": "repair",
            "round": int(state.get("round") or 0),
            "repair_items": clean,
            "do_not_change": [str(x) for x in (obj.get("do_not_change") or []) if isinstance(x, str)][:10],
            "notes": str(obj.get("notes") or "")[:500],
        }
