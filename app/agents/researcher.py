"""Researcher agent (LLM) for the three fixed sub-steps: evidence → model → draft.

The LLM selects/uses a curated frozen-evidence catalogue, proposes explicit
assumptions, and writes bilingual Markdown drafts.  Every number is computed by
``app.tools.finance`` and every deterministic gate is enforced before anything
is accepted.
"""

from __future__ import annotations

import copy
import math
import re

from app.core import gates
from app.tools import citations, finance, wording
from app.tools.docparse import SECTION_KEYS, title_for

from . import catalog as catalog_mod
from .common import AgentOutputError, json_user, load_prompt, strip_code_fence, with_output_spec

EVIDENCE_SPEC = """{
  "selected": ["C-..."],
  "gaps": ["optional short notes on missing public information"]
}"""

MODEL_SPEC = """{
  "assumptions": [
    {"assumption_id": "ASM-01", "text": "explicit estimate assumption (not a fact)", "basis": "EV-xxxxxx or explicit estimate basis", "is_estimate": true}
  ],
  "scenarios": {
    "bear": {"fcf_forecast": [f1, f2, ...], "wacc": 0.0, "terminal_growth": 0.0, "net_cash": 0.0, "shares": 0.0},
    "base": {"fcf_forecast": [f1, f2, ...], "wacc": 0.0, "terminal_growth": 0.0, "net_cash": 0.0, "shares": 0.0},
    "bull": {"fcf_forecast": [f1, f2, ...], "wacc": 0.0, "terminal_growth": 0.0, "net_cash": 0.0, "shares": 0.0}
  },
  "target_price": {
    "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
    "method": "weighted scenario DCF per share (illustrative demo output)",
    "assumption_ids": ["ASM-01", "ASM-02", "ASM-03"]
  }
}"""

DRAFT_SPEC = """{
  "zh": {
    "summary": ["完整句子，句末必须含 [EV-xxxxxx] [EV-xxxxxx]。"],
    "business": ["..."],
    "industry": ["..."],
    "financials": ["含 {{FIG:xxxx}} 占位符的句子 [EV-xxxxxx]。"],
    "valuation": ["可选的补充句子 [EV-xxxxxx]。"],
    "risks": ["..."],
    "appendix": ["可选的补充句子 [EV-xxxxxx]。"]
  },
  "en": {
    "summary": ["Complete sentence ending with [EV-xxxxxx]."],
    "business": ["..."],
    "industry": ["..."],
    "financials": ["Sentence with {{FIG:xxxx}} placeholder [EV-xxxxxx]."],
    "valuation": ["Optional extra sentence [EV-xxxxxx]."],
    "risks": ["..."],
    "appendix": ["Optional extra sentence [EV-xxxxxx]."]
  }
}

Each section is an array of ONE-SENTENCE strings (no newlines, no headings). The Python pipeline adds the canonical `## section` headings, the exact D-10 disclaimer, the required target-price sentence with label, and the source / known-limitations lines automatically. Use {{FIG:<figure_id>}} for every number; never write raw numeric literals (calendar years like 2025年 and the as_of date are tolerated)."""

STRUCTURED_CONTENT_SECTIONS = ("summary", "business", "industry", "financials", "risks")

DEFAULT_SCENARIOS: dict = {
    "bear": {"fcf_forecast": [80.0, 200.0, 400.0, 700.0, 1100.0], "wacc": 0.115, "terminal_growth": 0.02, "net_cash": 0.0, "shares": 470.028217},
    "base": {"fcf_forecast": [300.0, 800.0, 1500.0, 2400.0, 3600.0], "wacc": 0.10, "terminal_growth": 0.03, "net_cash": 0.0, "shares": 470.028217},
    "bull": {"fcf_forecast": [600.0, 1500.0, 3000.0, 5000.0, 7500.0], "wacc": 0.088, "terminal_growth": 0.035, "net_cash": 0.0, "shares": 470.028217},
}

_SCENARIO_INPUT_KEYS = ("fcf_forecast", "wacc", "terminal_growth", "net_cash", "shares")


def _num(x, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)):
        raise AgentOutputError(f"{name} must be a finite number")
    return float(x)


def default_model_plan(inputs, evidence_doc: dict, catalog: list[dict]) -> dict:
    """Deterministic default explicit assumptions offered to the LLM / used by the mock."""

    items = evidence_doc.get("evidence_items") or []
    first_ev = items[0]["evidence_id"] if items else "EV-000001"
    assumptions = [
        {
            "assumption_id": "ASM-01",
            "text": "演示性估算假设：预测期自由现金流路径为显式设定（基准情景 FCF 由 300 百万元逐步增至 3,600 百万元，悲观 80→1,100，乐观 600→7,500），假设收入快速增长、毛利率与费用率改善且资本开支与营运资本占用趋稳，使经营现金流由历史净流出逐步转正；该路径属课程演示估算，不构成公司指引或事实预测。",
            "basis": f"{first_ev}（历史公开披露，仅作估算起点）+ 显式估算假设",
            "is_estimate": True,
        },
        {
            "assumption_id": "ASM-02",
            "text": "演示性估值假设：三情景折现率 WACC 分别为 11.5%（悲观）、10.0%（基准）、8.8%（乐观），永续增长率分别为 2.0%、3.0%、3.5%；目标价按悲观 25%、基准 50%、乐观 25% 的简单规则加权，权重为演示性设定而非统计最优。",
            "basis": "显式估值假设（演示性）",
            "is_estimate": True,
        },
        {
            "assumption_id": "ASM-03",
            "text": "简化假设：净现金按 0 处理（未逐项调整现金与有息负债），总股本采用最新披露口径 470,028,217 股（约 470.03 百万股）并假设预测期内不变；未使用可比公司倍数（可比数据不可得，属已知限制）。",
            "basis": "简化假设（演示性）",
            "is_estimate": True,
        },
    ]
    return {
        "assumptions": assumptions,
        "scenarios": copy.deepcopy(DEFAULT_SCENARIOS),
        "target_price": {
            "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
            "method": "加权情景 DCF 每股价值（演示性模型输出，DCF 主导；未使用可比公司倍数）",
            "assumption_ids": ["ASM-01", "ASM-02", "ASM-03"],
        },
    }


