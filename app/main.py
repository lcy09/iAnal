"""FastAPI application entry point for iAnal / evident-research.

Run locally::

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

The module-level ``app`` wires the real P3 agent pipeline (Opencode Go LLM);
``create_app(...)`` remains dependency-injectable for tests (mock pipeline,
fake key guard, etc.).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .agents.pipeline import run_pipeline
from .api.routes import STATIC_DIR, AppContext, build_router, default_launch
from .core.controller import Controller
from .core.errors import IAnalError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def create_app(
    root: str | Path | None = None,
    *,
    controller: Controller | None = None,
    pipeline: Callable[[Controller, str], None] | None = None,
    launch: Callable[[Callable[[], None]], None] | None = None,
    require_key: bool = True,
) -> FastAPI:
    root_path = Path(root) if root is not None else PROJECT_ROOT
    ctrl = controller or Controller(root_path)
    ctx = AppContext(root=root_path, controller=ctrl, pipeline=pipeline, launch=launch or default_launch, require_key=require_key)

    app = FastAPI(
        title="iAnal — evident-research",
        version="0.3.0",
        description="证据锚定公司研究台（课程 Demo）— P3 Agents + 中英文 Web 界面",
    )
    app.state.ctx = ctx

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.exception_handler(IAnalError)
    async def _ianal_error_handler(request: Request, exc: IAnalError) -> JSONResponse:
        payload: dict = {"error": {"code": exc.code, "message": exc.message}}
        if exc.findings:
            payload["error"]["findings"] = exc.findings
        if exc.details:
            payload["error"]["details"] = jsonable_encoder(exc.details)
        return JSONResponse(status_code=exc.http_status, content=payload)

    app.include_router(build_router(ctx))
    return app


# Real local demo app: LIVE pipeline backed by Opencode Go (key read from local .env only)
app = create_app(pipeline=run_pipeline)
