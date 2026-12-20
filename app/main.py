"""FastAPI application entry point for iAnal / evident-research.

Run locally (P2 skeleton)::

    uvicorn app.main:app --host 127.0.0.1 --port 8000

The P3 agent pipeline is injected via ``create_app(pipeline=...)``; P2 ships
the controller, deterministic gates, API and a placeholder landing page.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from .api.routes import AppContext, build_router, default_launch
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
        version="0.2.0",
        description="证据锚定公司研究台（课程 Demo）— P2 后端内核与 API",
    )
    app.state.ctx = ctx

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


app = create_app()