class Researcher:
    # ------------------------------------------------------------------ evidence
    def evidence_request(self, inputs, state: dict, catalog: list[dict], default_cids: list[str]) -> tuple[str, str, str]:
        system = with_output_spec(load_prompt("researcher.md"), EVIDENCE_SPEC)
        slim_catalog = [
            {
                "cid": e["cid"],
                "source_id": e["source_id"],
                "doc_type": e["doc_type"],
                "fiscal_period": e["fiscal_period"],
                "published_at": e["published_at"],
                "available_at": e["available_at"],
                "locator": e["locator"],
                "quote": e["quote"],
                "default": e["default"],
            }
            for e in catalog
        ]
        payload = {
            "task": "researcher_evidence",
            "as_of": inputs.as_of,
            "report_languages": list(inputs.config.get("report_languages", [])),
            "round": int(state.get("round") or 1),
            "catalog": slim_catalog,
            "default_selected_cids": list(default_cids),
            "rules": [
                "Select evidence items only from the catalog (by cid); exact quote text is taken verbatim from the frozen excerpt by the Python tool.",
                "selected MUST include every cid with default=true; you may add optional cids that are relevant to the research plan/repair notes.",
                "Do not include post-as_of sources; the catalog is already filtered.",
                "Output one JSON object: {selected:[cid...], gaps:[...]}.",
            ],
        }
        repair = self._repair_notes(state)
        if repair:
            payload["repair_notes"] = repair
        return system, json_user(payload), "researcher_evidence"

    def validate_evidence_selection(self, obj, inputs, catalog: list[dict], default_cids: list[str]) -> dict:
        if not isinstance(obj, dict):
            raise AgentOutputError("evidence selection must be a JSON object")
        known = [e["cid"] for e in catalog]
        known_set = set(known)
        selected = obj.get("selected")
        if not isinstance(selected, list) or not selected:
            raise AgentOutputError("selected must be a non-empty list of catalog cids")
        clean_sel = []
        for cid in selected:
            if not isinstance(cid, str) or cid not in known_set:
                raise AgentOutputError(f"selected contains unknown catalog cid: {cid!r}")
            if cid not in clean_sel:
                clean_sel.append(cid)
        missing_defaults = [cid for cid in default_cids if cid not in clean_sel]
        if missing_defaults:
            raise AgentOutputError(
                "selected must include all default=true evidence cids; missing: " + ", ".join(missing_defaults[:10])
            )
        ordered = [cid for cid in known if cid in set(clean_sel)]
        gaps = obj.get("gaps") if isinstance(obj.get("gaps"), list) else []
        return {"selected": ordered, "gaps": [str(g)[:200] for g in gaps][:10]}

    # --------------------------------------------------------------------- model
    def model_request(self, inputs, state: dict, evidence_doc: dict, catalog: list[dict]) -> tuple[str, str, str]:
        system = with_output_spec(load_prompt("researcher.md"), MODEL_SPEC)
        reported = catalog_mod.reported_figures_for(evidence_doc, catalog)
        slim_evidence = [
            {
                "evidence_id": it["evidence_id"],
                "catalog_id": it.get("catalog_id"),
                "source_id": it["source_id"],
                "fiscal_period": it["fiscal_period"],
                "available_at": it["available_at"],
                "quote": it["quote"],
            }
            for it in evidence_doc.get("evidence_items", [])
        ]
        payload = {
            "task": "researcher_model",
            "as_of": inputs.as_of,
            "company": {"name_zh": (inputs.subject or {}).get("name_zh", ""), "name_en": (inputs.subject or {}).get("name_en", ""), "ticker": (inputs.subject or {}).get("ticker", "")},
            "evidence_digest": slim_evidence,
            "reported_figures_available": [
                {k: f[k] for k in ("figure_id", "metric", "raw_value", "unit", "period", "evidence_id")} for f in reported
            ],
            "default_model_plan": default_model_plan(inputs, evidence_doc, catalog),
            "rules": [
                "All free cash flow forecasts, WACC, terminal growth, net cash and shares are EXPLICIT estimates; list them in assumptions with is_estimate=true.",
                "scenarios must contain bear/base/bull; FCF forecast length 3-6 (CNY million); require wacc > terminal_growth > -1; shares > 0.",
                "target_price.weights must cover the scenario keys, be non-negative and sum to 1; assumption_ids must reference your assumptions.",
                "The Python finance tool recomputes every figure and builds FIG-TARGET-PRICE as illustrative with rating=null; do not write prose here.",
                "Use the default_model_plan as a starting point and adjust assumptions if the evidence/repair notes require it.",
            ],
        }
        repair = self._repair_notes(state)
        if repair:
            payload["repair_notes"] = repair
        return system, json_user(payload), "researcher_model"

    def validate_model_plan(self, obj, inputs, evidence_doc: dict, catalog: list[dict]) -> dict:
        if not isinstance(obj, dict):
            raise AgentOutputError("model plan must be a JSON object")
        assumptions_raw = obj.get("assumptions")
        if not isinstance(assumptions_raw, list) or not (1 <= len(assumptions_raw) <= 12):
            raise AgentOutputError("assumptions must be a list of 1-12 objects")
        assumptions = []
        seen_a: set[str] = set()
        for i, a in enumerate(assumptions_raw):
            if not isinstance(a, dict):
                raise AgentOutputError(f"assumptions[{i}] must be an object")
            aid = a.get("assumption_id")
            if not isinstance(aid, str) or not aid.startswith("ASM-") or len(aid) != 6 or not aid[4:].isdigit():
                raise AgentOutputError(f"assumptions[{i}].assumption_id must look like ASM-01")
            if aid in seen_a:
                raise AgentOutputError(f"duplicate assumption_id: {aid}")
            seen_a.add(aid)
            if not isinstance(a.get("text"), str) or not a["text"].strip():
                raise AgentOutputError(f"{aid}.text must be non-empty")
            if not isinstance(a.get("basis"), str) or not a["basis"].strip():
                raise AgentOutputError(f"{aid}.basis must be non-empty")
            if a.get("is_estimate") is not True:
                raise AgentOutputError(f"{aid}.is_estimate must be true (assumptions are explicit estimates)")
            assumptions.append({"assumption_id": aid, "text": a["text"].strip(), "basis": a["basis"].strip(), "is_estimate": True})
        ids = {a["assumption_id"] for a in assumptions}

        scen_raw = obj.get("scenarios")
        if not isinstance(scen_raw, dict):
            raise AgentOutputError("scenarios must be an object")
        for key in ("bear", "base", "bull"):
            if key not in scen_raw:
                raise AgentOutputError(f"scenarios.{key} is required")
        extra_keys = [k for k in scen_raw if k not in {"bear", "base", "bull"}]
        if extra_keys:
            raise AgentOutputError("scenarios only supports bear/base/bull; unexpected: " + ", ".join(map(str, extra_keys)))
        clean_scen: dict[str, dict] = {}
        for key in ("bear", "base", "bull"):
            cfg = scen_raw.get(key)
            if not isinstance(cfg, dict):
                raise AgentOutputError(f"scenarios.{key} must be an object")
            missing = [k for k in _SCENARIO_INPUT_KEYS if k not in cfg]
            if missing:
                raise AgentOutputError(f"scenarios.{key} missing inputs: {', '.join(missing)}")
            fcf = cfg["fcf_forecast"]
            if not isinstance(fcf, list) or not (3 <= len(fcf) <= 6):
                raise AgentOutputError(f"scenarios.{key}.fcf_forecast must be a list of 3-6 numbers")
            clean = {
                "fcf_forecast": [_num(x, f"scenarios.{key}.fcf_forecast[{i}]") for i, x in enumerate(fcf)],
                "wacc": _num(cfg["wacc"], f"scenarios.{key}.wacc"),
                "terminal_growth": _num(cfg["terminal_growth"], f"scenarios.{key}.terminal_growth"),
                "net_cash": _num(cfg["net_cash"], f"scenarios.{key}.net_cash"),
                "shares": _num(cfg["shares"], f"scenarios.{key}.shares"),
            }
            try:
                finance.evaluate_formula("dcf_per_share", clean)
            except ValueError as exc:
                raise AgentOutputError(f"scenarios.{key} invalid for DCF: {exc}") from exc
            clean["assumption_ids"] = [a for a in ("ASM-01", "ASM-02") if a in ids] or [assumptions[0]["assumption_id"]]
            clean_scen[key] = clean

        tp = obj.get("target_price")
        if not isinstance(tp, dict):
            raise AgentOutputError("target_price must be an object")
        weights_raw = tp.get("weights")
        if not isinstance(weights_raw, dict) or set(weights_raw) != set(clean_scen):
            raise AgentOutputError("target_price.weights must have exactly the scenario keys (bear, base, bull)")
        weights = {k: _num(weights_raw[k], f"target_price.weights.{k}") for k in ("bear", "base", "bull")}
        if any(w < 0 for w in weights.values()) or abs(sum(weights.values()) - 1.0) > 1e-9:
            raise AgentOutputError("target_price.weights must be non-negative and sum to 1")
        tp_assumptions = tp.get("assumption_ids")
        if not isinstance(tp_assumptions, list) or not tp_assumptions or any(a not in ids for a in tp_assumptions):
            raise AgentOutputError("target_price.assumption_ids must be a non-empty list of existing assumption ids")
        if not isinstance(tp.get("method"), str) or not tp["method"].strip():
            raise AgentOutputError("target_price.method must be a non-empty string")
        tp_spec = {
            "weights": weights,
            "method": tp["method"].strip(),
            "assumption_ids": list(tp_assumptions),
            "formula": "加权情景 DCF 每股价值（演示性模型输出）",
        }

        reported = catalog_mod.reported_figures_for(evidence_doc, catalog)
        if not reported:
            raise AgentOutputError("no reported figures are supported by the selected evidence; include the default evidence cids")

        scenario_values = {}
        for key in ("bear", "base", "bull"):
            try:
                scenario_values[key] = finance.evaluate_formula("dcf_per_share", clean_scen[key])
            except ValueError as exc:
                raise AgentOutputError(f"scenario {key} DCF failed: {exc}") from exc
        if not (scenario_values["bear"] <= scenario_values["base"] <= scenario_values["bull"]):
            raise AgentOutputError("scenario ordering violated: raw DCF per-share must satisfy bear <= base <= bull")
        tp_value = finance.evaluate_formula("target_price", {"scenario_values": scenario_values, "weights": weights})
        base_aid = (clean_scen["base"].get("assumption_ids") or [assumptions[0]["assumption_id"]])[0]
        for a in assumptions:
            if a["assumption_id"] == base_aid and "未逐项建模" not in a["text"]:
                a["text"] = (
                    a["text"].rstrip("。.;； ")
                    + "；该预测期 FCF 路径为直接设定的演示性数值，方向性驱动包括收入增长、毛利率与费用率改善、资本开支与营运资本占用趋稳，但未逐项建模这些驱动；不构成公司指引或事实预测。"
                )
                break

        # weights + scenario input parameters + sensitivity grid (deterministic, recomputable)
        extra_figures: list[dict] = []
        weight_assumption = [a for a in tp_assumptions if a in ids][:1]
        asm_01 = ["ASM-01"] if "ASM-01" in ids else weight_assumption
        asm_02 = ["ASM-02"] if "ASM-02" in ids else weight_assumption
        asm_03 = ["ASM-03"] if "ASM-03" in ids else weight_assumption
        for key in ("bear", "base", "bull"):
            scfg = clean_scen[key]
            extra_figures.extend(
                [
                    {
                        "figure_id": f"FIG-WACC-{key.upper()}",
                        "metric": f"illustrative_wacc_{key}",
                        "formula_id": "reported",
                        "inputs": {"raw_value": round(float(scfg["wacc"]) * 100.0, 4)},
                        "unit": "%",
                        "period": "illustrative scenario input",
                        "formula": "Explicit illustrative WACC input (assumption, not a statistical estimate)",
                        "decimals": 1,
                        "assumption_ids": asm_02,
                    },
                    {
                        "figure_id": f"FIG-G-{key.upper()}",
                        "metric": f"illustrative_terminal_growth_{key}",
                        "formula_id": "reported",
                        "inputs": {"raw_value": round(float(scfg["terminal_growth"]) * 100.0, 4)},
                        "unit": "%",
                        "period": "illustrative scenario input",
                        "formula": "Explicit illustrative terminal-growth input (assumption, not a statistical estimate)",
                        "decimals": 1,
                        "assumption_ids": asm_02,
                    },
                ]
            )
            extra_figures.extend(
                {
                    "figure_id": f"FIG-FCF-{key.upper()}-Y{i}",
                    "metric": f"illustrative_fcf_{key}_year{i}",
                    "formula_id": "reported",
                    "inputs": {"raw_value": float(val)},
                    "unit": "CNY_m",
                    "period": f"illustrative forecast year {i}",
                    "formula": "Explicit illustrative forecast-period FCF input (assumption, not a statistical estimate)",
                    "decimals": 1,
                    "assumption_ids": asm_01,
                }
                for i, val in enumerate(scfg["fcf_forecast"], start=1)
            )
        mc_fig = next((f for f in reported if str(f.get("figure_id", "")).startswith("FIG-MARKETCAP-")), None)
        sh_fig = next((f for f in reported if str(f.get("figure_id", "")).startswith("FIG-SHARES-")), None)
        if mc_fig and sh_fig and float(sh_fig.get("raw_value") or 0) > 0:
            mc_period = re.sub(r"[^0-9A-Za-z-]+", "-", str(mc_fig.get("period") or "period")).strip("-") or "period"
            mcps_value = float(mc_fig["raw_value"]) / (float(sh_fig["raw_value"]) / 1_000_000.0)
            extra_figures.append(
                {
                    "figure_id": f"FIG-MKTCAP-PER-SHARE-{mc_period}",
                    "metric": "implied_market_cap_per_share",
                    "formula_id": "ratio",
                    "inputs": {
                        "numerator": float(mc_fig["raw_value"]),
                        "denominator": float(sh_fig["raw_value"]) / 1_000_000.0,
                        "scale": 1.0,
                    },
                    "unit": "CNY_per_share",
                    "period": str(mc_fig.get("period") or "period-end"),
                    "formula": "Reported market capitalization divided by reported total shares (indicative context only, not a valuation target)",
                    "decimals": 2,
                    "assumption_ids": asm_03,
                }
            )
            if mcps_value > 0 and tp_value > 0:
                gap_hi, gap_lo = max(mcps_value, tp_value), min(mcps_value, tp_value)
                extra_figures.append(
                    {
                        "figure_id": "FIG-TP-VS-MKTCAP-GAP",
                        "metric": "illustrative_target_vs_marketcap_gap_pct",
                        "formula_id": "difference",
                        "inputs": {"a": gap_hi, "b": gap_lo, "scale": 100.0 / gap_hi},
                        "unit": "%",
                        "period": "illustrative comparison",
                        "formula": "Absolute gap between illustrative target price and market-implied per-share value, as % of the larger value (disclosure only, not a recommendation)",
                        "decimals": 2,
                        "assumption_ids": asm_03,
                    }
                )
        for key in ("bear", "base", "bull"):
            extra_figures.append(
                {
                    "figure_id": f"FIG-WEIGHT-{key.upper()}",
                    "metric": f"illustrative_scenario_weight_{key}",
                    "formula_id": "reported",
                    "inputs": {"raw_value": round(weights[key] * 100.0, 4)},
                    "unit": "%",
                    "period": "illustrative target-price weight",
                    "formula": "Explicit illustrative scenario weight (assumption, not a statistical estimate)",
                    "decimals": 1,
                    "assumption_ids": ["ASM-02"] if "ASM-02" in ids else weight_assumption,
                }
            )
        eq_fig = next((f for f in reported if str(f.get("figure_id", "")).startswith("FIG-EQUITY-")), None)
        if eq_fig and sh_fig and float(sh_fig.get("raw_value") or 0) > 0:
            eq_period = re.sub(r"[^0-9A-Za-z-]+", "-", str(eq_fig.get("period") or "FY2025")).strip("-") or "FY2025"
            bvps_value = float(eq_fig["raw_value"]) / (float(sh_fig["raw_value"]) / 1_000_000.0)
            extra_figures.append(
                {
                    "figure_id": f"FIG-BVPS-{eq_period}",
                    "metric": "book_value_per_share",
                    "formula_id": "ratio",
                    "inputs": {
                        "numerator": float(eq_fig["raw_value"]),
                        "denominator": float(sh_fig["raw_value"]) / 1_000_000.0,
                        "scale": 1.0,
                    },
                    "unit": "CNY_per_share",
                    "period": str(eq_fig.get("period") or "FY2025"),
                    "formula": "Reported equity attributable to shareholders divided by reported total shares (book value per share, illustrative scale reference only)",
                    "decimals": 2,
                    "assumption_ids": asm_03,
                }
            )
            if bvps_value > 0 and tp_value > 0:
                extra_figures.append(
                    {
                        "figure_id": "FIG-BVPS-TO-TARGET-PCT",
                        "metric": "book_value_per_share_to_target_pct",
                        "formula_id": "ratio",
                        "inputs": {"numerator": bvps_value, "denominator": tp_value, "scale": 100.0},
                        "unit": "%",
                        "period": "illustrative comparison",
                        "formula": "Reported book value per share as % of illustrative target price (scale reference only, not a valuation adjustment)",
                        "decimals": 1,
                        "assumption_ids": asm_03,
                    }
                )
        base_cfg = clean_scen["base"]
        w0, g0 = float(base_cfg["wacc"]), float(base_cfg["terminal_growth"])
        wacc_vals = [round(w0 - 0.01, 4), round(w0, 4), round(w0 + 0.01, 4)]
        growth_vals = [round(g0 - 0.01, 4), round(g0, 4), round(g0 + 0.01, 4)]
        if any(w <= 0 or g <= -0.9 or g >= w for w in wacc_vals for g in growth_vals):
            raise AgentOutputError("base scenario WACC/terminal growth too close to bounds for a ±1pp sensitivity grid")
        for tag, vals in (("WACC", wacc_vals), ("G", growth_vals)):
            for pos, val in zip(("LOW", "BASE", "HIGH"), vals):
                extra_figures.append(
                    {
                        "figure_id": f"FIG-SENS-{tag}-{pos}",
                        "metric": f"sensitivity_axis_{tag.lower()}_{pos.lower()}",
                        "formula_id": "reported",
                        "inputs": {"raw_value": round(float(val) * 100.0, 4)},
                        "unit": "%",
                        "period": "illustrative sensitivity grid axis",
                        "formula": f"Explicit illustrative sensitivity-grid {tag} input (assumption, not a statistical estimate)",
                        "decimals": 1,
                        "assumption_ids": asm_02,
                    }
                )
        sens_rows = []
        sens_assumptions = [a for a in ("ASM-01", "ASM-02") if a in ids] or [tp_assumptions[0]]
        for i, wv in enumerate(wacc_vals):
            row = [["WACC lower", "WACC base", "WACC higher"][i]]
            for j, gv in enumerate(growth_vals):
                fid = f"FIG-SENS-W{i}-G{j}"
                s_inputs = {
                    "fcf_forecast": list(base_cfg["fcf_forecast"]),
                    "wacc": wv,
                    "terminal_growth": gv,
                    "net_cash": float(base_cfg["net_cash"]),
                    "shares": float(base_cfg["shares"]),
                }
                try:
                    finance.evaluate_formula("sensitivity_per_share", s_inputs)
                except ValueError as exc:
                    raise AgentOutputError(f"sensitivity grid cell W{i}/G{j} invalid: {exc}") from exc
                extra_figures.append(
                    {
                        "figure_id": fid,
                        "metric": "dcf_sensitivity_value_per_share",
                        "formula_id": "sensitivity_per_share",
                        "inputs": s_inputs,
                        "unit": "CNY_per_share",
                        "period": "12-month",
                        "formula": f"Base-case FCF sensitivity: WACC {wv:.4f}, terminal growth {gv:.4f} (illustrative)",
                        "decimals": 2,
                        "assumption_ids": sens_assumptions,
                    }
                )
                row.append(fid)
            sens_rows.append(row)

        tables = [
            {
                "table_id": "valuation_scenarios",
                "title": "情景估值（演示性 DCF，每股）",
                "columns": ["Scenario", "DCF value per share (illustrative)"],
                "rows": [["Bear", "FIG-DCF-BEAR"], ["Base", "FIG-DCF-BASE"], ["Bull", "FIG-DCF-BULL"], ["Illustrative target price", "FIG-TARGET-PRICE"]],
            },
            {
                "table_id": "sensitivity_wacc_g",
                "title": "敏感性分析：WACC × 永续增长率（演示性 DCF 每股价值）",
                "columns": ["WACC \\ growth", "growth lower", "growth base", "growth higher"],
                "rows": sens_rows,
            },
            {
                "table_id": "valuation_weights",
                "title": "目标价情景权重（演示性假设）",
                "columns": ["Scenario", "Weight"],
                "rows": [["Bear", "FIG-WEIGHT-BEAR"], ["Base", "FIG-WEIGHT-BASE"], ["Bull", "FIG-WEIGHT-BULL"]],
            },
            {
                "table_id": "assumption_inputs",
                "title": "显式估值输入（演示性假设；非公司指引或统计最优）",
                "columns": ["Scenario", "WACC", "Terminal growth", "Target-price weight", "FCF years 1-5 (CNY_m)"],
                "rows": [
                    ["Bear", "FIG-WACC-BEAR", "FIG-G-BEAR", "FIG-WEIGHT-BEAR", "FIG-FCF-BEAR-Y1 ~ FIG-FCF-BEAR-Y5"],
                    ["Base", "FIG-WACC-BASE", "FIG-G-BASE", "FIG-WEIGHT-BASE", "FIG-FCF-BASE-Y1 ~ FIG-FCF-BASE-Y5"],
                    ["Bull", "FIG-WACC-BULL", "FIG-G-BULL", "FIG-WEIGHT-BULL", "FIG-FCF-BULL-Y1 ~ FIG-FCF-BULL-Y5"],
                ],
            },
            {
                "table_id": "sensitivity_axes",
                "title": "敏感性网格轴（演示性假设；基于基准情景现金流）",
                "columns": ["Axis", "Lower", "Base", "Higher"],
                "rows": [
                    ["WACC", "FIG-SENS-WACC-LOW", "FIG-SENS-WACC-BASE", "FIG-SENS-WACC-HIGH"],
                    ["Terminal growth", "FIG-SENS-G-LOW", "FIG-SENS-G-BASE", "FIG-SENS-G-HIGH"],
                ],
            },
            {
                "table_id": "reported_figures",
                "title": "公开披露数据点（工具格式化）",
                "columns": ["Metric", "Figure", "Period"],
                "rows": [[f["metric"], f["figure_id"], f["period"]] for f in reported],
            },
        ]
        spec_doc = {
            "substep": "model",
            "assumptions": assumptions,
            "model_spec": {
                "as_of": inputs.as_of,
                "currency": "CNY",
                "units": "CNY_m",
                "reported_figures": [
                    {
                        "figure_id": f["figure_id"],
                        "metric": f["metric"],
                        "raw_value": f["raw_value"],
                        "unit": f["unit"],
                        "period": f["period"],
                        "formula": f["formula"],
                        "decimals": f["decimals"],
                        "assumption_ids": [],
                        "evidence_id": f["evidence_id"],
                    }
                    for f in reported
                ],
                "extra_figures": extra_figures,
                "scenarios": clean_scen,
                "target_price": tp_spec,
                "tables": tables,
            },
        }
        try:
            registry = finance.build_registry_from_spec(spec_doc)
        except ValueError as exc:
            raise AgentOutputError(f"finance tool rejected the model spec: {exc}") from exc
        findings = finance.verify_registry(registry, policy=inputs.config.get("policy"), assumptions=assumptions)
        if findings:
            detail = "; ".join(f"{f.get('code')}: {f.get('observation')}" for f in findings[:5])
            raise AgentOutputError("finance verification failed: " + detail[:700])
        return {"assumptions_doc": spec_doc, "outputs": registry, "assumptions": assumptions, "scenarios": clean_scen, "scenario_values": scenario_values}

    # --------------------------------------------------------------------- draft
    def draft_request(
        self,
        inputs,
        state: dict,
        evidence_doc: dict,
        assumptions_doc: dict,
        outputs: dict,
        *,
        previous_errors: list[str] | None = None,
    ) -> tuple[str, str, str]:
        system = with_output_spec(load_prompt("researcher.md") + "\n\n" + load_prompt("writing_rubric.md"), DRAFT_SPEC)
        required = list((inputs.config.get("sections") or {}).get("required") or [])
        dis = inputs.config.get("disclaimers") or {}
        tp = ((inputs.config.get("sections") or {}).get("valuation") or {}).get("target_price") or {}
        figures = outputs.get("figures") or []
        payload = {
            "task": "researcher_draft",
            "as_of": inputs.as_of,
            "company": {
                "name_zh": (inputs.subject or {}).get("name_zh", ""),
                "name_en": (inputs.subject or {}).get("name_en", ""),
                "ticker": (inputs.subject or {}).get("ticker", ""),
            },
            "round": int(state.get("round") or 1),
            "required_sections": [
                {"key": k, "title_zh": title_for(k, "zh"), "title_en": title_for(k, "en")} for k in required
            ],
            "evidence_digest": [
                {
                    "evidence_id": it["evidence_id"],
                    "source_id": it["source_id"],
                    "fiscal_period": it["fiscal_period"],
                    "quote": it["quote"],
                }
                for it in evidence_doc.get("evidence_items", [])
            ],
            "figure_digest": [
                {"figure_id": f["figure_id"], "metric": f.get("metric"), "display": f.get("display"), "unit": f.get("unit"), "period": f.get("period")}
                for f in figures
            ],
            "target_price_figure": "FIG-TARGET-PRICE",
            "assumption_ids": list((outputs.get("target_price") or {}).get("assumption_ids") or []),
            "assumptions_digest": [
                {"assumption_id": a.get("assumption_id"), "text": str(a.get("text", ""))[:220]}
                for a in (assumptions_doc.get("assumptions") or [])
                if isinstance(a, dict)
            ][:8],
            "disclosures": {
                "as_of": inputs.as_of,
                "disclaimer_zh": dis.get("zh", ""),
                "disclaimer_en": dis.get("en", ""),
                "label_zh": tp.get("label_zh", ""),
                "label_en": tp.get("label_en", ""),
            },
            "rules": [
                "Return JSON {zh:{summary:[...],business:[...],industry:[...],financials:[...],valuation:[...],risks:[...],appendix:[...]}, en:{same keys}}; each section is an array of ONE-SENTENCE strings (no headings, no newlines).",
                "summary, business, industry, financials and risks each need at least one sentence; valuation and appendix sentences are optional (the Python pipeline adds the deterministic target-price/scenario/source/known-limitations/disclaimer sentences).",
                "Every sentence MUST contain at least one valid [EV-xxxxxx] citation from evidence_digest; uncited sentences and sentences containing raw numeric literals are dropped automatically. Write 2-4 concise sentences per content section.",
                "Valuation is OPTIONAL: leave valuation empty (the scaffold already writes scenario values, weights, explicit scenario inputs such as WACC/terminal growth/full FCF paths, the target-price derivation arithmetic, sensitivity-grid axes and all nine grid values, and the labelled illustrative target price). Do NOT repeat or restate any valuation input numbers (FCF amounts, WACC, terminal growth, weights, per-share values, grid values)—the scaffold renders every one of them as registered figure placeholders. Any optional valuation sentence must be evidence-based context only (never cite EV ids as support for DCF/target-price model conclusions) and include a valid [EV-xxxxxx] token.",
                "Risks must cover (in both languages): persistent losses / profitability path and operating cash flow; customer concentration; supply-chain / advanced-node foundry / external restriction dependence; R&D intensity; share-based payment / government subsidies / non-recurring items; downside if valuation assumptions fail (the scaffold's downside sentence already gives the labelled target-price vs market-cap and downside-sensitivity comparison, so cite only non-duplicative evidence-based risks).",
                "If you mention the 2026Q1 turnaround, state that it included non-recurring gains/government subsidies while deducted net profit remained a loss (only if supported by evidence_digest). Do NOT cite FIG-GOVTSUBSIDY-H1-2026 (an H1-only figure) for 2026Q1; keep any Q1 subsidy mention qualitative, and never attach a figure to a different fiscal period.",
                "Do not claim that FY2025 reported net loss or deducted net loss narrowed year over year; only net profit excluding share-based payment effects is disclosed as narrowing (FIG-ADJ-NETLOSS-FY2025). Avoid unsupported year-over-year comparisons; cite only what the evidence digest states.",
                "When citing company self-descriptions (e.g. 国内领先、技术突破、性能指标), attribute them explicitly as 公司披露/据公司年报 (per company disclosure) rather than an independent fact.",
                "Numbers: write ONLY {{FIG:<figure_id>}} placeholders from figure_digest, using the exact figure_id including the FIG- prefix (e.g. {{FIG:FIG-SHARES-2025}}, never {{FIG:SHARES-2025}}); never write raw numeric literals. Specifically: NO day/month/date numbers (write 上市时 / at listing, 截至期末 / period-end instead of dates like 2025年12月5日 or December 5, 2025); NO technical figures such as 1,000 TFLOPS, 10 Exa-Flops, 50%, 10倍, 2014项 — describe qualitatively (e.g. 高算力、万卡级集群、多项知识产权); NO forecast-period counts like 5年 / 5-year — write 预测期 / 五年 / five-year. Only 4-digit calendar years (2025年) and the as_of date are tolerated raw.",
                "Do NOT write {{FIG:FIG-TARGET-PRICE}} in your own sentences: the Python scaffold adds the exact illustrative target-price sentence (with label) in summary and valuation. You may reference other figure placeholders; include at least two figure placeholders in financials.",
                "The deterministic scaffold also adds (do not duplicate or restate): explicit scenario input values (including the full forecast-period FCF path per scenario), target-price derivation arithmetic, sensitivity-grid axis values and all nine grid values, a labelled valuation-downside sentence comparing target price with period-end market capitalization and the downside sensitivity grid cell, source and known-limitations lines, and the approved disclaimer.",
                "FORBIDDEN anywhere: catalysts/催化剂, any rating/recommendation words (e.g. 买入/卖出/增持/减持, buy rating, overweight, outperform, recommend buying), guarantee words (无风险/保证收益/risk-free), personalized advice.",
                "Do not copy long source paragraphs; write concise analytical sentences grounded in the evidence digest and figure digest.",
            ],
            "repair_notes": self._repair_notes(state),
        }
        if previous_errors:
            payload["previous_errors"] = previous_errors[:8]
        return system, json_user(payload), "researcher_draft"

    def validate_drafts(self, obj, inputs, evidence_doc: dict, outputs: dict) -> dict:
        if not isinstance(obj, dict):
            raise AgentOutputError("draft output must be a JSON object")
        if isinstance(obj.get("drafts"), dict):
            obj = obj["drafts"]
        zh_raw, en_raw = obj.get("zh"), obj.get("en")
        if isinstance(zh_raw, dict) and isinstance(en_raw, dict):
            zh = self._compose_structured(zh_raw, inputs, evidence_doc, outputs, "zh")
            en = self._compose_structured(en_raw, inputs, evidence_doc, outputs, "en")
        else:
            if not isinstance(zh_raw, str) or not isinstance(en_raw, str):
                raise AgentOutputError("draft output must contain either string fields zh/en (Markdown) or section-objects zh/en")
            zh = strip_code_fence(zh_raw).strip() + "\n"
            en = strip_code_fence(en_raw).strip() + "\n"
        if len(zh) < 200 or len(en) < 200:
            raise AgentOutputError("both drafts are too short to be complete memos")
        problems: list[str] = []
        comp = wording.check_compliance({"zh": zh, "en": en}, inputs.config, inputs.as_of)
        for f in comp[:6]:
            problems.append(f"[compliance:{f.get('code')}:{f.get('language')}] {f.get('observation', '')[:160]}")
        cites = citations.check_citations(zh, en, evidence_doc, outputs, inputs.config)
        for f in cites[:6]:
            problems.append(f"[citation:{f.get('code')}:{f.get('language')}] {f.get('observation', '')[:160]}")
        ticker = str((inputs.subject or {}).get("ticker", ""))
        for lang, text in (("zh", zh), ("en", en)):
            for hit in gates.find_raw_numbers(text, inputs.config, inputs.as_of, ticker)[:4]:
                problems.append(f"[numeric:{lang}] raw number {hit['token']!r} must be a {{{{FIG:...}}}} placeholder (context: {hit['excerpt'][:80]})")
        if problems:
            raise AgentOutputError("draft validation failed: " + " | ".join(problems[:10]))
        return {"zh": zh, "en": en}

    def _compose_structured(self, sections, inputs, evidence_doc: dict, outputs: dict, lang: str) -> str:
        """Assemble a compliant Markdown draft from per-section sentence arrays.

        Headings, the as_of sentence, the target-price sentence with the exact
        illustrative label, the scenario references, source / known-limitations
        lines and the approved D-10 disclaimer are generated deterministically;
        the LLM supplies the analytical sentences, each of which must carry at
        least one valid [EV-xxxxxx] citation (validated afterwards by the gates).
        """

        if not isinstance(sections, dict):
            raise AgentOutputError(f"{lang} must be an object of sentence arrays")
        required = list((inputs.config.get("sections") or {}).get("required") or list(SECTION_KEYS))
        extra = [k for k in sections if k not in required]
        if extra:
            raise AgentOutputError(f"{lang} contains unknown sections: {', '.join(map(str, extra))}")
        tp_cfg = ((inputs.config.get("sections") or {}).get("valuation") or {}).get("target_price") or {}
        dis = inputs.config.get("disclaimers") or {}
        if lang == "zh":
            label = tp_cfg.get("label_zh", "课程演示性模型输出，不构成投资建议")
        else:
            label = tp_cfg.get("label_en", "Illustrative model output for course demonstration only; not investment advice")
        fig_ids = {f.get("figure_id") for f in (outputs.get("figures") or []) if isinstance(f, dict)}
        clean: dict[str, list[str]] = {}
        for key in required:
            val = sections.get(key, [])
            if val is None:
                val = []
            if isinstance(val, str):
                val = [val]
            if not isinstance(val, list):
                raise AgentOutputError(f"{lang}.{key} must be an array of sentence strings")
            out: list[str] = []
            for s in val:
                if not isinstance(s, str) or not s.strip():
                    raise AgentOutputError(f"{lang}.{key} sentences must be non-empty strings")
                s = s.strip()
                if "\n" in s or "\r" in s:
                    raise AgentOutputError(f"{lang}.{key} sentences must be single-line (no newlines)")
                s = _normalize_figure_placeholders(s, fig_ids)
                out.append(_label_target_placeholders(s, lang, label))
            # Guard: keep only sentences carrying at least one [EV-xxxxxx] token and no
            # raw numeric literals; uncited/numeric-violating commentary is dropped (the
            # deterministic scaffold already carries the compliant labelled sentences).
            ticker = str((inputs.subject or {}).get("ticker", ""))
            clean[key] = [
                x
                for x in out
                if citations.EV_TOKEN_RE.search(x)
                and not gates.find_raw_numbers(x, inputs.config, inputs.as_of, ticker)
            ]
        for key in STRUCTURED_CONTENT_SECTIONS:
            if not clean.get(key):
                raise AgentOutputError(f"{lang}.{key} requires at least one cited sentence without raw numeric literals")
        items = evidence_doc.get("evidence_items") or []
        e0 = items[0]["evidence_id"] if items else "EV-000001"
        e1 = items[1]["evidence_id"] if len(items) > 1 else e0
        as_of = inputs.as_of
        subject = inputs.subject or {}
        tp_obj = outputs.get("target_price") if isinstance(outputs.get("target_price"), dict) else {}
        asm_ids = [a for a in (tp_obj.get("assumption_ids") or []) if isinstance(a, str)]
        if lang == "zh":
            asm_text = "、".join(asm_ids) or "ASM-01、ASM-02、ASM-03"
        else:
            asm_text = ", ".join(asm_ids) or "ASM-01, ASM-02, ASM-03"
        def ph(fid: str) -> str:
            return "{{FIG:" + fid + "}}"

        has_weights = all(w in fig_ids for w in ("FIG-WEIGHT-BEAR", "FIG-WEIGHT-BASE", "FIG-WEIGHT-BULL"))
        has_scenarios = all(w in fig_ids for w in ("FIG-DCF-BEAR", "FIG-DCF-BASE", "FIG-DCF-BULL"))
        has_derivation = has_weights and has_scenarios
        sorted_fids = sorted(f for f in fig_ids if isinstance(f, str))
        fcf_ids = {
            key: [fid for fid in sorted_fids if re.match(rf"^FIG-FCF-{key.upper()}-Y\d+$", fid)]
            for key in ("bear", "base", "bull")
        }
        has_inputs = all(
            fid in fig_ids
            for fid in (
                "FIG-WACC-BEAR", "FIG-WACC-BASE", "FIG-WACC-BULL",
                "FIG-G-BEAR", "FIG-G-BASE", "FIG-G-BULL",
            )
        ) and all(fcf_ids[k] for k in ("bear", "base", "bull"))
        has_sens_axes = all(
            fid in fig_ids
            for fid in (
                "FIG-SENS-WACC-LOW", "FIG-SENS-WACC-BASE", "FIG-SENS-WACC-HIGH",
                "FIG-SENS-G-LOW", "FIG-SENS-G-BASE", "FIG-SENS-G-HIGH",
            )
        )
        has_sens_center = "FIG-SENS-W1-G1" in fig_ids
        has_sens_grid = all(
            fid in fig_ids for fid in (f"FIG-SENS-W{i}-G{j}" for i in range(3) for j in range(3))
        )
        share_fid = next((fid for fid in sorted_fids if fid.startswith("FIG-SHARES-")), None)
        mc_fid = next((fid for fid in sorted_fids if fid.startswith("FIG-MARKETCAP-")), None)
        mcps_fid = next((fid for fid in sorted_fids if fid.startswith("FIG-MKTCAP-PER-SHARE-")), None)
        bvps_fid = next((fid for fid in sorted_fids if fid.startswith("FIG-BVPS-") and fid != "FIG-BVPS-TO-TARGET-PCT"), None)
        bvps_pct_fid = "FIG-BVPS-TO-TARGET-PCT" if "FIG-BVPS-TO-TARGET-PCT" in fig_ids else None
        has_downside = bool(mc_fid) and all(fid in fig_ids for fid in ("FIG-SENS-W2-G0", "FIG-DCF-BASE"))
        fig_values = {
            f.get("figure_id"): f.get("value")
            for f in (outputs.get("figures") or [])
            if isinstance(f, dict) and f.get("figure_id")
        }
        has_gap = (
            "FIG-TP-VS-MKTCAP-GAP" in fig_ids
            and bool(mcps_fid)
            and isinstance(fig_values.get("FIG-TARGET-PRICE"), (int, float))
            and isinstance(fig_values.get(mcps_fid), (int, float))
        )
        gap_below = bool(has_gap and float(fig_values["FIG-TARGET-PRICE"]) < float(fig_values[mcps_fid]))

        if lang == "zh":
            name = subject.get("name_zh") or "摩尔线程"
            heads = {k: f"## {k} {title_for(k, 'zh')}" for k in required}
            scenario_line = (
                f"情景估值参考（基于显式估算假设 {asm_text} 的演示性 DCF 估算）：悲观情景 {ph('FIG-DCF-BEAR')}、"
                f"基准情景 {ph('FIG-DCF-BASE')}、乐观情景 {ph('FIG-DCF-BULL')}"
            )
            if has_weights:
                scenario_line += f"，目标价情景权重为 {ph('FIG-WEIGHT-BEAR')} / {ph('FIG-WEIGHT-BASE')} / {ph('FIG-WEIGHT-BULL')}"
            scenario_line += f"（{label}）。"
            bridge_line = ""
            if "FIG-OCF-FY2025" in fig_ids and "FIG-OCF-H1-2026" in fig_ids:
                hist_zh = f"历史经营现金流为负（FY2025 为 {ph('FIG-OCF-FY2025')}，2026H1 为 {ph('FIG-OCF-H1-2026')}"
                if "FIG-OCF-9M-2026" in fig_ids:
                    hist_zh += f"，2026 年前三季度为 {ph('FIG-OCF-9M-2026')}"
                hist_zh += "）"
                if all(fid in fig_ids for fid in ("FIG-REV-FY2025", "FIG-REV-GROWTH-FY2025", "FIG-GM-FY2025", "FIG-RD-INTENSITY-FY2025")):
                    hist_zh += (
                        f"，同期营业收入为 {ph('FIG-REV-FY2025')}（同比 {ph('FIG-REV-GROWTH-FY2025')}）、毛利率为 {ph('FIG-GM-FY2025')}、研发费用率为 {ph('FIG-RD-INTENSITY-FY2025')}"
                    )
                bridge_line = (
                    f"现金流衔接说明：{hist_zh}；预测期自由现金流转正并达到上述路径，系在收入增长、毛利率与费用率改善、资本开支与营运资本占用趋稳的显式演示性假设下给出（与显式假设 {asm_text} 一致），"
                    f"并非由历史数据机械推演，不构成公司指引或事实预测（{label}）。"
                )
            derivation_line = (
                f"目标价推导：三情景每股价值按目标价权重加权，即 {ph('FIG-WEIGHT-BEAR')} × {ph('FIG-DCF-BEAR')} + "
                f"{ph('FIG-WEIGHT-BASE')} × {ph('FIG-DCF-BASE')} + {ph('FIG-WEIGHT-BULL')} × {ph('FIG-DCF-BULL')} = {ph('FIG-TARGET-PRICE')}（{label}）。"
                if has_derivation
                else ""
            )
            inputs_line = ""
            if has_inputs:
                share_part = f"，总股本采用 {ph(share_fid)} 并假设预测期内不变" if share_fid else ""
                fcf_part_zh = "；".join(
                    f"{scen_label} " + "、".join(ph(fid) for fid in fcf_ids[key])
                    for key, scen_label in (("bear", "悲观情景"), ("base", "基准情景"), ("bull", "乐观情景"))
                )
                inputs_line = (
                    f"显式情景输入（演示性设定，非公司指引）：贴现率（WACC）分别为 {ph('FIG-WACC-BEAR')}、{ph('FIG-WACC-BASE')}、{ph('FIG-WACC-BULL')}，"
                    f"永续增长率分别为 {ph('FIG-G-BEAR')}、{ph('FIG-G-BASE')}、{ph('FIG-G-BULL')}；预测期各年自由现金流路径为{fcf_part_zh}；"
                    f"净现金按零处理（未逐项计入账面现金及有息负债，属演示性简化）{share_part}（{label}）。"
                )
            netcash_line = ""
            if bvps_fid and bvps_pct_fid:
                netcash_line = (
                    f"净现金简化说明：净现金按零处理可能低估每股价值（未逐项计入账面现金及有息负债）；FY2025 归母净资产每股 {ph(bvps_fid)} 约为演示性目标价的 {ph(bvps_pct_fid)}，"
                    f"仅为简化影响量级的账面参照，不等同于净现金，也不构成对目标价的调整（{label}）。"
                )
            if has_sens_axes and has_sens_center:
                sens_line = (
                    f"敏感性网格：以基准情景现金流为基础，贴现率取 {ph('FIG-SENS-WACC-LOW')} / {ph('FIG-SENS-WACC-BASE')} / {ph('FIG-SENS-WACC-HIGH')}，"
                    f"永续增长率取 {ph('FIG-SENS-G-LOW')} / {ph('FIG-SENS-G-BASE')} / {ph('FIG-SENS-G-HIGH')}，对应每股估值见敏感性表（基准网格点为 {ph('FIG-SENS-W1-G1')}；{label}）。"
                )
            elif has_sens_center:
                sens_line = f"敏感性参考：以基准情景现金流为基础，贴现率与永续增长率上下变动时的每股估值见敏感性表（基准网格点为 {ph('FIG-SENS-W1-G1')}；{label}）。"
            else:
                sens_line = f"敏感性参考：以基准情景现金流为基础，贴现率与永续增长率上下变动时的每股估值见敏感性表（{label}）。"
            sens_grid_line = ""
            if has_sens_grid:
                gzp = (
                    ("较低", "较低", "FIG-SENS-W0-G0"), ("较低", "基准", "FIG-SENS-W0-G1"), ("较低", "较高", "FIG-SENS-W0-G2"),
                    ("基准", "较低", "FIG-SENS-W1-G0"), ("基准", "基准", "FIG-SENS-W1-G1"), ("基准", "较高", "FIG-SENS-W1-G2"),
                    ("较高", "较低", "FIG-SENS-W2-G0"), ("较高", "基准", "FIG-SENS-W2-G1"), ("较高", "较高", "FIG-SENS-W2-G2"),
                )
                cells = "、".join(f"贴现率{w}且永续增长率{g}为 {ph(fid)}" for w, g, fid in gzp)
                sens_grid_line = f"敏感性网格（基于基准情景现金流，演示性 DCF 每股估值）：{cells}（{label}）。"
            downside_line = ""
            if has_downside:
                mcps_part = f"（按总股本折算约 {ph(mcps_fid)}/股）" if mcps_fid else ""
                gap_part = (
                    f"演示性目标价较该市值隐含每股价值{'低' if gap_below else '高'} {ph('FIG-TP-VS-MKTCAP-GAP')}；" if has_gap else ""
                )
                downside_line = (
                    f"估值下行提示：演示性目标价 {ph('FIG-TARGET-PRICE')} 为基于显式假设的模型输出，与报告期末总市值 {ph(mc_fid)}{mcps_part} 并列展示，不构成价格预测；"
                    f"{gap_part}两者差异主要源于演示性 DCF 假设、净现金按零处理及未使用可比公司倍数，不构成任何方向性建议；"
                    f"若较高贴现率与较低永续增长率组合成立，敏感性值 {ph('FIG-SENS-W2-G0')} 明显低于基准情景每股价值 {ph('FIG-DCF-BASE')}（{label}）。"
                )
            valuation_lines = (
                [scenario_line]
                + ([inputs_line] if inputs_line else [])
                + ([netcash_line] if netcash_line else [])
                + ([bridge_line] if bridge_line else [])
                + ([derivation_line] if derivation_line else [])
                + [sens_line]
                + ([sens_grid_line] if sens_grid_line else [])
                + list(clean.get("valuation", []))
                + [f"在显式估算假设 {asm_text} 下，目标价属于演示性模型输出而非披露事实：{ph('FIG-TARGET-PRICE')}（{label}）。"]
            )
            out_lines = [
                f"# iAnal 证据锚定公司研究备忘录 — {name}", "",
                heads["summary"],
                f"截至 as_of={as_of}，本演示稿依据冻结公开资料与登记证据整理 [{e0}]。",
                *clean["summary"],
                f"在显式估算假设 {asm_text} 下，演示性目标价为 {ph('FIG-TARGET-PRICE')}（{label}）。", "",
                heads["business"], *clean["business"], "",
                heads["industry"], *clean["industry"], "",
                heads["financials"],
                *clean["financials"], "",
                heads["valuation"], *valuation_lines, "",
                heads["risks"], *([downside_line] if downside_line else []), *clean["risks"], "",
                heads["appendix"],
                f"来源：公开披露资料均已登记于证据索引，完整第三方文件未入库 [{e0}]。",
                f"已知限制：本演示稿仅用于课程测试，模型数值来自显式假设并受公开信息与证据时点局限 [{e1}]。",
                *clean.get("appendix", []),
                dis.get("zh", ""),
            ]
        else:
            name = subject.get("name_en") or "Moore Threads"
            heads = {k: f"## {k} {title_for(k, 'en')}" for k in required}
            scenario_line = (
                f"Illustrative DCF scenario references (explicit assumptions {asm_text}): bear case {ph('FIG-DCF-BEAR')}, "
                f"base case {ph('FIG-DCF-BASE')} and bull case {ph('FIG-DCF-BULL')}"
            )
            if has_weights:
                scenario_line += f", with target-price weights {ph('FIG-WEIGHT-BEAR')} / {ph('FIG-WEIGHT-BASE')} / {ph('FIG-WEIGHT-BULL')}"
            scenario_line += f" ({label})."
            bridge_line = ""
            if "FIG-OCF-FY2025" in fig_ids and "FIG-OCF-H1-2026" in fig_ids:
                hist_en = f"historical operating cash flow was negative (FY2025 {ph('FIG-OCF-FY2025')}, 2026H1 {ph('FIG-OCF-H1-2026')}"
                if "FIG-OCF-9M-2026" in fig_ids:
                    hist_en += f", 2026 first nine months {ph('FIG-OCF-9M-2026')}"
                hist_en += ")"
                if all(fid in fig_ids for fid in ("FIG-REV-FY2025", "FIG-REV-GROWTH-FY2025", "FIG-GM-FY2025", "FIG-RD-INTENSITY-FY2025")):
                    hist_en += (
                        f", while FY2025 revenue was {ph('FIG-REV-FY2025')} (growth {ph('FIG-REV-GROWTH-FY2025')}), gross margin was {ph('FIG-GM-FY2025')} and the R&D expense ratio was {ph('FIG-RD-INTENSITY-FY2025')}"
                    )
                bridge_line = (
                    f"Cash-flow bridge: {hist_en}; the turn to positive forecast-period free cash flow along the path above reflects explicit illustrative assumptions of revenue growth, gross-margin and expense-ratio improvement and stable capital expenditure and working-capital needs (consistent with explicit assumptions {asm_text}); "
                    f"it is not mechanically derived from historical data and is not company guidance or a factual forecast ({label})."
                )
            derivation_line = (
                f"Target-price derivation: the three scenario per-share values are weighted as {ph('FIG-WEIGHT-BEAR')} × {ph('FIG-DCF-BEAR')} + "
                f"{ph('FIG-WEIGHT-BASE')} × {ph('FIG-DCF-BASE')} + {ph('FIG-WEIGHT-BULL')} × {ph('FIG-DCF-BULL')} = {ph('FIG-TARGET-PRICE')} ({label})."
                if has_derivation
                else ""
            )
            inputs_line = ""
            if has_inputs:
                share_part = f" and total shares use {ph(share_fid)} assumed unchanged over the forecast period" if share_fid else ""
                fcf_part_en = "; ".join(
                    f"{scen_label}: " + ", ".join(ph(fid) for fid in fcf_ids[key])
                    for key, scen_label in (("bear", "bear"), ("base", "base"), ("bull", "bull"))
                )
                inputs_line = (
                    f"Explicit illustrative scenario inputs (not company guidance): discount rates (WACC) are {ph('FIG-WACC-BEAR')} / {ph('FIG-WACC-BASE')} / {ph('FIG-WACC-BULL')}, "
                    f"terminal growth rates are {ph('FIG-G-BEAR')} / {ph('FIG-G-BASE')} / {ph('FIG-G-BULL')}; forecast-period free cash flow paths are {fcf_part_en}; "
                    f"net cash is treated as zero (no adjustment for cash or interest-bearing debt, a stated illustrative simplification){share_part} ({label})."
                )
            netcash_line = ""
            if bvps_fid and bvps_pct_fid:
                netcash_line = (
                    f"Net-cash simplification note: treating net cash as zero may understate per-share value because cash and interest-bearing debt are not separately reflected; "
                    f"FY2025 book value per share of {ph(bvps_fid)} is about {ph(bvps_pct_fid)} of the illustrative target price, which is a book-value scale reference only, not net cash, and is not an adjustment to the target price ({label})."
                )
            if has_sens_axes and has_sens_center:
                sens_line = (
                    f"Sensitivity grid: holding base-case cash flows, WACC values are {ph('FIG-SENS-WACC-LOW')} / {ph('FIG-SENS-WACC-BASE')} / {ph('FIG-SENS-WACC-HIGH')} "
                    f"and terminal growth rates are {ph('FIG-SENS-G-LOW')} / {ph('FIG-SENS-G-BASE')} / {ph('FIG-SENS-G-HIGH')}, with per-share values in the sensitivity table (base grid point {ph('FIG-SENS-W1-G1')}; {label})."
                )
            elif has_sens_center:
                sens_line = f"Sensitivity reference: holding base-case cash-flow inputs, per-share values for WACC and terminal-growth variations are shown in the sensitivity table (base grid point {ph('FIG-SENS-W1-G1')}; {label})."
            else:
                sens_line = f"Sensitivity reference: holding base-case cash-flow inputs, per-share values for WACC and terminal-growth variations are shown in the sensitivity table ({label})."
            sens_grid_line = ""
            if has_sens_grid:
                gzp = (
                    ("lower", "lower", "FIG-SENS-W0-G0"), ("lower", "base", "FIG-SENS-W0-G1"), ("lower", "higher", "FIG-SENS-W0-G2"),
                    ("base", "lower", "FIG-SENS-W1-G0"), ("base", "base", "FIG-SENS-W1-G1"), ("base", "higher", "FIG-SENS-W1-G2"),
                    ("higher", "lower", "FIG-SENS-W2-G0"), ("higher", "base", "FIG-SENS-W2-G1"), ("higher", "higher", "FIG-SENS-W2-G2"),
                )
                cells_en = ", ".join(f"{ph(fid)} (WACC {w}, terminal growth {g})" for w, g, fid in gzp)
                sens_grid_line = f"Sensitivity grid (base-case cash flows, illustrative DCF value per share): {cells_en} ({label})."
            downside_line = ""
            if has_downside:
                mcps_part = f" (about {ph(mcps_fid)} per share based on total shares)" if mcps_fid else ""
                gap_part = (
                    f"the illustrative target price is {ph('FIG-TP-VS-MKTCAP-GAP')} {'below' if gap_below else 'above'} that market-implied per-share value; "
                    if has_gap
                    else ""
                )
                downside_line = (
                    f"Valuation downside note: the illustrative target price {ph('FIG-TARGET-PRICE')} is a model output based on explicit assumptions, shown alongside period-end market capitalization {ph(mc_fid)}{mcps_part}, not as a price forecast; "
                    f"{gap_part}the difference mainly reflects illustrative DCF assumptions, zero net-cash treatment and the absence of comparable-company multiples, and implies no directional recommendation; "
                    f"if a higher discount rate coincides with lower terminal growth, the sensitivity value {ph('FIG-SENS-W2-G0')} is materially below the base-case per-share value {ph('FIG-DCF-BASE')} ({label})."
                )
            valuation_lines = (
                [scenario_line]
                + ([inputs_line] if inputs_line else [])
                + ([netcash_line] if netcash_line else [])
                + ([bridge_line] if bridge_line else [])
                + ([derivation_line] if derivation_line else [])
                + [sens_line]
                + ([sens_grid_line] if sens_grid_line else [])
                + list(clean.get("valuation", []))
                + [f"Under explicit illustrative assumptions {asm_text}, the target price is a model output, not a disclosed fact: {ph('FIG-TARGET-PRICE')} ({label})."]
            )
            out_lines = [
                f"# iAnal Evidence-Anchored Company Research Memo — {name}", "",
                heads["summary"],
                f"As of {as_of}, this demo memo relies only on frozen public sources and registered evidence [{e0}].",
                *clean["summary"],
                f"Under explicit illustrative assumptions {asm_text}, the illustrative target price is {ph('FIG-TARGET-PRICE')} ({label}).", "",
                heads["business"], *clean["business"], "",
                heads["industry"], *clean["industry"], "",
                heads["financials"],
                *clean["financials"], "",
                heads["valuation"], *valuation_lines, "",
                heads["risks"], *([downside_line] if downside_line else []), *clean["risks"], "",
                heads["appendix"],
                f"Sources: public disclosures registered in the evidence index; full third-party documents are not redistributed [{e0}].",
                f"Known limitations: this memo is for course testing only; model values come from explicit assumptions and public-information and point-in-time limits apply [{e1}].",
                *clean.get("appendix", []),
                dis.get("en", ""),
            ]
        return "\n".join(out_lines).strip() + "\n"

    # --------------------------------------------------------------------- utils
    @staticmethod
    def _repair_notes(state: dict) -> list[str]:
        notes: list[str] = []
        for f in (state.get("repair_packet") or [])[:10]:
            if isinstance(f, dict):
                notes.append(
                    f"{f.get('finding_id', '')} ({f.get('severity', '')}/{f.get('category', '')}): "
                    f"{str(f.get('observation', ''))[:180]} -> fix: {str(f.get('required_fix', ''))[:160]}"
                )
        return notes


