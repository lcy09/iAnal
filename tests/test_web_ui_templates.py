"""Template-level tests for the P3 bilingual Web UI (Jinja2 + vanilla JS/CSS).

Pure template rendering tests: no FastAPI app, no browser, no network, no
``runs/`` or ``output/`` access. Static asset checks are token-based.
Run from the project root::

    python -X utf8 -m unittest tests.test_web_ui_templates -v
"""

from __future__ import annotations

import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = REPO_ROOT / "app" / "templates"
STATIC_DIR = REPO_ROOT / "app" / "static"

TEMPLATE_NAMES = ("base.html", "index.html", "run.html", "about.html", "recorded.html", "recorded_detail.html")


def make_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(),
    )


def render(template: str, **context: object) -> str:
    return make_env().get_template(template).render(**context)


def make_run(**overrides: object) -> dict:
    run: dict = {
        "run_id": "run-20261220-init001",
        "request_type": "initiation",
        "run_type": "initiation",
        "parent_run_id": None,
        "mode": "LIVE",
        "state": "AWAITING_APPROVAL",
        "status": "AWAITING_APPROVAL",
        "round": 2,
        "state_revision": 7,
        "current_step": "reviewer",
        "substep": "",
        "as_of": "2026-09-30",
        "candidate": {
            "candidate_id": "cand-1a2b3c4d",
            "candidate_hash": "a" * 64,
            "round": 2,
            "evidence_set_hash": "e" * 64,
            "created_at": "2026-12-20T10:00:00Z",
        },
        "clean_streak": 1,
        "pause_requested": False,
        "resume_state": None,
        "budgets": {
            "limits": {
                "max_rounds": 3,
                "max_attempts_per_step": 2,
                "llm_timeout_seconds": 90,
                "max_tool_calls_per_round": 25,
                "max_total_active_seconds": 900,
                "limit_check": "step_boundary",
            },
            "round": 2,
            "rounds_started": 2,
            "tool_calls_current_round": 4,
            "total_tool_calls": 9,
            "llm_calls": 6,
            "llm_seconds": 12.5,
            "active_seconds": 44.2,
            "step_attempts": {},
        },
        "findings_summary": {"open_count": 0, "blocking_open": 0, "by_severity": {}, "known_limitations": 2},
        "open_findings": [],
        "known_limitations": ["minor note"],
        "gate_results": {"G-CIT-01": {"status": "PASS", "finding_count": 0, "checked_at": "2026-12-20T10:00:00Z"}},
        "review_count": 1,
        "owner_signoff": None,
        "outcome": None,
        "last_error": None,
        "update": None,
        "created_at": "2026-12-20T09:59:00Z",
        "updated_at": "2026-12-20T10:00:00Z",
    }
    run.update(overrides)
    return run


def make_run_summary(run_id: str, **overrides: object) -> dict:
    summary = {
        "run_id": run_id,
        "run_type": "initiation",
        "request_type": "initiation",
        "parent_run_id": None,
        "mode": "LIVE",
        "state": "DELIVERED",
        "status": "DELIVERED",
        "round": 2,
        "as_of": "2026-09-30",
        "created_at": "2026-12-20T09:59:00Z",
    }
    summary.update(overrides)
    return summary


class TemplateTestBase(unittest.TestCase):
    maxDiff = None

    def assertNoUnrenderedJinja(self, html: str, *, allow_fig_literal: bool = False) -> None:
        self.assertNotIn("{%", html)
        if not allow_fig_literal:
            self.assertNotIn("{{", html)


