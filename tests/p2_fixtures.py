"""Deterministic P2 test fixtures (synthetic values on copied frozen inputs).

No real network calls and no real company figures are used for the synthetic
model numbers; the frozen brief/config/excerpts are copied from the repository
into a temporary project root so tests never touch the real ``runs/``/``output/``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from app.core import inputs as inputs_mod
from app.core.artifacts import canonical_json
from app.tools import evidence as evidence_tool
from app.tools import finance

REPO_ROOT = Path(__file__).resolve().parents[1]
FROZEN_DIRS = ("data/companies/moore_threads", "data/updates/moore_2026q3")


class FakeClock:
    def __init__(self, start: float = 1_797_724_800.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


def copy_frozen_data(dst_root: str | Path) -> Path:
    root = Path(dst_root)
    for rel in FROZEN_DIRS:
        src = REPO_ROOT / rel
        dst = root / rel
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return root


EVIDENCE_SPECS = [
    (
        "SRC-AR2025-01",
        "报告期内，公司实现营业收入150,552.51万元，较上年同期增长243.37%。",
        {"section": "近三年主要会计数据和财务指标", "page": 13},
    ),
    (
        "SRC-AR2025-01",
        "公司持续保持高强度的研发投入，研发投入占营业收入的比例为86.68%。",
        {"section": "重要提示", "page": 2},
    ),
    (
        "SRC-H1-2026-01",
        "整体毛利率水平达到56.95%。",
        {"section": "经营情况讨论", "page": 17},
    ),
]

UPDATE_EVIDENCE_SPEC = (
    "SRC-Q3-2026-03",
    "公司前三季度营业收入为32.89亿元，同比增长319.15%；归母净利润为3769.73万元，同比增长105.21%；扣非归母净利润为-1.31亿元，同比增长83.37%；基本每股收益0.08元。",
    {"section": "前三季度要点", "paragraph": 2},
)


def make_evidence_doc(inputs: inputs_mod.SubjectInputs, *, include_update: bool | None = None) -> dict:
    include = inputs.is_update_run if include_update is None else bool(include_update)
    sources = inputs.sources_for(include_update=include)
    specs = list(EVIDENCE_SPECS)
    if include:
        specs = specs + [UPDATE_EVIDENCE_SPEC]
    items = []
    for idx, (source_id, quote, locator) in enumerate(specs, 1):
        src = sources[source_id]
        items.append(
            {
                "evidence_id": f"EV-{idx:06d}",
                "source_id": source_id,
                "doc_type": src["doc_type"],
                "fiscal_period": src["fiscal_period"],
                "origin": "public",
                "source_url": src["source_url"],
                "locator": locator,
                "quote": quote,
                "quote_hash": evidence_tool.quote_hash(quote),
                "published_at": src["published_at"],
                "available_at": src["available_at"],
                "source_sha256": src["sha256"],
                "is_estimate": False,
                "derived_from": [],
            }
        )
    return {"substep": "evidence", "evidence_items": items, "gaps": []}


def make_assumptions_doc() -> dict:
    return {
        "substep": "model",
        "assumptions": [
            {
                "assumption_id": "ASM-01",
                "text": "Synthetic test assumption: forecast-period revenue grows and margins improve gradually.",
                "basis": "EV-000001 (fixture only)",
                "is_estimate": True,
            },
            {
                "assumption_id": "ASM-02",
                "text": "Synthetic test assumption: explicit WACC and terminal growth inputs.",
                "basis": "EV-000003 (fixture only)",
                "is_estimate": True,
            },
        ],
        "gaps": [],
    }


def make_model_outputs(as_of: str, assumptions: list[dict] | None = None) -> dict:
    """Build a small, fully recomputable synthetic figure registry."""

    assumptions = assumptions if assumptions is not None else make_assumptions_doc()["assumptions"]
    net_cash = 5000.0
    shares = 470.03
    scenario_inputs = {
        "bear": {"fcf_forecast": [250.0, 300.0, 340.0], "wacc": 0.12, "terminal_growth": 0.02, "net_cash": net_cash, "shares": shares},
        "base": {"fcf_forecast": [500.0, 700.0, 900.0], "wacc": 0.10, "terminal_growth": 0.03, "net_cash": net_cash, "shares": shares},
        "bull": {"fcf_forecast": [800.0, 1100.0, 1400.0], "wacc": 0.085, "terminal_growth": 0.035, "net_cash": net_cash, "shares": shares},
    }
    scenario_raw = {k: finance.evaluate_formula("dcf_per_share", v) for k, v in scenario_inputs.items()}

    figures = [
        finance.make_figure(
            "FIG-REV", "revenue_fy2025", "reported", {"raw_value": 15055.25, "evidence_id": "EV-000001"},
            "CNY_m", "FY2025", "Reported figure (synthetic fixture)", decimals=2, assumption_ids=["ASM-01"],
        ),
        finance.make_figure(
            "FIG-GM", "gross_margin_h1_2026", "reported", {"raw_value": 65.57, "evidence_id": "EV-000003"},
            "%", "2026H1", "Reported figure (synthetic fixture)", decimals=2, assumption_ids=["ASM-01"],
        ),
    ]
    for key, fid in (("bear", "FIG-DCF-BEAR"), ("base", "FIG-DCF-BASE"), ("bull", "FIG-DCF-BULL")):
        figures.append(
            finance.make_figure(
                fid, f"dcf_value_per_share_{key}", "dcf_per_share", scenario_inputs[key],
                "CNY_per_share", "12-month", f"DCF per share ({key} scenario, synthetic fixture)",
                decimals=2, assumption_ids=["ASM-01", "ASM-02"],
            )
        )
    target_inputs = {
        "scenario_values": scenario_raw,
        "weights": {"bear": 0.25, "base": 0.5, "bull": 0.25},
    }
    target = finance.make_figure(
        "FIG-TARGET-PRICE", "target_price_per_share", "target_price", target_inputs,
        "CNY_per_share", "12-month", "Weighted scenario DCF per share (illustrative demo fixture)",
        decimals=2, assumption_ids=["ASM-01", "ASM-02"],
        is_illustrative=True, rating=None, method="Illustrative weighted DCF scenario output (synthetic fixture)",
    )
    figures.append(target)
    tables = [
        {
            "table_id": "valuation_scenarios",
            "title": "Scenario valuation (synthetic fixture)",
            "columns": ["Scenario", "Value per share"],
            "rows": [
                ["Bear", "FIG-DCF-BEAR"],
                ["Base", "FIG-DCF-BASE"],
                ["Bull", "FIG-DCF-BULL"],
                ["Illustrative target price", "FIG-TARGET-PRICE"],
            ],
        }
    ]
    return {
        "schema_version": "1.0",
        "as_of": as_of,
        "currency": "CNY",
        "units": "CNY_m",
        "figures": figures,
        "target_price": dict(target),
        "assumptions": assumptions,
        "tables": tables,
    }


DRAFT_ZH_TEMPLATE = """# iAnal 证据锚定公司研究备忘录（演示 fixture）