_FIG_PLACEHOLDER_RE = re.compile(r"\{\{FIG:([^{}]+)\}\}")


def _normalize_figure_placeholders(sentence: str, fig_ids: set[str | None]) -> str:
    """Repair common LLM slips in figure placeholders.

    Handles missing/duplicated prefixes such as ``{{FIG:SHARES-2025}}``,
    ``{{FIG:FIG:FIG-SHARES-2025}}`` or ``{{FIG:FIG:GM-H1-2026}}`` and rewrites
    them to the canonical registered id (``{{FIG:FIG-SHARES-2025}}``).  Only ids
    that resolve to a registered figure are rewritten; anything else is left
    intact so the citation gate still rejects truly unknown figures.
    """

    if not fig_ids or "{{FIG:" not in sentence:
        return sentence
    upper_map = {str(fid).upper(): str(fid) for fid in fig_ids if fid}
    upper_map.setdefault("FIG-TARGET-PRICE", "FIG-TARGET-PRICE")

    def repl(match: re.Match) -> str:
        raw = match.group(1).strip()
        key_raw = raw
        while key_raw.upper().startswith("FIG:"):
            key_raw = key_raw[4:].strip()
        key = key_raw.upper()
        actual = upper_map.get(key) or upper_map.get("FIG-" + key)
        if not actual and key.startswith("FIG-"):
            actual = upper_map.get(key[4:])
        return "{{FIG:" + (actual or raw) + "}}"

    return _FIG_PLACEHOLDER_RE.sub(repl, sentence)


def _label_target_placeholders(sentence: str, lang: str, label: str) -> str:
    """Ensure every LLM-written target-price placeholder carries the exact label.

    The structured draft scaffold always emits labelled target-price sentences;
    if the model additionally mentions FIG-TARGET-PRICE in its own sentence, we
    insert the approved illustrative label immediately after the placeholder so
    the compliance gate remains satisfied without altering the claim.
    """

    token = "{{FIG:FIG-TARGET-PRICE}}"
    if token not in sentence or not label:
        return sentence
    out: list[str] = []
    idx = 0
    while True:
        pos = sentence.find(token, idx)
        if pos < 0:
            out.append(sentence[idx:])
            break
        out.append(sentence[idx: pos + len(token)])
        window = sentence[max(0, pos - 200): pos + len(token) + 200]
        if label not in window:
            out.append(f"（{label}）" if lang == "zh" else f" ({label})")
        idx = pos + len(token)
    return "".join(out)