class BaseAndIndexTests(TemplateTestBase):
    def test_template_files_exist(self) -> None:
        for name in TEMPLATE_NAMES:
            self.assertTrue((TEMPLATES_DIR / name).is_file(), f"missing template {name}")

    def test_base_blocks_and_shared_chrome(self) -> None:
        raw_base = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
        for block in ("{% block title %}", "{% block content %}", "{% block scripts %}"):
            self.assertIn(block, raw_base)

        html = render(
            "index.html",
            runs=[],
            llm_configured=False,
            latest_delivered_initiation=None,
        )
        self.assertNoUnrenderedJinja(html)

        # Document shell / viewport / static assets
        self.assertIn('<html lang="zh-CN">', html)
        self.assertIn('name="viewport"', html)
        self.assertIn('href="/static/style.css"', html)
        self.assertIn('<script src="/static/app.js" defer></script>', html)

        # Brand + nav links
        self.assertIn("iAnal · 证据锚定公司研究台", html)
        self.assertIn('href="/"', html)
        self.assertIn('href="/about"', html)
        self.assertIn('href="/recorded"', html)
        self.assertIn('href="https://github.com/lcy09/iAnal"', html)
        self.assertRegex(html, r'target="_blank"[^>]*rel="noopener"')
        for label in ("首页", "关于", "回放", "GitHub"):
            self.assertIn(f">{label}</a>", html)

        # Footer disclaimer + honesty note
        self.assertIn("不构成投资建议", html)
        self.assertIn("与摩尔线程（688795.SH）无关联、未受其委托", html)
        self.assertIn("未实现完整 Evo（仅记录反馈）", html)

    def test_index_contract_with_runs(self) -> None:
        delivered = make_run_summary("recorded-init-001", state="DELIVERED", status="DELIVERED")
        runs = [
            delivered,
            make_run_summary(
                "run-20261220-upd002",
                run_type="update",
                request_type="update",
                parent_run_id="recorded-init-001",
                state="REVIEWING",
                status="REVIEWING",
                as_of="2026-10-29",
                created_at="2026-12-20T11:00:00Z",
                round=1,
            ),
            make_run_summary(
                "run-20261220-paused003",
                state="PAUSED",
                status="PAUSED",
                round=0,
                mode="RECORDED-REFERENCE",
            ),
        ]
        html = render(
            "index.html",
            runs=runs,
            llm_configured=False,
            latest_delivered_initiation=delivered,
            repo_url="https://github.com/lcy09/iAnal",
        )
        self.assertNoUnrenderedJinja(html)

        # Hero
        for token in (
            "LIVE 本地演示",
            "证据锚定公司研究备忘录",
            "仅用于课程/研究演示，不构成投资建议",
            "摩尔线程（688795.SH）",
            "688795.SH",
        ):
            self.assertIn(token, html)

        # LLM warning (exact contract sentence) when not configured
        self.assertIn('id="llm-warning"', html)
        self.assertIn(
            "未检测到有效本地 .env LLM 配置，LIVE 运行将被服务端拒绝（409）；请按 README 配置后重试。",
            html,
        )

        # Preset initiation card
        self.assertIn("摩尔线程（688795.SH）首次覆盖", html)
        self.assertIn("2026-09-30", html)
        self.assertIn("中英文各一份", html)
        self.assertRegex(html, r'<button[^>]*id="start-initiation"[^>]*>开始研究</button>')
        self.assertNotRegex(html, r'<button[^>]*id="start-initiation"[^>]*disabled')

        # Preset update card: linked update run, as_of 2026-10-29, parent carried
        self.assertIn("2026Q3 季报更新", html)
        self.assertIn("2026-10-29", html)
        self.assertIn("linked update run", html)
        self.assertRegex(
            html,
            r'<button[^>]*id="start-update"[^>]*data-parent-run-id="recorded-init-001"[^>]*>模拟 2026Q3 季报更新</button>',
        )
        self.assertNotIn('id="start-update" class="btn btn-secondary" data-request-type="update" data-parent-run-id="recorded-init-001" disabled', html)

        # Mode badges + replay note
        self.assertIn("RECORDED-REFERENCE", html)
        self.assertIn("STATIC", html)
        self.assertIn("非实时", html)

        # Runs table
        self.assertIn('id="runs-list"', html)
        self.assertIn('href="/runs/recorded-init-001"', html)
        self.assertIn('href="/runs/run-20261220-upd002"', html)
        self.assertIn('href="/runs/run-20261220-paused003"', html)
        for zh in ("已交付", "评审中", "已暂停", "首次覆盖", "季报更新"):
            self.assertIn(zh, html)
        self.assertIn("2026-12-20T11:00:00Z", html)
        self.assertIn("2026-12-20T09:59:00Z", html)
        self.assertIn('href="/runs/recorded-init-001"', html)
        self.assertIn("共 3 条", html)

    def test_index_llm_configured_and_update_disabled_without_delivered_initiation(self) -> None:
        html = render(
            "index.html",
            runs=[],
            llm_configured=True,
            latest_delivered_initiation=None,
        )
        self.assertNoUnrenderedJinja(html)
        self.assertNotIn('id="llm-warning"', html)
        self.assertIn('id="llm-ok-note"', html)
        self.assertIn("尚无运行记录", html)
        self.assertIn('data-parent-run-id=""', html)
        self.assertRegex(html, r'<button[^>]*id="start-update"[^>]*disabled[^>]*>模拟 2026Q3 季报更新</button>')
        self.assertIn("需要先有一次已交付", html)
        self.assertIn("DELIVERED", html)

    def test_index_tolerates_undefined_context_and_escapes_values(self) -> None:
        # Undefined context variables must not raise (Jinja default/undefined tolerant).
        html = render("index.html")
        self.assertNoUnrenderedJinja(html)
        self.assertIn("尚无运行记录", html)
        self.assertIn('id="llm-warning"', html)

        payload = '<script>alert("x")</script>'
        runs = [make_run_summary(payload, run_type="update", parent_run_id="p-<b>1</b>", as_of="<img src=x onerror=alert(1)>")]
        html2 = render("index.html", runs=runs, llm_configured=True, latest_delivered_initiation=None)
        self.assertNotIn(payload, html2)
        self.assertNotIn("<img src=x onerror=alert(1)>", html2)
        self.assertIn("&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;", html2)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", html2)


