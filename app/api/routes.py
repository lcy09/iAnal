"""FastAPI routes for iAnal (JSON API + minimal P2 landing page)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict


def _load_dotenv_values(root: Path) -> dict[str, str]:
    env_path = root / ".env"
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    try:
        from dotenv import dotenv_values

        raw = dotenv_values(env_path)
        values = {k: (v or "") for k, v in raw.items() if k}
    except Exception:
        # minimal fallback parser (never logs values)
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def llm_configured(root: str | Path) -> bool:
    """True when local .env provides a real LLM key + base URL + model (no values logged)."""

    import os

    root = Path(root)
    values = _load_dotenv_values(root)
    get = lambda key: (os.environ.get(key) or values.get(key) or "").strip()  # noqa: E731
    base = get("LLM_BASE_URL")
    key = get("LLM_API_KEY")
    model = get("LLM_MODEL")
    if not base or not key or not model:
        return False
    low = key.lower()
    if "replace_with_your_key" in low or "你的key" in key or key.startswith("oc_sk_replace") or low in {"oc_sk_...", "sk-..."}:
        return False
    if not base.startswith(("http://", "https://")):
        return False
    return True


def default_launch(fn: Callable[[], None]) -> None:
    """Run the pipeline in a daemon thread so API calls return quickly."""

    thread = threading.Thread(target=fn, name="ianal-pipeline", daemon=True)
    thread.start()


@dataclass
class AppContext:
    root: Path
    controller: object
    pipeline: Callable[[object, str], None] | None = None
    launch: Callable[[Callable[[], None]], None] = default_launch
    require_key: bool = True


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    company_id: str = "ianal"
    request_type: Literal["initiation", "update"] = "initiation"
    parent_run_id: str | None = None
    event_id: str | None = None
    trigger_key: str | None = None
    request_id: str | None = None


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    signed_by: str | None = None


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    comments: str | None = None
    reason: str | None = None
    feedback: str | None = None


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str | None = None
    content: str | None = None
    feedback: str | None = None
    source: str = "owner"


_INDEX_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>iAnal — evident-research (P2)</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;max-width:760px;margin:48px auto;padding:0 20px;line-height:1.7;color:#1f2937}h1{font-size:26px}code{background:#f3f4f6;padding:2px 6px;border-radius:4px}.muted{color:#6b7280}</style></head>
<body><h1>iAnal — 证据锚定公司研究台</h1>
<p>后端阶段 P2 已启动服务。完整 Web 界面（首页 / 工作台 / 中英文切换 / 引用弹窗）将在 P3 提供。</p>
<ul><li><a href="/docs">OpenAPI /docs</a></li><li><a href="/api/health">/api/health</a></li><li><a href="/api/runs">/api/runs</a></li></ul>
<p class="muted">仅用于课程/研究演示，不构成投资建议。与摩尔线程（688795.SH）无关联、未受其委托。</p>
</body></html>"""


def _pipeline_runner(ctx: AppContext, run_id: str) -> None:
    assert ctx.pipeline is not None
    try:
        ctx.pipeline(ctx.controller, run_id)
    except Exception as exc:  # keep the failure visible in state/trace; never log secrets
        safe = f"{type(exc).__name__}: {exc}"[:300]
        try:
            ctx.controller.record_error(run_id, safe, fatal=False)
        except Exception:
            pass


def _launch_pipeline(ctx: AppContext, run_id: str) -> None:
    if ctx.pipeline is None:
        return
    ctx.launch(lambda rid=run_id: _pipeline_runner(ctx, rid))


def build_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()

    def _require_key() -> None:
        if ctx.require_key and not llm_configured(ctx.root):
            from ..core.errors import ConflictError

            raise ConflictError(
                "LIVE run 需要有效的本地 .env LLM 配置：未检测到 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。"
                " 请在项目根目录 .env 中配置 Opencode Go key 后重试（不要把 key 发到聊天或提交到仓库）。",
                code="llm_not_configured",
            )

    @router.get("/api/health")
    def api_health() -> dict:
        return {"status": "ok", "service": "ianal-evident-research", "api_version": "p2", "package_version": "0.2.0"}

    @router.post("/api/runs")
    def create_run(req: CreateRunRequest, response: Response) -> dict:
        _require_key()
        result = ctx.controller.create_run(
            company_id=req.company_id,
            request_type=req.request_type,
            parent_run_id=req.parent_run_id,
            event_id=req.event_id,
            trigger_key=req.trigger_key,
            request_id=req.request_id,
        )
        run_id = result["run_id"]
        existing = bool(result["existing"])
        response.status_code = 200 if existing else 201
        if not existing:
            _launch_pipeline(ctx, run_id)
            try:
                summary = ctx.controller.get_summary(run_id)
            except Exception:
                summary = result["state"]
        else:
            summary = result["state"]
        return {"run_id": run_id, "existing": existing, "state": summary}

    @router.get("/api/runs")
    def list_runs() -> dict:
        runs = ctx.controller.list_runs()
        return {"runs": runs, "count": len(runs)}

    @router.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        return ctx.controller.get_summary(run_id)

    @router.post("/api/runs/{run_id}/pause")
    def pause_run(run_id: str) -> dict:
        return ctx.controller.request_pause(run_id)

    @router.post("/api/runs/{run_id}/resume")
    def resume_run(run_id: str) -> dict:
        summary = ctx.controller.resume(run_id)
        # If a pipeline is attached and the run can continue, restart the worker
        # (the P3 pipeline is expected to be re-entrant from the checkpoint).
        if ctx.pipeline is not None and summary.get("state") in {"READY", "GENERATING", "REVIEWING"}:
            _launch_pipeline(ctx, run_id)
            try:
                summary = ctx.controller.get_summary(run_id)
            except Exception:
                pass
        return summary

    @router.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: str) -> dict:
        return ctx.controller.cancel(run_id)

    @router.post("/api/runs/{run_id}/approve")
    def approve_run(run_id: str, req: ApproveRequest | None = None) -> dict:
        signed_by = (req.signed_by if req and req.signed_by else None) or "Owner"
        return ctx.controller.approve(run_id, signed_by=signed_by)

    @router.post("/api/runs/{run_id}/reject")
    def reject_run(run_id: str, req: RejectRequest) -> dict:
        comments = (req.comments or req.reason or req.feedback or "").strip()
        summary = ctx.controller.reject(run_id, comments)
        # repair round was scheduled -> resume the pipeline worker if attached
        if ctx.pipeline is not None and summary.get("state") == "GENERATING":
            _launch_pipeline(ctx, run_id)
        return summary

    @router.post("/api/runs/{run_id}/feedback")
    def feedback_run(run_id: str, req: FeedbackRequest) -> dict:
        text = (req.text or req.content or req.feedback or "").strip()
        record = ctx.controller.add_feedback(run_id, text, source=req.source or "owner")
        return {"feedback": record, "enabled": False, "injection": False}

    @router.get("/api/runs/{run_id}/artifacts/{name:path}")
    def get_artifact(run_id: str, name: str) -> Response:
        path, media = ctx.controller.resolve_artifact(run_id, name)
        return Response(content=path.read_bytes(), media_type=media)

    @router.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(_INDEX_HTML)

    return router
