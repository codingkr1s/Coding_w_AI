"""HTTP contract of Run & Preview (see docs/architecture.md, "Run & Preview") and the Origin guard.

The guard: a previewed web application runs on its own origin (http://127.0.0.1:<port>) and is untrusted. Browsers
send an Origin header on cross-origin requests; Wingman refuses any state-changing /api request whose Origin is not
Wingman itself (or a configured development origin), so a generated page cannot launch, approve or delete anything.
"""

from __future__ import annotations

import asyncio
import functools
import os
from typing import Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .runtime import RuntimeError_, RuntimeManager
from .store import Project

DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


class CommandIn(BaseModel):
    line: str = Field(min_length=1, max_length=2000)


class ResetIn(BaseModel):
    confirm: bool = False


def allowed_origin(origin: str, host: str) -> bool:
    extra = {o.strip() for o in os.environ.get("WINGMAN_ALLOWED_ORIGINS", "").split(",") if o.strip()}
    parts = urlsplit(origin)
    return f"{parts.scheme}://{parts.netloc}" in DEV_ORIGINS | extra or parts.netloc == host


def register(app: FastAPI, orchestrator, project_or_404: Callable[[str], Project]) -> RuntimeManager:
    manager = RuntimeManager(publish=lambda project, event: orchestrator.bus.publish(project.id, event))
    app.state.runtime = manager
    orchestrator.runtime_context = manager.assistant_context

    @app.middleware("http")
    async def origin_guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if (origin and request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/")
                and not allowed_origin(origin, request.headers.get("host", ""))):
            return JSONResponse(status_code=403, content={"detail": "Requests from another origin are not accepted."})
        return await call_next(request)

    @app.on_event("startup")  # lifespan would replace the app's existing setup; kept consistent with FastAPI 0.x
    async def runtime_startup() -> None:
        async def loop() -> None:
            try:
                await manager.cleanup_orphans()
            except Exception:  # Docker not installed / not running: nothing to clean
                pass
            while True:
                await asyncio.sleep(60)
                try:
                    await manager.sweep()
                except Exception:
                    pass
        app.state.runtime_task = asyncio.create_task(loop())

    def guarded(fn):
        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except KeyError:
                raise HTTPException(status_code=404, detail="No such preview session for this project") from None
            except RuntimeError_ as e:
                raise HTTPException(status_code=409, detail=str(e)) from None
        return wrapper

    @app.get("/api/projects/{project_id}/runtime")
    async def runtime_status(project_id: str) -> dict:
        return await manager.status(project_or_404(project_id))

    @app.post("/api/projects/{project_id}/runtime/launch", status_code=202)
    @guarded
    async def runtime_launch(project_id: str) -> dict:
        session = await manager.launch(project_or_404(project_id))
        return {"session_id": session.session_id, "state": session.state}

    @app.post("/api/projects/{project_id}/runtime/{session_id}/command")
    @guarded
    async def runtime_command(project_id: str, session_id: str, body: CommandIn) -> dict:
        return (await manager.run_command(project_or_404(project_id), session_id, body.line)).model_dump()

    @app.post("/api/projects/{project_id}/runtime/{session_id}/stop")
    @guarded
    async def runtime_stop(project_id: str, session_id: str) -> dict:
        return {"state": (await manager.stop(project_or_404(project_id), session_id)).state}

    @app.post("/api/projects/{project_id}/runtime/{session_id}/restart", status_code=202)
    @guarded
    async def runtime_restart(project_id: str, session_id: str) -> dict:
        session = await manager.restart(project_or_404(project_id), session_id)
        return {"session_id": session.session_id, "state": session.state}

    @app.get("/api/projects/{project_id}/runtime/{session_id}/logs")
    @guarded
    async def runtime_logs(project_id: str, session_id: str) -> dict:
        return await manager.logs(project_or_404(project_id), session_id)

    @app.post("/api/projects/{project_id}/runtime/{session_id}/touch")
    @guarded
    async def runtime_touch(project_id: str, session_id: str) -> dict:
        project = project_or_404(project_id)
        manager.get(project, session_id)
        manager.touch(project)
        return {"ok": True}

    @app.post("/api/projects/{project_id}/runtime/reset")
    @guarded
    async def runtime_reset(project_id: str, body: ResetIn) -> dict:
        if not body.confirm:
            raise HTTPException(status_code=422, detail="Resetting the preview data needs explicit confirmation.")
        return await manager.reset_data(project_or_404(project_id))

    return manager
