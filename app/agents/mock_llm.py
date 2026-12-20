"""Deterministic Mock LLM for P3 dry-runs and tests (same interface as LLMClient).

The mock never calls the network.  It inspects the structured JSON user prompt
(``task`` + payload) and returns valid structured outputs so the whole
pipeline (Orchestrator → Researcher → deterministic gates → Reviewer →
AWAITING_APPROVAL → Owner approve → DELIVERED) can be exercised end-to-end.
"""

from __future__ import annotations

import json

_USAGE = {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200, "cost": 0.0}

_DEFAULT_SECTIONS = ["summary", "business", "industry", "financials", "valuation", "risks", "appendix"]


class MockLLMClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _mock_plan(payload: dict) -> dict:
        required = payload.get("required_sections") or _DEFAULT_SECTIONS
        focus_zh = {
            "summary": "概括公开披露的关键财务与经营事实，并给出演示性估值区间与目标价（无评级）。",
            "business": "梳理全功能 GPU、MUSA 架构、云端产品线与智算集群等业务与产品信息。",
            "industry": "基于公开资料讨论 AI 算力需求、国产替代与竞争格局，并标注证据局限。",
            "financials": "基于已登记证据分析收入、毛利率、亏损、研发投入与现金流变化。",
            "valuation": "以显式假设构建 bear/base/bull 情景 DCF、敏感性说明与演示性目标价。",
            "risks": "列出持续亏损、客户集中、存货与现金流、研发投入与估值假设等反方风险。",
            "appendix": "列示来源说明、已知限制与中英文免责声明。",
        }
        return {
            "kind": "plan",
            "chapter_focus": {k: focus_zh.get(k, "依据已登记公开证据撰写。") for k in required},
            "evidence_questions": [
                "FY2025 营业收入、毛利率、归母净利润与研发投入占比是多少？",
                "2026Q1 与 2026H1 的收入增速、亏损收窄、经营现金流与存货变化如何？",
                "公司主要产品线、MUSA 架构与夸娥智算集群的公开披露信息是什么？",
                "客户集中度、存货占比与经营现金流等主要风险证据有哪些？",
                "在显式 DCF 假设下，情景区间与演示性目标价如何推导、敏感性如何？",
            ],
            "model_scope": {
                "method": "DCF-led illustrative scenario model (bear/base/bull, explicit assumptions; no rating)",
                "scenarios": ["bear", "base", "bull"],
                "sensitivity_drivers": ["WACC", "terminal growth", "revenue growth", "margin"],
                "target_price_figure_id": "FIG-TARGET-PRICE",
                "rating_allowed": False,
            },
            "notes": ["Mock Orchestrator plan (P3 dry-run)"],
        }

    @staticmethod
    def _mock_repair(payload: dict) -> dict:
        items = []
        for f in (payload.get("findings") or [])[:8]:
            if not isinstance(f, dict):
                continue
            gate = str(f.get("gate") or "")
            cat = str(f.get("category") or "")
            if gate in {"G-NUM-02"} or cat in {"numeric", "valuation", "assumption"}:
                target = "model"
            elif gate in {"G-EVD-01", "G-PIT-01"} or cat in {"evidence", "pit"}:
                target = "evidence"
            else:
                target = "draft"
            items.append(
                {
                    "finding_ids": [str(f.get("finding_id") or "F-MOCK-001")],
                    "target_substep": target,
                    "language": "both",
                    "instruction": "Fix: " + str(f.get("required_fix") or f.get("observation") or "resolve the finding")[:180],
                    "acceptance_check": str(f.get("acceptance_check") or "The finding is resolved and the gate/review passes.")[:180],
                }
            )
        if not items:
            items = [{"finding_ids": ["F-MOCK-001"], "target_substep": "draft", "language": "both", "instruction": "Re-check the candidate against the rubric and tighten disclosures.", "acceptance_check": "All gates and the clean review pass."}]
        return {
            "kind": "repair",
            "repair_items": items,
            "do_not_change": ["policy", "budgets", "source whitelist", "acceptance thresholds"],
            "notes": "Mock Orchestrator repair instructions",
        }

    @staticmethod
    def _mock_draft(payload: dict) -> dict:
        ev_ids = [e["evidence_id"] for e in payload.get("evidence_digest") or [] if e.get("evidence_id")]
        if not ev_ids:
            ev_ids = ["EV-000001"]
        e = lambda i: ev_ids[i % len(ev_ids)]  # noqa: E731
        as_of = payload.get("as_of", "")
        company = payload.get("company") or {}
        zh_name = company.get("name_zh") or "摩尔线程"
        en_name = company.get("name_en") or "Moore Threads"
        disc = payload.get("disclosures") or {}
        label_zh = disc.get("label_zh", "")
        label_en = disc.get("label_en", "")
        disclaimer_zh = disc.get("disclaimer_zh", "")
        disclaimer_en = disc.get("disclaimer_en", "")
        figs = [f["figure_id"] for f in (payload.get("figure_digest") or []) if f.get("figure_id")]
        reported = [fid for fid in figs if not fid.startswith("FIG-DCF-") and fid != "FIG-TARGET-PRICE"][:3]
        while len(reported) < 3:
            reported.append("FIG-TARGET-PRICE")
        f1, f2, f3 = reported[0], reported[1], reported[2]

        zh = f"""# iAnal 证据锚定公司研究备忘录 — {zh_name}

## summary 摘要
截至 as_of={as_of}，本演示稿仅依据冻结公开资料与已登记证据整理 [{e(0)}]。
演示性目标价为 {{{{FIG:FIG-TARGET-PRICE}}}}（{label_zh}） [{e(0)}]。

## business 商业模式与产品
公司业务、产品线与技术路线信息均来自已登记公开来源 [{e(1)}]。

## industry 行业与竞争
行业与竞争讨论属于基于公开资料的演示性分析，不构成事实保证 [{e(2)}]。

## financials 财务分析
演示性财务数据点包括 {{{{FIG:{f1}}}}}、{{{{FIG:{f2}}}}} 与 {{{{FIG:{f3}}}}}，均由工具按公开披露口径格式化 [{e(3)}]。

## valuation 估值与目标价
情景估值参考：基准情景 {{{{FIG:FIG-DCF-BASE}}}}、悲观情景 {{{{FIG:FIG-DCF-BEAR}}}} 与乐观情景 {{{{FIG:FIG-DCF-BULL}}}}，均为演示性 DCF 估算 [{e(4)}]。
在显式假设下，课程演示性目标价为 {{{{FIG:FIG-TARGET-PRICE}}}}（{label_zh}） [{e(0)}]。

## risks 风险与反方观点
本演示稿受数据与假设限制，估值结果对折现率、永续增长率与情景设定敏感，相关结论属于演示性估算 [{e(5)}]。

## appendix 附录
来源：公开披露资料均已登记于证据索引，完整第三方文件未入库 [{e(0)}]。
已知限制：本演示稿仅用于课程测试，模型数值来自显式假设并受公开信息与证据时点局限 [{e(1)}]。
{disclaimer_zh}
"""

        en = f"""# iAnal Evidence-Anchored Company Research Memo — {en_name}

## summary Summary
As of {as_of}, this demo memo relies only on frozen public sources and registered evidence [{e(0)}].
The illustrative target price is {{{{FIG:FIG-TARGET-PRICE}}}} ({label_en}) [{e(0)}].

## business Business & Products
Business, product and technology statements come only from registered public sources [{e(1)}].

## industry Industry & Competition
Industry and competition discussion is a demo analysis based on public sources only [{e(2)}].

## financials Financial Analysis
Illustrative disclosed data points include {{{{FIG:{f1}}}}}, {{{{FIG:{f2}}}}} and {{{{FIG:{f3}}}}}, formatted by the tool from public disclosures [{e(3)}].

## valuation Valuation & Target Price
Scenario references: base case {{{{FIG:FIG-DCF-BASE}}}}, bear case {{{{FIG:FIG-DCF-BEAR}}}} and bull case {{{{FIG:FIG-DCF-BULL}}}} (illustrative DCF estimates) [{e(4)}].
Under explicit assumptions, the illustrative target price is {{{{FIG:FIG-TARGET-PRICE}}}} ({label_en}) [{e(0)}].

## risks Risks & Counterarguments
This demo is subject to data and assumption limitations; the valuation is sensitive to discount-rate, terminal-growth and scenario settings, and the estimates are not statements of fact [{e(5)}].

## appendix Appendix
Sources: public disclosures registered in the evidence index; full third-party documents are not redistributed [{e(0)}].
Known limitations: this memo is for course testing only; model values come from explicit assumptions and public-information and point-in-time limits apply [{e(1)}].
{disclaimer_en}
"""
        return {"zh": zh, "en": en}

    @staticmethod
    def _mock_review(payload: dict) -> dict:
        rnd = int(payload.get("round") or 1)
        return {
            "report_id": f"REV-R{rnd:02d}-MOCK",
            "reviewer_role": "reviewer",
            "run_id": payload.get("run_id"),
            "round": rnd,
            "candidate_id": payload.get("candidate_id"),
            "candidate_hash": payload.get("candidate_hash"),
            "evidence_set_hash": payload.get("evidence_set_hash"),
            "input_version": payload.get("input_version"),
            "verdict": "clean",
            "findings": [],
            "checked_scope": payload.get("checked_scope") or ["citation", "pit", "numeric", "valuation", "target_price", "bilingual", "wording", "risks"],
            "summary": "Mock Reviewer (P3 dry-run): citation/PIT/numeric/valuation/target-price/bilingual/wording/risk checks found no blocking issues.",
        }

    # ------------------------------------------------------------- public API
    def complete_json(self, system: str, user: str, *, task: str = "", max_tokens: int = 2500, temperature: float = 0.2, timeout: float | None = None):
        try:
            payload = json.loads(user)
        except Exception as exc:
            raise ValueError(f"MockLLMClient expects a JSON user payload: {exc}") from exc
        t = task or payload.get("task") or ""
        self.calls.append({"task": t, "payload": payload})
        if t == "orchestrator_plan":
            obj = self._mock_plan(payload)
        elif t == "orchestrator_repair":
            obj = self._mock_repair(payload)
        elif t == "researcher_evidence":
            obj = {"selected": list(payload.get("default_selected_cids") or []), "gaps": []}
        elif t == "researcher_model":
            obj = payload.get("default_model_plan") or {}
        elif t == "researcher_draft":
            obj = self._mock_draft(payload)
        elif t == "reviewer_review":
            obj = self._mock_review(payload)
        else:
            raise ValueError(f"MockLLMClient: unknown task {t!r}")
        return json.loads(json.dumps(obj, ensure_ascii=False)), dict(_USAGE)
