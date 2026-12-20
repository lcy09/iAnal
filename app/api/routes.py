"""FastAPI routes for iAnal: Jinja2 pages (P3 Web UI), JSON API and previews."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict

APP_DIR = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"
REPO_URL = "https://github.com/lcy09/iAnal"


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
    from ..core import recorded as recorded_mod

    router = APIRouter()
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR)) if TEMPLATES_DIR.is_dir() else None

    def _render(request: Request, name: str, context: dict, status_code: int = 200) -> HTMLResponse:
        if templates is None:
            return HTMLResponse("<h1>iAnal</h1><p>templates are not installed yet.</p>", status_code=503)
        ctx_data = {"request": request, "repo_url": REPO_URL, **context}
        return templates.TemplateResponse(request=request, name=name, context=ctx_data, status_code=status_code)

    def _require_key() -> None:
        if ctx.require_key and not llm_configured(ctx.root):
            from ..core.errors import ConflictError

            raise ConflictError(
                "LIVE run 需要有效的本地 .env LLM 配置：未检测到 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。"
                " 请在项目根目录 .env 中配置 Opencode Go key 后重试（不要把 key 发到聊天或提交到仓库）。",
                code="llm_not_configured",
            )

    # ------------------------------------------------------------------ JSON API
    @router.get("/api/health")
    def api_health() -> dict:
        return {"status": "ok", "service": "ianal-evident-research", "api_version": "p3", "package_version": "0.3.0"}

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

    # ------------------------------------------------------- read-only previews
    @router.get("/api/runs/{run_id}/preview/{lang}")
    def preview_run(run_id: str, lang: str) -> Response:
        html_doc = ctx.controller.preview_html(run_id, lang)
        return Response(content=html_doc, media_type="text/html; charset=utf-8")

    @router.get("/api/runs/{run_id}/evidence")
    def get_run_evidence(run_id: str) -> dict:
        return ctx.controller.get_evidence_view(run_id)

    @router.get("/api/runs/{run_id}/model")
    def get_run_model(run_id: str) -> dict:
        return ctx.controller.get_model_view(run_id)

    @router.get("/api/runs/{run_id}/reviews/latest")
    def get_run_latest_review(run_id: str) -> dict:
        return ctx.controller.get_latest_review(run_id)

    # ------------------------------------------------------------------ Web pages
    @router.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        runs = ctx.controller.list_runs()
        latest = next(
            (r for r in runs if r.get("run_type") == "initiation" and r.get("state") == "DELIVERED"),
            None,
        )
        return _render(
            request,
            "index.html",
            {
                "runs": runs,
                "llm_configured": llm_configured(ctx.root),
                "latest_delivered_initiation": latest,
                "repo_url": REPO_URL,
            },
        )

    @router.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_page(request: Request, run_id: str) -> HTMLResponse:
        summary = ctx.controller.get_summary(run_id)
        return _render(request, "run.html", {"run_id": run_id, "run": summary})

    @router.get("/about", response_class=HTMLResponse)
    def about_page(request: Request) -> HTMLResponse:
        return _render(request, "about.html", {"llm_configured": llm_configured(ctx.root)})

    @router.get("/recorded", response_class=HTMLResponse)
    def recorded_page(request: Request) -> HTMLResponse:
        return _render(request, "recorded.html", {"recorded": recorded_mod.load_recorded_index(ctx.root)})

    @router.get("/recorded/{run_id}", response_class=HTMLResponse)
    def recorded_detail_page(request: Request, run_id: str) -> HTMLResponse:
        meta = recorded_mod.load_recorded(ctx.root, run_id)
        if meta is None:
            from ..core.errors import NotFoundError

            raise NotFoundError("回放快照不存在", code="recorded_not_found")
        return _render(request, "recorded_detail.html", {"run_id": run_id, "record": meta})

    @router.get("/recorded/{run_id}/memo/{lang}")
    def recorded_memo(run_id: str, lang: str) -> Response:
        from ..core.errors import NotFoundError, ValidationError

        if lang not in {"zh", "en"}:
            raise ValidationError("lang must be zh or en")
        p = recorded_mod.recorded_file(ctx.root, run_id, f"memo.{lang}.html")
        if p is None:
            raise NotFoundError("回放文件不存在（请先运行 scripts/make_recorded.py）", code="recorded_not_found")
        from ..tools import report as report_tool

        html_text = report_tool.display_evidence_labels_html(p.read_bytes().decode("utf-8"))
        return Response(content=html_text.encode("utf-8"), media_type="text/html; charset=utf-8")

    def _recorded_json(run_id: str, rel: str) -> Response:
        from ..core.errors import NotFoundError

        p = recorded_mod.recorded_file(ctx.root, run_id, rel)
        if p is None:
            raise NotFoundError("回放文件不存在（请先运行 scripts/make_recorded.py）", code="recorded_not_found")
        return Response(content=p.read_bytes(), media_type="application/json; charset=utf-8")

    @router.get("/recorded/{run_id}/manifest")
    def recorded_manifest(run_id: str) -> Response:
        return _recorded_json(run_id, "delivery-manifest.json")

    @router.get("/recorded/{run_id}/evidence")
    def recorded_evidence(run_id: str) -> Response:
        return _recorded_json(run_id, "evidence/index.json")

    @router.get("/recorded/{run_id}/model")
    def recorded_model(run_id: str) -> Response:
        return _recorded_json(run_id, "model/outputs.json")

    return router