class RunPageTests(TemplateTestBase):
    REQUIRED_IDS = (
        "run-app",
        "run-state",
        "run-mode-badge",
        "run-request-type",
        "run-as-of",
        "run-parent",
        "run-updated-at",
        "stepper",
        "step-ready",
        "step-generating",
        "step-reviewing",
        "step-awaiting-approval",
        "step-delivered",
        "run-special-state",
        "run-budgets",
        "budget-rounds",
        "budget-llm-calls",
        "budget-llm-seconds",
        "budget-tool-calls",
        "budget-active-seconds",
        "budget-clean-streak",
        "budget-round",
        "budget-pause-requested",
        "run-actions",
        "btn-pause",
        "btn-resume",
        "btn-cancel",
        "btn-approve",
        "btn-reject",
        "reject-comments",
        "run-error",
        "run-error-message",
        "run-error-findings",
        "run-findings-summary",
        "findings-open-count",
        "findings-blocking-count",
        "findings-by-severity",
        "findings-last-error",
        "findings-pause-info",
        "tab-report",
        "tab-evidence",
        "tab-model",
        "tab-review",
        "tab-manifest",
        "panel-report",
        "panel-evidence",
        "panel-model",
        "panel-review",
        "panel-manifest",
        "btn-lang-zh",
        "btn-lang-en",
        "btn-report-refresh",
        "report-frame",
        "report-placeholder",
        "report-status",
        "evidence-table-wrap",
        "model-view",
        "review-view",
        "manifest-view",
        "feedback-form",
        "feedback-text",
        "btn-feedback",
        "feedback-status",
        "citation-popover",
        "citation-popover-close",
        "cp-evidence-id",
        "cp-source-id",
        "cp-quote",
        "cp-locator",
        "cp-published-at",
        "cp-available-at",
        "cp-source-link",
    )

    def test_run_page_contains_all_contract_ids_and_labels(self) -> None:
        run = make_run()
        html = render("run.html", run_id=run["run_id"], run=run)
        self.assertNoUnrenderedJinja(html)

        for element_id in self.REQUIRED_IDS:
            self.assertIn(f'id="{element_id}"', html, f"missing id={element_id}")

        # Root container carries run id
        self.assertIn('id="run-app" data-run-id="run-20261220-init001"', html)

        # Stepper: 5 main steps with zh + en labels + special area
        for zh, en in (("就绪", "READY"), ("生成中", "GENERATING"), ("评审中", "REVIEWING"), ("待批准", "AWAITING_APPROVAL"), ("已交付", "DELIVERED")):
            self.assertIn(f'<span class="step-zh">{zh}</span>', html)
            self.assertIn(f'<span class="step-en">{en}</span>', html)

        # Budget panel labels
        for token in ("rounds", "llm_calls", "tool calls", "active_seconds", "clean_streak", "round"):
            self.assertIn(token, html)
        self.assertIn("2 / 3", html)
        self.assertIn("6", html)
        self.assertIn("12.5", html)
        self.assertIn("4 / 25", html)
        self.assertIn("44.2 / 900 秒", html)

        # Action bar: buttons, reject textarea + placeholder
        for label in ("暂停", "恢复", "取消", "批准交付", "要求修改"):
            self.assertIn(label, html)
        self.assertIn('placeholder="请填写要求修改的意见（必填）"', html)
        self.assertRegex(html, r'<button[^>]*type="button"[^>]*id="btn-pause"')
        self.assertRegex(html, r'<button[^>]*type="button"[^>]*id="btn-approve"[^>]*>批准交付</button>')

        # Report tab: lang toggles + iframe sandbox + placeholder copy
        self.assertIn("中文", html)
        self.assertIn("English", html)
        self.assertRegex(html, r'<iframe[^>]*id="report-frame"[^>]*title="报告预览"[^>]*sandbox="allow-same-origin"')
        self.assertIn("尚无候选报告（等待生成）", html)
        self.assertNotIn("allow-scripts", html)

        # Tabs default active = report; other panels hidden
        self.assertRegex(html, r'id="tab-report"[^>]*aria-selected="true"')
        self.assertNotIn('id="panel-report" class="tab-panel" role="tabpanel" aria-labelledby="tab-report" data-panel="report" hidden', html)
        for panel in ("evidence", "model", "review", "manifest"):
            self.assertRegex(html, rf'id="panel-{panel}"[^>]*hidden')
        self.assertEqual(html.count('role="tab"'), 5)
        self.assertEqual(html.count('role="tabpanel"'), 5)

        # Feedback honesty copy (the "已记录…" status message lives in app.js)
        self.assertIn("仅记录，不注入", html)
        self.assertIn("未实现完整 Evo（仅记录反馈）", html)
        self.assertIn("未实现完整 Evo", html)

        # Citation popover skeleton (hidden by default, fixed positioned via CSS)
        self.assertRegex(html, r'id="citation-popover"[^>]*aria-live="polite"[^>]*hidden')
        self.assertRegex(html, r'id="cp-source-link"[^>]*target="_blank"')
        self.assertIn('rel="noopener noreferrer"', html)

    def test_run_page_special_states_and_parent_link(self) -> None:
        for state, expected in (
            ("PAUSED", "已暂停 · PAUSED"),
            ("EXHAUSTED", "预算耗尽 · EXHAUSTED"),
            ("CANCELLED", "已取消 · CANCELLED"),
        ):
            run = make_run(state=state, status=state, resume_state="REVIEWING" if state == "PAUSED" else None)
            html = render("run.html", run_id=run["run_id"], run=run)
            self.assertNoUnrenderedJinja(html)
            self.assertRegex(html, r'id="run-special-state"[^>]*>\s*<span[^>]*>' + expected.split(" · ")[0])
            self.assertIn(expected, html)
            self.assertNotRegex(html, r'id="run-special-state" class="run-special-state" hidden')

        normal = render("run.html", run_id="run-x", run=make_run(state="GENERATING", status="GENERATING"))
        self.assertRegex(normal, r'id="run-special-state" class="run-special-state" hidden')

        update_run = make_run(
            request_type="update",
            run_type="update",
            parent_run_id="run-20261220-init001",
            as_of="2026-10-29",
            update={"event_title": "摩尔线程 2026Q3 季报", "available_at": "2026-10-29", "parent_run_id": "run-20261220-init001"},
        )
        html_u = render("run.html", run_id=update_run["run_id"], run=update_run)
        self.assertNoUnrenderedJinja(html_u)
        self.assertIn("季报更新（update）", html_u)
        self.assertIn('href="/runs/run-20261220-init001"', html_u)
        self.assertIn("2026-10-29", html_u)
        self.assertIn("摩尔线程 2026Q3 季报", html_u)

    def test_run_page_pause_requested_and_findings(self) -> None:
        run = make_run(
            state="GENERATING",
            status="GENERATING",
            pause_requested=True,
            clean_streak=0,
            findings_summary={"open_count": 3, "blocking_open": 2, "by_severity": {"BLOCKER": 1, "MAJOR": 1, "MINOR": 1}, "known_limitations": 1},
            last_error="transient upstream timeout",
        )
        html = render("run.html", run_id=run["run_id"], run=run)
        self.assertNoUnrenderedJinja(html)
        self.assertIn("已请求暂停", html)
        self.assertIn("transient upstream timeout", html)
        self.assertNotRegex(html, r'id="findings-last-error-row"[^>]*hidden')
        self.assertIn("已请求暂停（等待安全边界生效）", html)
        self.assertIn(">3</span>", html)
        self.assertIn(">2</span>", html)
        self.assertRegex(html, r'id="findings-blocking-wrap"[^>]*class="[^"]*has-blocking|class="[^"]*has-blocking[^"]*"[^>]*id="findings-blocking-wrap"')

    def test_run_page_tolerates_empty_or_missing_run_and_escapes(self) -> None:
        html_missing = render("run.html", run_id="run-only-id")
        self.assertNoUnrenderedJinja(html_missing)
        for element_id in self.REQUIRED_IDS:
            self.assertIn(f'id="{element_id}"', html_missing)
        self.assertIn('data-run-id="run-only-id"', html_missing)

        html_none = render("run.html", run_id="run-none", run=None)
        self.assertNoUnrenderedJinja(html_none)
        self.assertIn('data-run-id="run-none"', html_none)

        evil_run_id = 'run-<script>alert("run")</script>'
        evil = make_run(
            run_id=evil_run_id,
            as_of='<img src=x onerror=alert("asof")>',
            candidate={"candidate_id": "<b>cand</b>", "candidate_hash": "h" * 64},
            last_error="<script>alert('err')</script>",
        )
        html = render("run.html", run_id=evil_run_id, run=evil)
        self.assertNotIn('<script>alert("run")</script>', html)
        self.assertNotIn('<img src=x onerror=alert("asof")>', html)
        self.assertNotIn("<script>alert('err')</script>", html)
        self.assertIn("&lt;script&gt;alert(&#34;run&#34;)&lt;/script&gt;", html)
        self.assertIn("&lt;img src=x onerror=alert(&#34;asof&#34;)&gt;", html)
        # Only the app.js script tag may appear.
        self.assertEqual(html.count("<script"), 1)
        self.assertNotIn("{{", html)
        self.assertNotIn("{%", html)