## summary 摘要
截至 as_of=__AS_OF__，本演示稿基于冻结公开资料整理 [EV-000001]。
演示性目标价为 {{FIG:FIG-TARGET-PRICE}}（__LABEL_ZH__） [EV-000001]。

## business 商业模式与产品
公司业务与产品表述均来自已登记公开来源 [EV-000001]。

## industry 行业与竞争
行业与竞争讨论仅依据已登记公开资料 [EV-000002]。

## financials 财务分析
演示性财务指标显示营业收入为 {{FIG:FIG-REV}}、毛利率为 {{FIG:FIG-GM}} [EV-000001]。

## valuation 估值与目标价
演示性基准情景估值为 {{FIG:FIG-DCF-BASE}}，情景区间参考 {{FIG:FIG-DCF-BEAR}} 与 {{FIG:FIG-DCF-BULL}} [EV-000003]。
在显式假设下，课程演示性目标价为 {{FIG:FIG-TARGET-PRICE}}（__LABEL_ZH__） [EV-000001]。

## risks 风险与反方观点
本演示稿存在数据与假设局限，相关结论属于估算而非事实 [EV-000002]。

## appendix 附录
来源：公开披露资料均已在证据索引登记 [EV-000001]。
已知限制：本演示稿仅用于课程测试，模型数值为合成 fixture，不代表真实公司 [EV-000002]。
__DISCLAIMER_ZH__
"""

DRAFT_EN_TEMPLATE = """# iAnal Evidence-Anchored Company Research Memo (demo fixture)

