"""P3 agent pipeline: Orchestrator + Researcher (evidence→model→draft) + Reviewer.

The pipeline never touches state files directly: every step goes through the
Controller's guarded API (``begin_step`` / ``write_work_file`` /
``freeze_candidate`` / ``submit_review`` / ``checkpoint``).  LLM failures or
invalid outputs consume a step attempt (max 2 per step per round, enforced by
the Controller budget); exhausted attempts end the run as ``EXHAUSTED``.

Run it via the API (``create_app(pipeline=run_pipeline)``) or the mock dry-run::

    run_pipeline(controller, run_id, llm=MockLLMClient())
"""

from __future__ import annotations

import json
from pathlib import Path

from app.core import artifacts, gates
from app.core import inputs as inputs_mod
from app.core.artifacts import read_json
from app.core.errors import BudgetExhausted, GateRejected, IAnalError, StateTransitionError

from . import catalog as catalog_mod
from .common import AgentOutputError
from .llm_client import LLMClient, LLMConfigError, LLMError
from .mock_llm import MockLLMClient
from .orchestrator import Orchestrator
from .researcher import Researcher
from .reviewer import Reviewer


TASK_MAX_TOKENS = {
    "orchestrator_plan": 2500,
    "orchestrator_repair": 3000,
    "researcher_evidence": 3000,
    "researcher_model": 3500,
    "researcher_draft": 12000,
    "reviewer_review": 8000,
}


class StepAttemptError(Exception):
    """A single step attempt failed in a retryable way."""