class AboutPageTests(TemplateTestBase):
    def test_about_static_content(self) -> None:
        html = render("about.html")
        self.assertNoUnrenderedJinja(html, allow_fig_literal=True)

        for token in (
            "产品定位",
            "Owner",
            "Orchestrator",
            "Researcher",
            "Reviewer",
            "Python Controller",
            "3 个固定子步骤",
            "每轮全新上下文",
            "单层派发",
            "无嵌套",
            "无并行",
            "未实现完整 Evo",
            "反馈仅记录",
            "不注入",
            "rating=null",
            "不提供买卖评级",
            "不含催化剂章节",
            "演示性模型输出，不构成投资建议",
            "G-MAN-01",
            "G-UPD-01",
            "无 key 泄露",
            ".env",
            "data/raw/",
            "完整 PDF 不入库",
            "公开资料短摘录",
            "RECORDED-REFERENCE",
            "只读回放，非实时",
            "与摩尔线程（688795.SH）无关联、未受其委托",
            "For course/research demonstration only. Not investment advice or an offer.",
            "Not affiliated with or commissioned by Moore Threads (688795.SH).",
        ):
            self.assertIn(token, html, f"about.html missing token: {token}")

        self.assertIn('href="https://github.com/lcy09/iAnal"', html)
        self.assertRegex(html, r'href="https://github.com/lcy09/iAnal"[^>]*target="_blank"[^>]*rel="noopener"')
        # Literal figure placeholder sample is allowed once via the escaped expression.
        self.assertIn("<code>{{FIG:xxxx}}</code>", html)