## summary Summary
As of __AS_OF__, this demo memo is based on frozen public sources [EV-000001].
The illustrative target price is {{FIG:FIG-TARGET-PRICE}} (__LABEL_EN__) [EV-000001].

## business Business & Products
Business and product statements come only from registered public sources [EV-000001].

## industry Industry & Competition
Industry and competition discussion relies only on registered public sources [EV-000002].

## financials Financial Analysis
The demo financials show revenue of {{FIG:FIG-REV}} and a gross margin of {{FIG:FIG-GM}} [EV-000001].

## valuation Valuation & Target Price
The demo base-case value is {{FIG:FIG-DCF-BASE}}, with scenario references {{FIG:FIG-DCF-BEAR}} and {{FIG:FIG-DCF-BULL}} [EV-000003].
Under explicit assumptions, the illustrative target price is {{FIG:FIG-TARGET-PRICE}} (__LABEL_EN__) [EV-000001].

## risks Risks & Counterarguments
This demo has data and assumption limitations; the estimates are not statements of fact [EV-000002].

## appendix Appendix
Sources: public disclosures are registered in the evidence index [EV-000001].
Known limitations: this memo is for course testing only and the model numbers are a synthetic fixture, not real company figures [EV-000002].
__DISCLAIMER_EN__
"""


def make_drafts(as_of: str, config: dict) -> dict:
    dis = config.get("disclaimers") or {}
    tp = ((config.get("sections") or {}).get("valuation") or {}).get("target_price") or {}
    zh = (
        DRAFT_ZH_TEMPLATE.replace("__AS_OF__", as_of)
        .replace("__LABEL_ZH__", tp.get("label_zh", ""))
        .replace("__DISCLAIMER_ZH__", dis.get("zh", ""))
    )
    en = (
        DRAFT_EN_TEMPLATE.replace("__AS_OF__", as_of)
        .replace("__LABEL_EN__", tp.get("label_en", ""))
        .replace("__DISCLAIMER_EN__", dis.get("en", ""))
    )
    return {"zh": zh, "en": en}


def make_candidate(inputs: inputs_mod.SubjectInputs) -> dict:
    drafts = make_drafts(inputs.as_of, inputs.config)
    return {
        "evidence": make_evidence_doc(inputs),
        "assumptions": make_assumptions_doc(),
        "outputs": make_model_outputs(inputs.as_of),
        "drafts": drafts,
    }


def write_candidate(controller, run_id: str, *, evidence=None, assumptions=None, outputs=None, drafts=None) -> dict:
    state = controller.get_state(run_id)
    round_no = int(state["round"])
    inputs = inputs_mod.load_subject_inputs(controller.root, for_update=state.get("run_type") == "update")
    base = make_candidate(inputs)
    ev = evidence if evidence is not None else base["evidence"]
    ass = assumptions if assumptions is not None else base["assumptions"]
    out = outputs if outputs is not None else base["outputs"]
    dr = drafts if drafts is not None else base["drafts"]
    controller.write_work_file(run_id, round_no, "evidence.json", ev)
    controller.write_work_file(run_id, round_no, "assumptions.json", ass)
    controller.write_work_file(run_id, round_no, "model/outputs.json", out)
    controller.write_work_file(run_id, round_no, "draft.zh.md", dr["zh"])
    controller.write_work_file(run_id, round_no, "draft.en.md", dr["en"])
    return {"evidence": ev, "assumptions": ass, "outputs": out, "drafts": dr}


def make_review(state: dict, *, verdict: str = "clean", findings: list | None = None, report_id: str | None = None, checked_scope: list | None = None, **overrides) -> dict:
    cand = state["candidate"]
    review = {
        "report_id": report_id or f"REV-R{int(state['round']):02d}-01",
        "reviewer_role": "reviewer",
        "run_id": state["run_id"],
        "round": state["round"],
        "candidate_id": cand["candidate_id"],
        "candidate_hash": cand["candidate_hash"],
        "evidence_set_hash": cand["evidence_set_hash"],
        "input_version": {
            "data_manifest_hash": state["data_manifest_hash"],
            "config_hash": state["config_hash"],
            "brief_hash": state["brief_hash"],
        },
        "verdict": verdict,
        "findings": findings or [],
        "checked_scope": checked_scope or ["citation", "pit", "numeric", "valuation", "target_price", "bilingual", "wording", "risks"],
        "summary": "fixture review",
    }
    review.update(overrides)
    return review


def make_finding(finding_id: str, severity: str = "MAJOR", *, language: str = "both", category: str = "numeric", observation: str = "fixture finding", required_fix: str = "fix it", acceptance_check: str = "gate passes") -> dict:
    return {
        "finding_id": finding_id,
        "severity": severity,
        "category": category,
        "language": language,
        "location": {"artifact": "draft.zh.md", "anchor": "§valuation"},
        "observation": observation,
        "evidence_refs": ["EV-000001"],
        "required_fix": required_fix,
        "acceptance_check": acceptance_check,
    }


def drive_to_review(controller, run_id: str, *, begin_steps: bool = True, tool_calls_per_step: int = 0, llm_calls_per_step: int = 0, candidate: dict | None = None) -> dict:
    state = controller.get_state(run_id)
    if state["state"] == "READY":
        controller.start_round(run_id)
    if begin_steps:
        for step in ("evidence", "model", "draft"):
            controller.begin_step(run_id, step)
            for _ in range(tool_calls_per_step):
                controller.record_tool_call(run_id, f"fixture-{step}")
            for _ in range(llm_calls_per_step):
                controller.record_llm_call(run_id, 0.5, {"prompt_tokens": 10, "completion_tokens": 5})
    write_candidate(controller, run_id, **(candidate or {}))
    return controller.freeze_candidate(run_id)


def drive_to_awaiting_approval(controller, run_id: str, *, review_kwargs: dict | None = None, candidate: dict | None = None, begin_steps: bool = True) -> tuple[dict, dict | None]:
    res = drive_to_review(controller, run_id, begin_steps=begin_steps, candidate=candidate)
    if res["status"] != "in_review":
        return res, None
    controller.begin_step(run_id, "reviewer")
    state = controller.get_state(run_id)
    review = make_review(state, **(review_kwargs or {}))
    res2 = controller.submit_review(run_id, review)
    return res2, review


def drive_to_delivered(controller, run_id: str, *, review_kwargs: dict | None = None, candidate: dict | None = None, signed_by: str = "Owner") -> dict:
    res, _ = drive_to_awaiting_approval(controller, run_id, review_kwargs=review_kwargs, candidate=candidate)
    if res.get("status") != "awaiting_approval":
        raise AssertionError(f"expected awaiting_approval, got {res.get('status')}: {res.get('findings')}")
    return controller.approve(run_id, signed_by=signed_by)


def json_canonical(obj) -> str:
    return canonical_json(obj)