class ResearchPipeline:
    def __init__(self, controller, *, llm=None):
        self.controller = controller
        self.root = Path(controller.root)
        self._llm = llm
        self.orchestrator = Orchestrator()
        self.researcher = Researcher()
        self.reviewer = Reviewer()

    # ------------------------------------------------------------------ plumbing
    def _get_llm(self, run_id: str):
        if self._llm is None:
            self._llm = LLMClient.from_env(self.root, session_id=run_id)
        return self._llm

    def _safe_error(self, run_id: str, message: str, *, fatal: bool = False) -> None:
        try:
            self.controller.record_error(run_id, str(message)[:300], fatal=fatal)
        except Exception:
            pass

    def _record_llm_quiet(self, run_id: str, elapsed: float, usage: dict | None) -> None:
        try:
            self.controller.record_llm_call(run_id, max(0.0, float(elapsed)), usage or {})
        except Exception:
            pass

    def _invoke_llm(self, run_id: str, system: str, user: str, task: str):
        llm = self._get_llm(run_id)
        started = self.controller.clock()
        try:
            obj, usage = llm.complete_json(
                system, user, task=task, max_tokens=TASK_MAX_TOKENS.get(task, 2500)
            )
        except LLMError as exc:
            self._record_llm_quiet(run_id, self.controller.clock() - started, getattr(exc, "usage", None))
            raise
        self._record_llm_quiet(run_id, self.controller.clock() - started, usage)
        return obj

    def _run_step(self, run_id: str, step: str, *, make_request, validate, persist, next_step: str | None):
        """Dispatch one LLM step with retry inside the Controller attempt budget."""

        while True:
            try:
                summary = self.controller.begin_step(run_id, step)
            except BudgetExhausted:
                return "exhausted", None
            if summary.get("state") == "PAUSED":
                return "paused", None
            try:
                system, user, task = make_request()
                obj = self._invoke_llm(run_id, system, user, task)
                value = validate(obj)
                persisted = persist(value)
                summary = self.controller.checkpoint(run_id, next_step=next_step)
                if isinstance(summary, dict) and summary.get("state") == "PAUSED":
                    return "paused", None
                return "ok", persisted if persisted is not None else value
            except (AgentOutputError, StepAttemptError, LLMError) as exc:
                detail = f"{type(exc).__name__}: {exc}" if isinstance(exc, LLMError) else str(exc)
                self._safe_error(run_id, f"{step} attempt failed: {detail}", fatal=False)
                continue
            except StateTransitionError:
                return "stopped", None

    # --------------------------------------------------------------------- run
    def run(self, run_id: str) -> dict:
        c = self.controller
        try:
            state = c.get_state(run_id)
            if state["state"] == "READY":
                c.start_round(run_id)
            while True:
                state = c.get_state(run_id)
                st = state["state"]
                if st in {"AWAITING_APPROVAL", "DELIVERED", "EXHAUSTED", "CANCELLED", "PAUSED"}:
                    break
                inputs = inputs_mod.load_subject_inputs(self.root, for_update=(state.get("run_type") == "update"))
                if st == "GENERATING":
                    self._generation_round(run_id, inputs)
                elif st == "REVIEWING":
                    self._review_round(run_id, inputs)
                else:
                    break
        except BudgetExhausted as exc:
            self._safe_error(run_id, "budget exhausted: " + "; ".join(exc.violations)[:200], fatal=False)
        except LLMConfigError as exc:
            self._safe_error(run_id, f"LLMConfigError: {exc}", fatal=True)
        except GateRejected as exc:
            self._safe_error(run_id, f"GateRejected: {getattr(exc, 'message', str(exc))}", fatal=False)
        except StateTransitionError as exc:
            self._safe_error(run_id, f"StateTransitionError: {exc}", fatal=False)
        except Exception as exc:  # noqa: BLE001 - never leave a run silently stuck
            self._safe_error(run_id, f"{type(exc).__name__}: {exc}", fatal=True)
        try:
            return c.get_summary(run_id)
        except Exception:
            return {"run_id": run_id, "state": "UNREADABLE"}

    # ------------------------------------------------------------- generation
    def _generation_round(self, run_id: str, inputs) -> None:
        c = self.controller
        state = c.get_state(run_id)
        round_no = int(state["round"] or 1)
        rdir = c.store.run_dir(run_id)
        work_dir = artifacts.candidate_work_dir(rdir, round_no)
        catalog = catalog_mod.load_catalog(inputs)

        # 1) Orchestrator: plan (first round) or repair instructions (repair rounds)
        repair_mode = bool(state.get("repair_packet")) and round_no > 1
        orch_file = "repair.json" if repair_mode else "plan.json"
        if not (work_dir / orch_file).is_file():
            def make_orch():
                st = c.get_state(run_id)
                if repair_mode:
                    findings = list(st.get("repair_packet") or []) or list(st.get("open_findings") or [])
                    return self.orchestrator.repair_request(inputs, st, findings)
                return self.orchestrator.plan_request(inputs, st)

            def val_orch(obj):
                st = c.get_state(run_id)
                if repair_mode:
                    return self.orchestrator.validate_repair(obj, inputs, st)
                return self.orchestrator.validate_plan(obj, inputs, st)

            status, _ = self._run_step(
                run_id, "orchestrator",
                make_request=make_orch, validate=val_orch,
                persist=lambda obj: c.write_work_file(run_id, round_no, orch_file, obj),
                next_step="evidence",
            )
            if status != "ok":
                return

        # 2) Researcher evidence: select catalogue cids; exact quotes resolved deterministically
        defaults = catalog_mod.default_selected_cids(catalog)
        if not (work_dir / "evidence.json").is_file():
            def make_ev():
                return self.researcher.evidence_request(inputs, c.get_state(run_id), catalog, defaults)

            def val_ev(obj):
                return self.researcher.validate_evidence_selection(obj, inputs, catalog, defaults)

            def persist_ev(sel):
                ev = catalog_mod.build_evidence_doc(catalog, sel["selected"], gaps=sel.get("gaps"))
                probe = {"assumptions": [{"assumption_id": "ASM-01", "text": "probe", "basis": "EV-000001", "is_estimate": True}]}
                g1 = gates.gate_evidence(inputs, ev)
                g2 = gates.gate_pit(inputs, ev, probe)
                problems = []
                if g1["status"] != "pass":
                    problems += [f"{f.get('code')}: {str(f.get('observation', ''))[:100]}" for f in g1["findings"][:4]]
                if g2["status"] != "pass":
                    problems += [f"{f.get('code')}: {str(f.get('observation', ''))[:100]}" for f in g2["findings"][:4]]
                if problems:
                    raise AgentOutputError("evidence gate would fail: " + "; ".join(problems))
                c.write_work_file(run_id, round_no, "evidence.json", ev)
                return ev

            status, _ = self._run_step(run_id, "evidence", make_request=make_ev, validate=val_ev, persist=persist_ev, next_step="model")
            if status != "ok":
                return
        evidence_doc = read_json(work_dir / "evidence.json")

        # 3) Researcher model: LLM proposes explicit assumptions; finance tool computes every figure
        if not ((work_dir / "assumptions.json").is_file() and (work_dir / "model" / "outputs.json").is_file()):
            def make_model():
                return self.researcher.model_request(inputs, c.get_state(run_id), evidence_doc, catalog)

            def val_model(obj):
                return self.researcher.validate_model_plan(obj, inputs, evidence_doc, catalog)

            def persist_model(model_val):
                c.write_work_file(run_id, round_no, "assumptions.json", model_val["assumptions_doc"])
                c.write_work_file(run_id, round_no, "model/outputs.json", model_val["outputs"])
                return model_val

            status, _ = self._run_step(run_id, "model", make_request=make_model, validate=val_model, persist=persist_model, next_step="draft")
            if status != "ok":
                return
        assumptions_doc = read_json(work_dir / "assumptions.json")
        outputs = read_json(work_dir / "model" / "outputs.json")

        # 4) Researcher draft: bilingual Markdown, strictly validated before acceptance
        if not ((work_dir / "draft.zh.md").is_file() and (work_dir / "draft.en.md").is_file()):
            previous_errors: list[str] = []

            def make_draft():
                return self.researcher.draft_request(inputs, c.get_state(run_id), evidence_doc, assumptions_doc, outputs, previous_errors=previous_errors)

            def val_draft(obj):
                try:
                    return self.researcher.validate_drafts(obj, inputs, evidence_doc, outputs)
                except AgentOutputError as exc:
                    previous_errors.append(str(exc)[:400])
                    del previous_errors[:-4]
                    raise

            def persist_draft(dr):
                c.write_work_file(run_id, round_no, "draft.zh.md", dr["zh"])
                c.write_work_file(run_id, round_no, "draft.en.md", dr["en"])
                return dr

            status, _ = self._run_step(run_id, "draft", make_request=make_draft, validate=val_draft, persist=persist_draft, next_step="freeze")
            if status != "ok":
                return

        # 5) Freeze candidate snapshot + deterministic gates (Controller transitions to REVIEWING or next round / EXHAUSTED)
        try:
            c.freeze_candidate(run_id)
        except BudgetExhausted:
            return
        except GateRejected as exc:
            self._safe_error(run_id, f"candidate freeze rejected: {getattr(exc, 'message', str(exc))}", fatal=True)
            return

    # ----------------------------------------------------------------- review
    def _review_round(self, run_id: str, inputs) -> None:
        c = self.controller
        state = c.get_state(run_id)
        cand = state.get("candidate")
        if not isinstance(cand, dict) or not cand.get("candidate_id"):
            raise StateTransitionError("no frozen candidate for review")
        cdir = artifacts.candidate_frozen_dir(c.store.run_dir(run_id), cand["candidate_id"])
        candidate = {
            "evidence": read_json(cdir / "evidence.json"),
            "assumptions": read_json(cdir / "assumptions.json"),
            "outputs": read_json(cdir / "model" / "outputs.json"),
            "drafts": {
                "zh": (cdir / "draft.zh.md").read_text(encoding="utf-8"),
                "en": (cdir / "draft.en.md").read_text(encoding="utf-8"),
            },
        }

        def make_rev():
            return self.reviewer.review_request(inputs, c.get_state(run_id), candidate)

        def val_rev(obj):
            return self.reviewer.validate_review(obj, inputs, c.get_state(run_id))

        def persist_rev(review_obj):
            res = c.submit_review(run_id, review_obj)
            if res.get("status") in {"quarantined", "missing_report"}:
                raise StepAttemptError(f"review was rejected: {res.get('status')}")
            return res

        self._run_step(run_id, "reviewer", make_request=make_rev, validate=val_rev, persist=persist_rev, next_step=None)


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


def run_pipeline(controller, run_id: str, *, llm=None) -> dict:
    """Default pipeline entry point (real Opencode Go LLM unless ``llm`` injected)."""

    return ResearchPipeline(controller, llm=llm).run(run_id)


def run_mock_pipeline(controller, run_id: str) -> dict:
    """Deterministic P3 dry-run pipeline (MockLLMClient, no network)."""

    return run_pipeline(controller, run_id, llm=MockLLMClient())