class RecordedPageTests(TemplateTestBase):
    def test_recorded_empty_state(self) -> None:
        html = render("recorded.html", recorded=[])
        self.assertNoUnrenderedJinja(html)
        self.assertIn("尚无回放快照（将在真实 Live 交付后由 scripts/make_recorded.py 生成）", html)
        self.assertIn("RECORDED-REFERENCE · 只读回放，非实时", html)
        self.assertIn("STATIC 回放，非实时", html)
        self.assertIn("非实时", html)

    def test_recorded_tolerates_undefined_and_lists_snapshots(self) -> None:
        html_empty = render("recorded.html")
        self.assertNoUnrenderedJinja(html_empty)
        self.assertIn("尚无回放快照", html_empty)

        recorded = [
            {
                "run_id": "recorded-init-20261220",
                "label": "摩尔线程首次覆盖（真实 Live 交付快照）",
                "recorded_at": "2026-12-20T12:00:00Z",
                "as_of": "2026-09-30",
                "source_mode": "output/<run_id>/ 导出",
                "mode": "RECORDED-REFERENCE",
                "state": "DELIVERED",
                "outcome": "DELIVERED",
            },
            {
                "run_id": "recorded-update-20261029",
                "title": "2026Q3 季报更新（linked update run）",
                "recorded_at": "2026-12-20T12:30:00Z",
                "as_of": "2026-10-29",
                "source_mode": "GitHub Pages STATIC",
                "mode": "STATIC",
                "outcome": "DELIVERED",
            },
        ]
        html = render("recorded.html", recorded=recorded)
        self.assertNoUnrenderedJinja(html)
        self.assertIn('id="recorded-list"', html)
        self.assertIn('href="/recorded/recorded-init-20261220"', html)
        self.assertIn('href="/recorded/recorded-update-20261029"', html)
        self.assertIn("摩尔线程首次覆盖（真实 Live 交付快照）", html)
        self.assertIn("2026Q3 季报更新（linked update run）", html)
        self.assertIn("2026-10-29", html)
        self.assertIn("2026-12-20T12:30:00Z", html)
        self.assertIn("output/&lt;run_id&gt;/ 导出", html)
        self.assertIn("GitHub Pages STATIC", html)
        self.assertIn("RECORDED-REFERENCE", html)
        self.assertIn("STATIC", html)

    def test_recorded_detail_is_readonly_and_contract_complete(self) -> None:
        run_id = "recorded-init-20261220"
        record = {
            "run_id": run_id,
            "label": "摩尔线程首次覆盖（只读快照）",
            "recorded_at": "2026-12-20T12:00:00Z",
            "as_of": "2026-09-30",
            "mode": "RECORDED-REFERENCE",
            "outcome": "DELIVERED",
            "source_mode": "output/recorded-init-20261220/ 导出",
            "notes": "真实 Live 交付后的冻结副本，非实时。",
        }
        html = render("recorded_detail.html", run_id=run_id, record=record)
        self.assertNoUnrenderedJinja(html)

        # Root + prominent non-real-time banner
        self.assertIn('data-recorded-run-id="recorded-init-20261220"', html)
        self.assertIn(f"RECORDED-REFERENCE · 只读回放，非实时（原始 run: {run_id}）", html)
        self.assertIn('class="recorded-banner"', html)

        # Language buttons + iframe default zh + sandbox
        self.assertIn('id="rec-btn-zh"', html)
        self.assertIn('id="rec-btn-en"', html)
        self.assertRegex(
            html,
            r'<iframe[^>]*id="recorded-frame"[^>]*title="报告回放（只读快照）"[^>]*src="/recorded/recorded-init-20261220/memo/zh"[^>]*sandbox="allow-same-origin"',
        )
        self.assertNotIn("allow-scripts", html)

        # Metadata table fields
        self.assertIn("摩尔线程首次覆盖（只读快照）", html)
        self.assertIn("2026-09-30", html)
        self.assertIn("2026-12-20T12:00:00Z", html)
        self.assertIn("DELIVERED", html)
        self.assertIn("output/recorded-init-20261220/ 导出", html)
        self.assertIn("真实 Live 交付后的冻结副本，非实时。", html)

        # Read-only artifact links
        for suffix in ("manifest", "evidence", "model"):
            self.assertRegex(
                html,
                rf'href="/recorded/recorded-init-20261220/{suffix}"[^>]*target="_blank"[^>]*rel="noopener"',
            )

        # Explicitly read-only: no write controls / no write endpoints
        for forbidden in (
            'id="btn-approve"',
            'id="btn-reject"',
            'id="btn-pause"',
            'id="btn-resume"',
            'id="btn-cancel"',
            'id="reject-comments"',
            'id="feedback-form"',
            'id="feedback-text"',
            'id="btn-feedback"',
            'id="run-app"',
            'id="run-actions"',
            "/api/runs",
            'method="post"',
            "method='post'",
        ):
            self.assertNotIn(forbidden, html, f"recorded_detail.html must not contain {forbidden}")
        self.assertIn("只读", html)
        self.assertIn("不提供批准交付、要求修改、暂停、恢复、取消或反馈", html)

    def test_recorded_detail_tolerates_missing_record_and_escapes(self) -> None:
        html_missing = render("recorded_detail.html", run_id="rec-001")
        self.assertNoUnrenderedJinja(html_missing)
        self.assertIn('data-recorded-run-id="rec-001"', html_missing)
        self.assertIn("RECORDED-REFERENCE · 只读回放，非实时（原始 run: rec-001）", html_missing)
        self.assertIn("/recorded/rec-001/memo/zh", html_missing)
        self.assertIn("/recorded/rec-001/manifest", html_missing)
        self.assertIn("/recorded/rec-001/evidence", html_missing)
        self.assertIn("/recorded/rec-001/model", html_missing)

        evil = render(
            "recorded_detail.html",
            run_id='rec-"><script>alert(1)</script>',
            record={"label": "<img src=x onerror=alert(2)>", "notes": "<script>alert(3)</script>", "mode": "RECORDED-REFERENCE"},
        )
        self.assertNotIn("<script>alert(1)</script>", evil)
        self.assertNotIn("<img src=x onerror=alert(2)>", evil)
        self.assertNotIn("<script>alert(3)</script>", evil)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", evil)
        self.assertEqual(evil.count("<script"), 1)


