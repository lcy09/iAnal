"""P3 agent tests: catalogue, validators, mock end-to-end pipeline (initiation + update), retries and pause/resume."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.agents import catalog as catalog_mod
from app.agents.common import AgentOutputError
from app.agents.llm_client import LLMParseError
from app.agents.mock_llm import MockLLMClient
from app.agents.orchestrator import Orchestrator
from app.agents.pipeline import run_mock_pipeline, run_pipeline
from app.agents.researcher import Researcher, default_model_plan
from app.agents.reviewer import Reviewer
from app.core import gates
from app.core import manifest as manifest_mod
from app.core.controller import Controller
from app.core.inputs import load_subject_inputs
from app.tools import finance
from tests.p2_fixtures import FakeClock, copy_frozen_data, drive_to_delivered

REQUIRED_TASKS = ["orchestrator_plan", "researcher_evidence", "researcher_model", "researcher_draft", "reviewer_review"]


class AgentTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-agents-")
        self.root = copy_frozen_data(self._td.name)
        self.clock = FakeClock()
        self.ctrl = Controller(self.root, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def inputs(self, update: bool = False):
        return load_subject_inputs(self.root, for_update=update)


class TestCatalogAndValidators(AgentTestBase):
    def test_catalog_resolves_for_initial_and_update_runs(self):
        inp = self.inputs(False)
        cat = catalog_mod.load_catalog(inp)
        self.assertGreaterEqual(len(cat), 40)
        defaults = catalog_mod.default_selected_cids(cat)
        self.assertEqual(len(defaults), 30)
        ev = catalog_mod.build_evidence_doc(cat, defaults)
        self.assertEqual(len(ev["evidence_items"]), 30)
        self.assertEqual(ev["evidence_items"][0]["evidence_id"], "EV-000001")
        self.assertTrue(ev["evidence_items"][0]["catalog_id"].startswith("C-"))
        self.assertEqual(gates.gate_evidence(inp, ev)["status"], "pass")
        probe = {"assumptions": [{"assumption_id": "ASM-01", "text": "probe", "basis": "EV-000001", "is_estimate": True}]}
        self.assertEqual(gates.gate_pit(inp, ev, probe)["status"], "pass")
        figs = catalog_mod.reported_figures_for(ev, cat)
        fids = [f["figure_id"] for f in figs]
        self.assertEqual(len(fids), len(set(fids)), "figure ids must be unique")
        self.assertIn("FIG-REV-FY2025", fids)
        self.assertEqual(figs[0]["evidence_id"], "EV-000001")

        up_inp = self.inputs(True)
        up_cat = catalog_mod.load_catalog(up_inp)
        self.assertGreater(len(up_cat), len(cat))
        up_defaults = catalog_mod.default_selected_cids(up_cat)
        self.assertEqual(len(up_defaults), 40)
        self.assertTrue(any(c.startswith("C-Q3-") for c in up_defaults))
        self.assertIn("FIG-REV-9M-2026", [f["figure_id"] for f in catalog_mod.reported_figures_for(catalog_mod.build_evidence_doc(up_cat, up_defaults), up_cat)])

    def test_orchestrator_validators(self):
        inp = self.inputs()
        orch = Orchestrator()
        state = {"round": 1, "repair_packet": [{"finding_id": "F-R1-001", "severity": "MAJOR", "category": "numeric", "observation": "bad", "required_fix": "fix", "acceptance_check": "ok"}]}
        system, user, task = orch.plan_request(inp, state)
        self.assertEqual(task, "orchestrator_plan")
        self.assertIn("JSON", system.upper())
        payload = json.loads(user)
        mock = MockLLMClient()
        obj, usage = mock.complete_json(system, user, task=task)
        plan = orch.validate_plan(obj, inp, state)
        self.assertEqual(plan["kind"], "plan")
        self.assertEqual(set(plan["chapter_focus"]), set(inp.config["sections"]["required"]))
        self.assertFalse(plan["model_scope"]["rating_allowed"])
        self.assertNotIn("catalysts", plan["chapter_focus"])
        # invalid plans
        bad = copy.deepcopy(obj)
        bad["chapter_focus"]["catalysts"] = "should be rejected"
        with self.assertRaises(AgentOutputError):
            orch.validate_plan(bad, inp, state)
        bad2 = copy.deepcopy(obj)
        bad2["model_scope"]["target_price_figure_id"] = "FIG-WRONG"
        with self.assertRaises(AgentOutputError):
            orch.validate_plan(bad2, inp, state)
        bad3 = copy.deepcopy(obj)
        bad3["evidence_questions"] = ["only one"]
        with self.assertRaises(AgentOutputError):
            orch.validate_plan(bad3, inp, state)
        # repair
        system, user, task = orch.repair_request(inp, state, state["repair_packet"])
        self.assertEqual(task, "orchestrator_repair")
        robj, _ = mock.complete_json(system, user, task=task)
        rep = orch.validate_repair(robj, inp, state)
        self.assertEqual(rep["kind"], "repair")
        self.assertEqual(rep["repair_items"][0]["target_substep"], "model")
        self.assertEqual(rep["repair_items"][0]["finding_ids"], ["F-R1-001"])
        with self.assertRaises(AgentOutputError):
            orch.validate_repair({"kind": "repair", "repair_items": []}, inp, state)

    def test_researcher_validators(self):
        inp = self.inputs()
        cat = catalog_mod.load_catalog(inp)
        defaults = catalog_mod.default_selected_cids(cat)
        res = Researcher()
        # evidence selection: defaults required, unknown cids rejected, order normalised
        system, user, task = res.evidence_request(inp, {"round": 1}, cat, defaults)
        self.assertEqual(task, "researcher_evidence")
        obj = {"selected": list(reversed(defaults)), "gaps": ["gap"]}
        sel = res.validate_evidence_selection(obj, inp, cat, defaults)
        self.assertEqual(sel["selected"], defaults)
        with self.assertRaises(AgentOutputError):
            res.validate_evidence_selection({"selected": defaults[1:]}, inp, cat, defaults)
        with self.assertRaises(AgentOutputError):
            res.validate_evidence_selection({"selected": defaults + ["C-NOPE"]}, inp, cat, defaults)
        ev = catalog_mod.build_evidence_doc(cat, sel["selected"], gaps=sel["gaps"])
        # model plan: default plan passes; mutations rejected
        obj = default_model_plan(inp, ev, cat)
        res.validate_model_plan(obj, inp, ev, cat)
        self.assertEqual(finance.verify_registry(
            res.validate_model_plan(obj, inp, ev, cat)["outputs"], policy=inp.config["policy"], assumptions=obj["assumptions"]
        ), [])
        bad = copy.deepcopy(obj)
        bad["assumptions"][0]["is_estimate"] = False
        with self.assertRaises(AgentOutputError):
            res.validate_model_plan(bad, inp, ev, cat)
        bad2 = copy.deepcopy(obj)
        bad2["target_price"]["weights"] = {"bear": 0.5, "base": 0.5, "bull": 0.5}
        with self.assertRaises(AgentOutputError):
            res.validate_model_plan(bad2, inp, ev, cat)
        bad3 = copy.deepcopy(obj)
        bad3["scenarios"]["bear"], bad3["scenarios"]["bull"] = bad3["scenarios"]["bull"], bad3["scenarios"]["bear"]
        with self.assertRaises(AgentOutputError):
            res.validate_model_plan(bad3, inp, ev, cat)
        bad4 = copy.deepcopy(obj)
        bad4["target_price"]["assumption_ids"] = ["ASM-99"]
        with self.assertRaises(AgentOutputError):
            res.validate_model_plan(bad4, inp, ev, cat)
        bad5 = copy.deepcopy(obj)
        bad5["scenarios"]["base"]["wacc"] = 0.02  # below terminal growth 0.03
        with self.assertRaises(AgentOutputError):
            res.validate_model_plan(bad5, inp, ev, cat)

        model = res.validate_model_plan(obj, inp, ev, cat)
        outputs = model["outputs"]
        # draft validation: mock draft passes; broken drafts rejected
        draft_system, draft_user, draft_task = res.draft_request(inp, {"round": 1}, ev, model["assumptions_doc"], outputs)
        self.assertEqual(draft_task, "researcher_draft")
        payload = json.loads(draft_user)
        self.assertEqual(payload["as_of"], inp.as_of)
        mock = MockLLMClient()
        dobj, _ = mock.complete_json(draft_system, draft_user, task=draft_task)
        good = res.validate_drafts(dobj, inp, ev, outputs)
        self.assertIn("## valuation", good["zh"])
        self.assertIn("{{FIG:FIG-TARGET-PRICE}}", good["en"])
        # missing citation sentence
        bad_d = copy.deepcopy(dobj)
        zh_lines = bad_d["zh"].splitlines()
        idx = zh_lines.index("## business 商业模式与产品")
        zh_lines[idx + 1] = "公司业务与产品线信息均来自公开来源。"
        bad_d["zh"] = "\n".join(zh_lines)
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad_d, inp, ev, outputs)
        # raw number
        bad_num = copy.deepcopy(dobj)
        bad_num["zh"] = bad_num["zh"].replace("{{FIG:FIG-REV-FY2025}}", "17.36 亿元")
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad_num, inp, ev, outputs)
        # prohibited rating / catalyst word
        bad_word = copy.deepcopy(dobj)
        bad_word["en"] = bad_word["en"].replace("Business, product and technology statements come only from registered public sources", "We recommend buying the shares; business statements come from registered public sources")
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad_word, inp, ev, outputs)
        bad_cat = copy.deepcopy(dobj)
        bad_cat["zh"] = bad_cat["zh"].replace("## appendix 附录", "## appendix 附录\n催化剂包括新芯片发布 [EV-000001]。")
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad_cat, inp, ev, outputs)

    def test_structured_sections_are_composed_into_compliant_markdown(self):
        inp = self.inputs()
        cat = catalog_mod.load_catalog(inp)
        defaults = catalog_mod.default_selected_cids(cat)
        ev = catalog_mod.build_evidence_doc(cat, defaults)
        res = Researcher()
        plan = default_model_plan(inp, ev, cat)
        model = res.validate_model_plan(plan, inp, ev, cat)
        outputs = model["outputs"]
        zh = {k: [f"关于本节主题的演示性分析句子，仅基于已登记证据 [{('EV-000002' if k == 'business' else 'EV-000001')}]。"] for k in ("summary", "business", "industry", "financials", "risks")}
        en = {k: [f"A demo analytical sentence for this section, grounded only in registered evidence [{('EV-000002' if k == 'business' else 'EV-000001')}]."] for k in ("summary", "business", "industry", "financials", "risks")}
        drafted = res.validate_drafts({"zh": zh, "en": en}, inp, ev, outputs)
        z, e = drafted["zh"], drafted["en"]
        for token in ("## summary 摘要", "## business 商业模式与产品", "## industry 行业与竞争", "## financials 财务分析", "## valuation 估值与目标价", "## risks 风险与反方观点", "## appendix 附录"):
            self.assertIn(token, z)
        for token in ("{{FIG:FIG-TARGET-PRICE}}", inp.config["sections"]["valuation"]["target_price"]["label_zh"], inp.config["disclaimers"]["zh"], f"as_of={inp.as_of}", "来源：", "已知限制：", "目标价推导：", "显式情景输入", "敏感性网格：", "敏感性网格（", "{{FIG:FIG-WACC-BEAR}}", "{{FIG:FIG-FCF-BASE-Y1}}", "{{FIG:FIG-FCF-BASE-Y5}}", "{{FIG:FIG-SENS-WACC-LOW}}", "{{FIG:FIG-SENS-W2-G2}}"):
            self.assertIn(token, z)
        for token in ("## summary Summary", "## business Business & Products", "## valuation Valuation & Target Price", "{{FIG:FIG-TARGET-PRICE}}", inp.config["sections"]["valuation"]["target_price"]["label_en"], inp.config["disclaimers"]["en"], f"As of {inp.as_of}", "Sources:", "Known limitations:", "Target-price derivation:", "Explicit illustrative scenario inputs", "Sensitivity grid:", "Sensitivity grid (", "{{FIG:FIG-WACC-BEAR}}", "{{FIG:FIG-FCF-BASE-Y1}}", "{{FIG:FIG-SENS-G-LOW}}", "{{FIG:FIG-SENS-W2-G2}}"):
            self.assertIn(token, e)
        # shorthand figure ids are normalised to their registered FIG-* ids
        zh2 = {k: list(v) for k, v in zh.items()}
        zh2["business"] = [f"公司实现营业收入 {{{{FIG:REV-FY2025}}}} [{('EV-000001')}]。"]
        fixed = res.validate_drafts({"zh": zh2, "en": en}, inp, ev, outputs)
        self.assertIn("{{FIG:FIG-REV-FY2025}}", fixed["zh"])
        self.assertNotIn("{{FIG:REV-FY2025}}", fixed["zh"])
        zh2b = {k: list(v) for k, v in zh.items()}
        zh2b["business"] = [f"重复前缀 {{{{FIG:FIG:FIG-REV-FY2025}}}} 与 {{{{FIG:FIG:REV-FY2025}}}} [EV-000001]。"]
        fixed_b = res.validate_drafts({"zh": zh2b, "en": en}, inp, ev, outputs)
        self.assertEqual(
            fixed_b["zh"].count("{{FIG:FIG-REV-FY2025}}"),
            fixed["zh"].count("{{FIG:FIG-REV-FY2025}}") + 1,
        )
        self.assertIn("重复前缀 {{FIG:FIG-REV-FY2025}} 与 {{FIG:FIG-REV-FY2025}}", fixed_b["zh"])
        self.assertNotIn("{{FIG:FIG:FIG-", fixed_b["zh"])
        # unknown figure ids are NOT rewritten and are still rejected
        zh3 = {k: list(v) for k, v in zh.items()}
        zh3["business"] = ["未知数字 {{FIG:NOPE-9999}} [EV-000001]。"]
        with self.assertRaises(AgentOutputError):
            res.validate_drafts({"zh": zh3, "en": en}, inp, ev, outputs)
        # selecting all catalog entries also yields the implied market-cap-per-share figure and risk downside line
        all_cids = [c["cid"] for c in cat]
        ev_all = catalog_mod.build_evidence_doc(cat, all_cids)
        model_all = res.validate_model_plan(default_model_plan(inp, ev_all, cat), inp, ev_all, cat)
        fids_all = {f["figure_id"] for f in model_all["outputs"]["figures"]}
        self.assertIn("FIG-MKTCAP-PER-SHARE-2026-09-30", fids_all)
        self.assertIn("FIG-TP-VS-MKTCAP-GAP", fids_all)
        self.assertIn("FIG-BVPS-FY2025", fids_all)
        self.assertIn("FIG-BVPS-TO-TARGET-PCT", fids_all)
        wbear = next(f for f in model_all["outputs"]["figures"] if f["figure_id"] == "FIG-WEIGHT-BEAR")
        self.assertEqual(wbear["assumption_ids"], ["ASM-02"])
        drafted_all = res.validate_drafts({"zh": dict(zh), "en": dict(en)}, inp, ev_all, model_all["outputs"])
        for token in ("FIG-MKTCAP-PER-SHARE-2026-09-30", "FIG-MARKETCAP-2026-09-30", "FIG-TP-VS-MKTCAP-GAP", "FIG-BVPS-FY2025", "FIG-BVPS-TO-TARGET-PCT", "估值下行提示", "FIG-SENS-W2-G0", "现金流衔接说明", "净现金简化说明"):
            self.assertIn(token, drafted_all["zh"])
        for token in ("Valuation downside note", "FIG-MKTCAP-PER-SHARE-2026-09-30", "FIG-MARKETCAP-2026-09-30", "FIG-TP-VS-MKTCAP-GAP", "FIG-BVPS-FY2025", "FIG-BVPS-TO-TARGET-PCT", "Cash-flow bridge", "Net-cash simplification note"):
            self.assertIn(token, drafted_all["en"])

        # calendar dates (full or year-month / month-year) are tolerated; raw numeric literals are not
        tolerated = "公司于 2025年12月 上市，12月披露，预测期五年；2025-12-05、December 2025、2026Q1、2026H1、FY2025、均见ASM-01与ASM-02 [EV-000001]。"
        self.assertEqual(gates.find_raw_numbers(tolerated, inp.config, inp.as_of, "688795.SH"), [])
        raw_tokens = [h["token"] for h in gates.find_raw_numbers("预测期 5年，增长 12%，ASM-01 对应 [EV-000001]。", inp.config, inp.as_of, "688795.SH")]
        self.assertEqual(raw_tokens, ["5", "12%"])

        # sentences with raw numeric literals are dropped automatically; a section left empty fails
        zh_drop = {k: list(v) for k, v in zh.items()}
        zh_drop["industry"] = ["行业同比增长 12% [EV-000001]。", "行业需求受公开披露因素驱动 [EV-000001]。"]
        dropped = res.validate_drafts({"zh": zh_drop, "en": en}, inp, ev, outputs)
        self.assertNotIn("12%", dropped["zh"])
        self.assertIn("行业需求受公开披露因素驱动", dropped["zh"])
        zh_allnum = {k: list(v) for k, v in zh.items()}
        zh_allnum["industry"] = ["行业同比增长 12% [EV-000001]。"]
        with self.assertRaises(AgentOutputError):
            res.validate_drafts({"zh": zh_allnum, "en": en}, inp, ev, outputs)

        # missing content section in structured mode is rejected
        bad = {"zh": dict(zh), "en": dict(en)}
        bad["zh"].pop("risks")
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad, inp, ev, outputs)
        # unknown section key (e.g. catalysts) is rejected
        bad2 = {"zh": {**zh, "catalysts": ["事件 [EV-000001]。"]}, "en": dict(en)}
        with self.assertRaises(AgentOutputError):
            res.validate_drafts(bad2, inp, ev, outputs)

    def test_reviewer_validator(self):
        inp = self.inputs()
        # build a state binding manually
        state = {
            "run_id": "run-20261220-000000-abc123",
            "run_type": "update",
            "as_of": "2026-10-29",
            "round": 1,
            "candidate": {"candidate_id": "cand-01234567", "candidate_hash": "sha256:" + "a" * 64, "evidence_set_hash": "sha256:" + "b" * 64},
            "data_manifest_hash": "dm", "config_hash": "ch", "brief_hash": "bh",
        }
        rev = Reviewer()
        candidate = {"evidence": {"evidence_items": []}, "assumptions": {"assumptions": []}, "outputs": {"figures": [], "target_price": {}, "tables": []}, "drafts": {"zh": "## summary 摘要\n...", "en": "## summary Summary\n..."}}
        system, user, task = rev.review_request(inp, state, candidate)
        self.assertEqual(task, "reviewer_review")
        payload = json.loads(user)
        self.assertEqual(payload["run_id"], state["run_id"])
        self.assertEqual(payload["run_type"], "update")
        self.assertEqual(payload["as_of"], "2026-10-29")
        self.assertTrue(any("UPDATE run" in r and "2026-10-29" in r and "2026-09-30 cutoff" in r for r in payload["rules"]))
        state_init = dict(state, run_type="initiation", as_of="2026-09-30")
        _, user_init, _ = rev.review_request(inp, state_init, candidate)
        payload_init = json.loads(user_init)
        self.assertEqual(payload_init["run_type"], "initiation")
        self.assertEqual(payload_init["as_of"], "2026-09-30")
        self.assertTrue(any("INITIAL run" in r for r in payload_init["rules"]))
        mock = MockLLMClient()
        obj, _ = mock.complete_json(system, user, task=task)
        rev.validate_review(obj, inp, state)
        bad = copy.deepcopy(obj)
        bad["candidate_hash"] = "sha256:" + "0" * 64
        with self.assertRaises(AgentOutputError):
            rev.validate_review(bad, inp, state)
        bad2 = copy.deepcopy(obj)
        bad2["checked_scope"] = ["citation"]
        with self.assertRaises(AgentOutputError):
            rev.validate_review(bad2, inp, state)


class HookMock(MockLLMClient):
    def __init__(self, hook=None):
        super().__init__()
        self.hook = hook

    def complete_json(self, system, user, *, task="", max_tokens=2500, temperature=0.2, timeout=None):
        obj, usage = super().complete_json(system, user, task=task, max_tokens=max_tokens, temperature=temperature, timeout=timeout)
        if self.hook is not None:
            self.hook(task, self.calls[-1]["payload"])
        return obj, usage


class TestMockPipeline(AgentTestBase):
    def test_initial_run_mock_pipeline_end_to_end(self):
        mock = MockLLMClient()
        rid = self.ctrl.create_run(request_id="p3-mock-init")["run_id"]
        out = run_pipeline(self.ctrl, rid, llm=mock)
        self.assertEqual(out["state"], "AWAITING_APPROVAL", out.get("last_error"))
        self.assertEqual(out["round"], 1)
        self.assertEqual(out["clean_streak"], 1)
        self.assertEqual([c["task"] for c in mock.calls], REQUIRED_TASKS)
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "AWAITING_APPROVAL")
        self.assertIsNotNone(st["candidate"])
        for gid in ("G-EVD-01", "G-PIT-01", "G-CIT-01", "G-NUM-01", "G-NUM-02", "G-CMP-01", "G-RPT-01"):
            self.assertEqual(st["gate_results"][gid]["status"], "pass", gid)
        self.assertEqual(st["open_findings"], [])
        # work artifacts for round 1
        wdir = self.root / "runs" / rid / "work" / "round-01"
        for rel in ("plan.json", "evidence.json", "assumptions.json", "model/outputs.json", "draft.zh.md", "draft.en.md"):
            self.assertTrue((wdir / rel).is_file(), rel)
        self.assertTrue((wdir / "repair.json").is_file() is False)
        ev = json.loads((wdir / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ev["evidence_items"]), 30)
        outputs = json.loads((wdir / "model/outputs.json").read_text(encoding="utf-8"))
        self.assertEqual(outputs["as_of"], "2026-09-30")
        self.assertEqual(outputs["target_price"]["figure_id"], "FIG-TARGET-PRICE")
        self.assertIsNone(outputs["target_price"]["rating"])
        self.assertTrue(outputs["target_price"]["is_illustrative"])
        self.assertEqual(finance.verify_registry(outputs, policy=self.inputs().config["policy"], assumptions=outputs["assumptions"]), [])
        self.assertGreaterEqual(len(outputs["figures"]), 30)
        # preview endpoints / read helpers
        zh = self.ctrl.preview_html(rid, "zh")
        en = self.ctrl.preview_html(rid, "en")
        self.assertIn("证据锚定公司研究备忘录", zh)
        self.assertIn("Evidence-Anchored Company Research Memo", en)
        self.assertIn('data-figure-id="FIG-TARGET-PRICE"', zh)
        self.assertNotIn("{{FIG:", zh)
        self.assertEqual(self.ctrl.get_evidence_view(rid)["evidence_items"][0]["evidence_id"], "EV-000001")
        self.assertEqual(self.ctrl.get_model_view(rid)["target_price"]["figure_id"], "FIG-TARGET-PRICE")
        latest = self.ctrl.get_latest_review(rid)
        self.assertEqual(latest["review"]["verdict"], "clean")
        self.assertEqual(latest["review"]["run_id"], rid)
        # budgets: LLM calls recorded (5 mock calls) with usage
        self.assertGreaterEqual(st["budgets"]["llm_calls"], 5)
        self.assertGreaterEqual(st["budgets"]["total_tool_calls"], 0)
        # owner approves -> delivered + manifest passes
        done = self.ctrl.approve(rid, signed_by="Owner")
        self.assertEqual(done["state"], "DELIVERED")
        out_dir = self.root / "output" / rid
        man_path = out_dir / "delivery-manifest.json"
        sha_path = out_dir / "delivery-manifest.sha256"
        man = json.loads(man_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest_mod.check_manifest(man, out_dir, self.inputs().config, manifest_file=man_path, manifest_sha_file=sha_path), [])
        self.assertEqual(man["run"]["as_of"], "2026-09-30")
        self.assertEqual(man["evidence"]["count"], 30)
        self.assertEqual(man["model"]["rating"], None)
        self.assertIn("FIG-TARGET-PRICE", json.dumps(man))

    def test_update_run_mock_pipeline_end_to_end(self):
        parent = self.ctrl.create_run(request_id="p3-parent")["run_id"]
        run_mock_pipeline(self.ctrl, parent)
        self.ctrl.approve(parent, signed_by="Owner")
        upd = self.ctrl.create_run(request_type="update", parent_run_id=parent, request_id="p3-update")["run_id"]
        mock = MockLLMClient()
        out = run_pipeline(self.ctrl, upd, llm=mock)
        self.assertEqual(out["state"], "AWAITING_APPROVAL", out.get("last_error"))
        self.assertEqual(out["as_of"], "2026-10-29")
        st = self.ctrl.get_state(upd)
        wdir = self.root / "runs" / upd / "work" / "round-01"
        ev = json.loads((wdir / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ev["evidence_items"]), 40)
        sources = {it["source_id"] for it in ev["evidence_items"]}
        self.assertIn("SRC-Q3-2026-01", sources)
        outputs = json.loads((wdir / "model/outputs.json").read_text(encoding="utf-8"))
        self.assertEqual(outputs["as_of"], "2026-10-29")
        fids = {f["figure_id"] for f in outputs["figures"]}
        self.assertIn("FIG-REV-9M-2026", fids)
        self.assertIn("FIG-NETPROFIT-Q3-2026", fids)
        self.assertNotIn("2026-09-30", self.ctrl.preview_html(upd, "zh"))
        self.assertIn("2026-10-29", self.ctrl.preview_html(upd, "zh"))
        self.ctrl.approve(upd, signed_by="Owner")
        out_dir = self.root / "output" / upd
        man = json.loads((out_dir / "delivery-manifest.json").read_text(encoding="utf-8"))
        cfg = self.inputs(True).config
        self.assertEqual(manifest_mod.check_manifest(man, out_dir, cfg, manifest_file=out_dir / "delivery-manifest.json", manifest_sha_file=out_dir / "delivery-manifest.sha256"), [])
        self.assertEqual(man["run"]["request_type"], "update")
        self.assertEqual(man["run"]["parent_run_id"], parent)
        self.assertEqual(man["run"]["as_of"], "2026-10-29")
        self.assertEqual(man["evidence"]["count"], 40)
        self.assertIn("update_manifest_hash", man["inputs"])
        self.assertEqual([c["task"] for c in mock.calls], REQUIRED_TASKS)

    def test_retry_succeeds_when_first_evidence_selection_invalid(self):
        class FailOnceEvidence(HookMock):
            def __init__(self):
                super().__init__()
                self.failed = False

            def complete_json(self, system, user, *, task="", **kw):
                obj, usage = super().complete_json(system, user, task=task, **kw)
                if task == "researcher_evidence" and not self.failed:
                    self.failed = True
                    obj = {"selected": ["C-NOT-A-REAL-CID"], "gaps": []}
                return obj, usage

        rid = self.ctrl.create_run()["run_id"]
        mock = FailOnceEvidence()
        out = run_pipeline(self.ctrl, rid, llm=mock)
        self.assertEqual(out["state"], "AWAITING_APPROVAL", out.get("last_error"))
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["budgets"]["step_attempts"]["evidence"], 2)
        self.assertIn("evidence attempt failed", st.get("last_error") or "")
        self.assertEqual(sum(1 for c in mock.calls if c["task"] == "researcher_evidence"), 2)
        self.assertEqual(st["gate_results"]["G-EVD-01"]["status"], "pass")

    def test_llm_parse_error_is_retried_then_succeeds(self):
        class TimeoutThenOk(HookMock):
            def __init__(self):
                super().__init__()
                self.failed = False

            def complete_json(self, system, user, *, task="", **kw):
                if task == "researcher_model" and not self.failed:
                    self.failed = True
                    raise LLMParseError("response content is not a JSON object")
                return super().complete_json(system, user, task=task, **kw)

        rid = self.ctrl.create_run()["run_id"]
        out = run_pipeline(self.ctrl, rid, llm=TimeoutThenOk())
        self.assertEqual(out["state"], "AWAITING_APPROVAL", out.get("last_error"))
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["budgets"]["step_attempts"]["model"], 2)
        self.assertIn("LLMParseError", st.get("last_error") or "")

    def test_invalid_drafts_exhaust_attempts_and_never_deliver(self):
        class BadDraft(HookMock):
            def complete_json(self, system, user, *, task="", **kw):
                obj, usage = super().complete_json(system, user, task=task, **kw)
                if task == "researcher_draft":
                    obj = {"zh": "# 标题\n\n## summary 摘要\n这里没有任何引用。", "en": "# Title\n\n## summary Summary\nNo citation here."}
                return obj, usage

        rid = self.ctrl.create_run()["run_id"]
        out = run_pipeline(self.ctrl, rid, llm=BadDraft())
        self.assertEqual(out["state"], "EXHAUSTED")
        self.assertEqual(out["outcome"], "EXHAUSTED_BUDGET")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["budgets"]["step_attempts"]["draft"], 2)
        self.assertIn("attempts_exhausted:draft", st.get("last_error") or "")
        self.assertFalse((self.root / "output" / rid).exists())

    def test_pause_at_safe_boundary_then_resume_continues_pipeline(self):
        rid = self.ctrl.create_run()["run_id"]
        state_holder = {"rid": rid}

        def hook(task, payload):
            if task == "researcher_model":
                self.ctrl.request_pause(state_holder["rid"])

        paused_mock = HookMock(hook)
        out = run_pipeline(self.ctrl, rid, llm=paused_mock)
        self.assertEqual(out["state"], "PAUSED")
        self.assertEqual(out["resume_state"], "GENERATING")
        st = self.ctrl.get_state(rid)
        self.assertEqual(st["state"], "PAUSED")
        self.assertEqual(st["next_step"], "draft")
        self.assertEqual([e for e in self.ctrl.store.read_trace(rid) if e.get("event") == "error_recorded"], [])
        wdir = self.root / "runs" / rid / "work" / "round-01"
        self.assertTrue((wdir / "model" / "outputs.json").is_file())
        self.assertFalse((wdir / "draft.zh.md").is_file())
        self.assertEqual([c["task"] for c in paused_mock.calls], ["orchestrator_plan", "researcher_evidence", "researcher_model"])
        # resume reconciles and a fresh pipeline continues from the draft step
        resumed = self.ctrl.resume(rid)
        self.assertEqual(resumed["state"], "GENERATING")
        mock2 = MockLLMClient()
        out2 = run_pipeline(self.ctrl, rid, llm=mock2)
        self.assertEqual(out2["state"], "AWAITING_APPROVAL", out2.get("last_error"))
        self.assertEqual([c["task"] for c in mock2.calls], ["researcher_draft", "reviewer_review"])
        self.assertEqual(out2["round"], 1)
        self.assertEqual(self.ctrl.get_state(rid)["budgets"]["step_attempts"]["draft"], 1)

    def test_missing_llm_config_does_not_deliver(self):
        # temp root has no .env; run_pipeline without injected llm must fail safely (never hang / never leak)
        rid = self.ctrl.create_run()["run_id"]
        out = run_pipeline(self.ctrl, rid)
        self.assertEqual(out["state"], "EXHAUSTED")
        self.assertFalse((self.root / "output" / rid).exists())
        st = self.ctrl.get_state(rid)
        self.assertTrue(st.get("last_error"))


if __name__ == "__main__":
    unittest.main()
