"""P2 unit tests: state machine, budget ledger, artifacts, store/trace."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core import artifacts, budget, state as state_mod
from app.core.errors import ConflictError, StateTransitionError
from app.core.store import RunStore
from tests.p2_fixtures import FakeClock


def make_state(**over):
    now = 1_797_724_800.0
    kwargs = dict(
        run_id="run-20261220-000000-abc123",
        request_id="req-1",
        run_type="initiation",
        as_of="2026-09-30",
        brief_hash="b",
        config_hash="c",
        data_manifest_hash="d",
        limits=budget.DEFAULT_LIMITS,
        now_ts=now,
    )
    kwargs.update(over)
    return state_mod.new_state(**kwargs)


class TestStateMachine(unittest.TestCase):
    def test_initial_state(self):
        st = make_state()
        self.assertEqual(st["state"], "READY")
        self.assertEqual(st["state_revision"], 0)
        self.assertEqual(st["round"], 0)
        self.assertEqual(st["clean_streak"], 0)
        self.assertIsNone(st["candidate"])
        self.assertEqual(st["owner_signoff"]["status"], "pending")
        self.assertEqual(st["budgets"]["limits"]["max_rounds"], 3)

    def test_valid_path_increments_revision(self):
        st = make_state()
        now = "2026-12-20T00:00:01+00:00"
        for target in ("GENERATING", "REVIEWING", "AWAITING_APPROVAL", "DELIVERED"):
            state_mod.transition(st, target, now_iso=now)
        self.assertEqual(st["state"], "DELIVERED")
        self.assertEqual(st["state_revision"], 4)
        self.assertEqual(st["updated_at"], now)

    def test_illegal_transitions(self):
        pairs = [
            ("READY", "DELIVERED"),
            ("READY", "REVIEWING"),
            ("READY", "AWAITING_APPROVAL"),
            ("GENERATING", "DELIVERED"),
            ("GENERATING", "AWAITING_APPROVAL"),
            ("REVIEWING", "DELIVERED"),
            ("AWAITING_APPROVAL", "REVIEWING"),
            ("DELIVERED", "GENERATING"),
            ("EXHAUSTED", "GENERATING"),
            ("CANCELLED", "READY"),
        ]
        for current, target in pairs:
            st = make_state()
            st["state"] = current
            with self.subTest(current=current, target=target):
                with self.assertRaises(StateTransitionError):
                    state_mod.transition(st, target, now_iso="2026-12-20T00:00:01+00:00")

    def test_terminal_states_have_no_outgoing(self):
        for terminal in ("DELIVERED", "EXHAUSTED", "CANCELLED"):
            self.assertEqual(set(state_mod.ALLOWED_TRANSITIONS[terminal]), set())
            for target in state_mod.STATES:
                st = make_state()
                st["state"] = terminal
                with self.assertRaises(StateTransitionError):
                    state_mod.transition(st, target, now_iso="2026-12-20T00:00:01+00:00")

    def test_unknown_state_or_target(self):
        st = make_state()
        with self.assertRaises(StateTransitionError):
            state_mod.transition(st, "BOGUS", now_iso="x")
        st["state"] = "BOGUS"
        with self.assertRaises(StateTransitionError):
            state_mod.transition(st, "GENERATING", now_iso="x")

    def test_expected_revision_guard(self):
        st = make_state()
        state_mod.transition(st, "GENERATING", now_iso="t1")
        with self.assertRaises(StateTransitionError):
            state_mod.transition(st, "REVIEWING", now_iso="t2", expected_revision=0)
        state_mod.transition(st, "REVIEWING", now_iso="t2", expected_revision=1)
        self.assertEqual(st["state_revision"], 2)

    def test_paused_requires_resume_state_and_only_resumes_to_it(self):
        st = make_state()
        state_mod.transition(st, "GENERATING", now_iso="t1")
        with self.assertRaises(StateTransitionError):
            state_mod.transition(st, "PAUSED", now_iso="t2")  # no resume_state set
        st["resume_state"] = "GENERATING"
        state_mod.transition(st, "PAUSED", now_iso="t2")
        with self.assertRaises(StateTransitionError):
            state_mod.transition(st, "REVIEWING", now_iso="t3")
        state_mod.transition(st, "CANCELLED", now_iso="t3")  # cancel always allowed while paused
        st2 = make_state()
        state_mod.transition(st2, "GENERATING", now_iso="t1")
        st2["resume_state"] = "GENERATING"
        state_mod.transition(st2, "PAUSED", now_iso="t2")
        state_mod.transition(st2, "GENERATING", now_iso="t3")
        self.assertEqual(st2["state"], "GENERATING")


class TestBudget(unittest.TestCase):
    def test_normalize_limits(self):
        lim = budget.normalize_limits({"max_rounds": 3, "llm_timeout_seconds": 90, "limit_check": "step_boundary"})
        self.assertEqual(lim["max_rounds"], 3)
        self.assertEqual(lim["max_total_active_seconds"], 900)
        with self.assertRaises(ValueError):
            budget.normalize_limits({"limit_check": "realtime"})
        with self.assertRaises(ValueError):
            budget.normalize_limits({"max_rounds": 0})

    def test_active_time_accumulates_and_stops_during_pause(self):
        clock = FakeClock(1000.0)
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=clock())
        self.assertEqual(budget.check_boundary(ledger, clock()), [])
        clock.advance(100)
        budget.stop_active(ledger, clock())
        self.assertAlmostEqual(ledger["active_seconds"], 100.0)
        self.assertIsNone(ledger["active_since"])
        clock.advance(5000)  # paused time must not accrue
        budget.start_active(ledger, clock())
        clock.advance(10)
        self.assertEqual(budget.check_boundary(ledger, clock()), [])
        self.assertAlmostEqual(ledger["active_seconds"], 110.0, places=3)

    def test_active_time_limit_exhausts_at_boundary(self):
        clock = FakeClock(0.0)
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=0.0)
        clock.advance(900.0)
        self.assertEqual(budget.check_boundary(ledger, clock()), [])  # exactly at limit allowed
        clock.advance(0.01)
        viol = budget.check_boundary(ledger, clock())
        self.assertTrue(any(v.startswith("active_seconds_exceeded:") for v in viol), viol)

    def test_round_limits_and_reset(self):
        clock = FakeClock(0.0)
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=0.0)
        for rnd in (1, 2, 3):
            self.assertEqual(budget.check_boundary(ledger, clock(), next_round=rnd), [])
            budget.start_round(ledger, rnd)
        self.assertEqual(ledger["rounds_started"], 3)
        viol = budget.check_boundary(ledger, clock(), next_round=4)
        self.assertTrue(any(v.startswith("rounds_exhausted:") for v in viol), viol)

    def test_attempts_per_step_limit_and_per_round_reset(self):
        clock = FakeClock(0.0)
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=0.0)
        budget.start_round(ledger, 1)
        self.assertEqual(budget.check_boundary(ledger, clock(), next_step="evidence"), [])
        budget.record_attempt(ledger, "evidence")
        self.assertEqual(budget.check_boundary(ledger, clock(), next_step="evidence"), [])
        budget.record_attempt(ledger, "evidence")
        viol = budget.check_boundary(ledger, clock(), next_step="evidence")
        self.assertTrue(any(v.startswith("attempts_exhausted:evidence:") for v in viol), viol)
        # other steps unaffected
        self.assertEqual(budget.check_boundary(ledger, clock(), next_step="model"), [])
        # new round resets attempts and tool calls
        budget.record_tool_call(ledger, "t", 26)
        self.assertTrue(budget.check_boundary(ledger, clock()))
        budget.start_round(ledger, 2)
        self.assertEqual(ledger["step_attempts"], {})
        self.assertEqual(ledger["tool_calls_current_round"], 0)
        self.assertEqual(budget.check_boundary(ledger, clock(), next_step="evidence"), [])

    def test_tool_call_limit(self):
        clock = FakeClock(0.0)
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=0.0)
        budget.start_round(ledger, 1)
        for i in range(25):
            budget.record_tool_call(ledger, "tool")
            self.assertEqual(budget.check_boundary(ledger, clock()), [], f"call {i + 1} should be allowed")
        budget.record_tool_call(ledger, "tool")  # 26th
        viol = budget.check_boundary(ledger, clock())
        self.assertTrue(any(v.startswith("tool_calls_exceeded:26>25") for v in viol), viol)
        self.assertEqual(ledger["total_tool_calls"], 26)

    def test_llm_call_records_and_snapshot(self):
        ledger = budget.init_ledger(budget.DEFAULT_LIMITS, active_since=0.0)
        budget.record_llm_call(ledger, 1.25, {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.01, "allowance": "x", "secret": "ignore"})
        self.assertEqual(ledger["llm_calls"], 1)
        self.assertAlmostEqual(ledger["llm_seconds"], 1.25)
        snap = budget.snapshot(ledger)
        self.assertEqual(snap["llm_calls"], 1)
        self.assertNotIn("active_since", snap)
        self.assertNotIn("usage", snap)
        self.assertEqual(snap["limits"]["max_rounds"], 3)


class TestArtifacts(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-art-")
        self.run_dir = Path(self._td.name) / "run-test"
        for sub in ("work/round-01/model", "work/round-02/model"):
            (self.run_dir / sub).mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self._td.cleanup()

    def write_files(self, round_no=1, extra="v1"):
        base = self.run_dir / "work" / f"round-{round_no:02d}"
        (base / "model").mkdir(parents=True, exist_ok=True)
        (base / "evidence.json").write_text('{"evidence_items": []}', encoding="utf-8")
        (base / "assumptions.json").write_text('{"assumptions": []}', encoding="utf-8")
        (base / "model" / "outputs.json").write_text('{"figures": []}', encoding="utf-8")
        (base / "draft.zh.md").write_text("中文 " + extra, encoding="utf-8")
        (base / "draft.en.md").write_text("English " + extra, encoding="utf-8")

    def test_atomic_write_json_and_canonical(self):
        p = self.run_dir / "x" / "a.json"
        artifacts.atomic_write_json(p, {"b": 1, "a": "中"})
        self.assertEqual(artifacts.read_json(p), {"a": "中", "b": 1})
        self.assertEqual(artifacts.canonical_json({"b": 1, "a": 2}), '{"a":2,"b":1}')
        self.assertEqual(len(artifacts.sha256_hex(b"abc")), 64)
        self.assertEqual(artifacts.sha256_bytes(b"abc"), "sha256:" + artifacts.sha256_hex(b"abc"))

    def test_freeze_candidate_deterministic_and_reused(self):
        self.write_files(1)
        meta1 = artifacts.freeze_candidate(self.run_dir, 1, frozen_at="2026-12-20T00:00:00+00:00")
        self.assertRegex(meta1["candidate_id"], r"^cand-[0-9a-f]{8}$")
        self.assertRegex(meta1["candidate_hash"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual(meta1["candidate_id"], "cand-" + meta1["hash_hex"][:8])
        self.assertEqual(sorted(f["path"] for f in meta1["files"]), sorted(artifacts.REQUIRED_CANDIDATE_FILES))
        dest = artifacts.candidate_frozen_dir(self.run_dir, meta1["candidate_id"])
        self.assertEqual((dest / "draft.zh.md").read_text(encoding="utf-8"), "中文 v1")
        meta2 = artifacts.freeze_candidate(self.run_dir, 1, frozen_at="later")
        self.assertEqual(meta1, meta2)  # identical content -> same frozen candidate reused
        self.assertEqual(artifacts.verify_frozen_candidate(self.run_dir, meta1), [])

    def test_candidate_hash_changes_with_content(self):
        self.write_files(1, "v1")
        m1 = artifacts.freeze_candidate(self.run_dir, 1)
        self.write_files(2, "v2")
        m2 = artifacts.freeze_candidate(self.run_dir, 2)
        self.assertNotEqual(m1["candidate_hash"], m2["candidate_hash"])
        self.assertNotEqual(m1["candidate_id"], m2["candidate_id"])

    def test_freeze_missing_file_raises(self):
        self.write_files(1)
        (self.run_dir / "work" / "round-01" / "draft.en.md").unlink()
        with self.assertRaises(FileNotFoundError) as cm:
            artifacts.freeze_candidate(self.run_dir, 1)
        self.assertIn("draft.en.md", str(cm.exception))

    def test_tampered_frozen_file_detected(self):
        self.write_files(1)
        meta = artifacts.freeze_candidate(self.run_dir, 1)
        dest = artifacts.candidate_frozen_dir(self.run_dir, meta["candidate_id"])
        (dest / "model" / "outputs.json").write_text('{"figures": [1]}', encoding="utf-8")
        issues = artifacts.verify_frozen_candidate(self.run_dir, meta)
        self.assertTrue(any("outputs.json" in i for i in issues), issues)


class TestStore(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ianal-store-")
        self.root = Path(self._td.name)
        self.store = RunStore(self.root)

    def tearDown(self):
        self._td.cleanup()

    def test_state_backup_and_trace_chain(self):
        st = make_state(run_id="run-20261220-000000-abc123")
        self.store.init_run(st)
        self.assertEqual(self.store.load_state(st["run_id"])["state"], "READY")
        self.store.append_trace(st["run_id"], "created", {"a": 1}, ts="2026-12-20T00:00:00+00:00")
        st["state_revision"] = 1
        st["state"] = "GENERATING"
        self.store.save_state(st["run_id"], st)
        # backup holds the previous revision
        bak = self.store.load_state_backup(st["run_id"])
        self.assertEqual(bak["state"], "READY")
        self.assertEqual(bak["state_revision"], 0)
        e2 = self.store.append_trace(st["run_id"], "next", {}, ts="2026-12-20T00:00:01+00:00")
        entries = self.store.read_trace(st["run_id"])
        self.assertEqual([e["seq"] for e in entries], [1, 2])
        self.assertEqual(entries[1]["prev_hash"], entries[0]["hash"])
        self.assertEqual(e2["prev_hash"], entries[0]["hash"])
        # tamper a trace line -> corruption detected
        p = self.store.trace_path(st["run_id"])
        p.write_text(p.read_text(encoding="utf-8").replace('"created"', '"tampered"'), encoding="utf-8")
        with self.assertRaises(ConflictError):
            self.store.read_trace(st["run_id"])

    def test_invalid_run_id_rejected(self):
        for bad in ("../x", "run-x", "run-20261220-000000-abc123/../x", ""):
            with self.assertRaises(Exception):
                self.store.run_dir(bad)

    def test_trigger_index_and_feedback(self):
        rid = "run-20261220-000000-abc123"
        self.store.init_run(make_state(run_id=rid))
        self.store.register_trigger("k" * 64, rid)
        self.assertEqual(self.store.get_run_by_trigger("k" * 64), rid)
        self.assertIsNone(self.store.get_run_by_trigger("other"))
        rec = self.store.append_feedback({"feedback_id": "FB-1", "text": "hi", "enabled": False})
        self.assertEqual(rec["feedback_id"], "FB-1")
        doc = self.store.load_feedback()
        self.assertFalse(doc["enabled"])
        self.assertFalse(doc["injection"])
        self.assertEqual(len(doc["records"]), 1)

    def test_quarantine_filename_is_sanitized(self):
        rid = "run-20261220-000000-abc123"
        self.store.init_run(make_state(run_id=rid))
        p = self.store.write_quarantine(rid, "../../evil.json", {"x": 1})
        self.assertEqual(p.parent, self.store.run_dir(rid) / "quarantine")
        self.assertTrue(p.is_file())


if __name__ == "__main__":
    unittest.main()