class StaticAssetTests(TemplateTestBase):
    def test_static_files_exist(self) -> None:
        for name in ("style.css", "app.js"):
            path = STATIC_DIR / name
            self.assertTrue(path.is_file(), f"missing static asset {name}")
            self.assertGreater(path.stat().st_size, 1500, f"static asset {name} looks too small")

    def test_style_css_design_tokens(self) -> None:
        css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
        for token in (
            "--navy-900",
            "--teal-600",
            "[hidden]",
            ".badge-ready",
            ".badge-generating",
            ".badge-reviewing",
            ".badge-awaiting-approval",
            ".badge-delivered",
            ".badge-paused",
            ".badge-exhausted",
            ".badge-cancelled",
            ".badge-mode-live",
            ".badge-mode-recorded",
            ".step.is-done",
            ".step.is-active",
            ".step.is-paused",
            ".step::before",
            ".tab-btn.is-active",
            ".tab-panel",
            "position: sticky",
            ".btn-primary",
            ".btn-secondary",
            ".btn-danger",
            ".btn-ghost",
            ".btn:disabled",
            ".textarea",
            ".alert-error",
            ".alert-warning",
            ".citation-popover",
            ".manifest-pre",
            ".table-wrap",
            "@media (max-width: 760px)",
            "@media (max-width: 980px)",
            "@media print",
        ):
            self.assertIn(token, css, f"style.css missing token: {token}")
        # No external fonts / CDN / imports
        lowered = css.lower()
        self.assertNotIn("@import", lowered)
        self.assertNotIn("http://", lowered)
        self.assertNotIn("https://", lowered)
        self.assertNotIn("fonts.googleapis", lowered)
        # Print rules hide chrome/controls
        print_block = css[lowered.index("@media print"):]
        for hidden_sel in (".site-header", ".site-footer", ".tabs", ".btn", ".action-bar", ".feedback-card", ".citation-popover"):
            self.assertIn(hidden_sel, print_block)

    def test_app_js_core_behaviours_and_safety_tokens(self) -> None:
        js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        for token in (
            "function apiFetch",
            "/api/runs",
            "company_id: 'ianal'",
            "request_type",
            "request_id",
            "crypto.randomUUID",
            "parent_run_id",
            "/runs/",
            "'citation-popover'",
            "data-evidence-id",
            "'/preview/'",
            "'/evidence'",
            "'/model'",
            "'/reviews/latest'",
            "'/feedback'",
            "runAction('pause'",
            "runAction('resume'",
            "runAction('cancel'",
            "runAction('approve', { signed_by: 'Owner' })",
            "runAction('reject'",
            "/artifacts/",
            "批准交付",
            "要求修改",
            "reject-comments",
            "请填写要求修改的意见（必填）",
            "已记录（仅记录，不注入；未实现完整 Evo）",
            "未实现完整 Evo",
            "尚无候选报告（等待生成）",
            "尚无证据（等待生成）",
            "尚无模型输出（等待生成）",
            "尚无评审报告",
            "交付批准后将生成 manifest（G-MAN-01）",
            "rec-btn-zh",
            "rec-btn-en",
            "recorded-frame",
            "POLL_MS = 1500",
            "document.hidden",
            "visibilitychange",
            "DELIVERED",
            "CANCELLED",
            "EXHAUSTED",
            "PAUSED",
            "AWAITING_APPROVAL",
            "error.findings",
            "has-blocking",
            "figure-chip",
            "tp-card",
            "rating = null（无评级）",
            "课程演示性模型输出，不构成投资建议",
            "textContent",
        ):
            self.assertIn(token, js, f"app.js missing token: {token}")

        # Safety: dynamic API values must never be injected as raw HTML.
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("outerHTML", js)
        self.assertNotIn("insertAdjacentHTML", js)
        self.assertNotIn("document.write", js)
        self.assertNotIn("eval(", js)

    def test_key_tokens_exist_across_ui_assets(self) -> None:
        templates = "\n".join((TEMPLATES_DIR / name).read_text(encoding="utf-8") for name in TEMPLATE_NAMES)
        css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
        js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        combined = "\n".join((templates, css, js))
        for token in (
            "citation-popover",
            "批准交付",
            "RECORDED-REFERENCE",
            "未实现完整 Evo",
            "只读回放，非实时",
            "不构成投资建议",
            "iAnal · 证据锚定公司研究台",
            "https://github.com/lcy09/iAnal",
            "FIG-TARGET-PRICE",
            "G-MAN-01",
        ):
            self.assertIn(token, combined, f"UI assets missing key token: {token}")


if __name__ == "__main__":
    unittest.main()
