"""ASGI entry point for the Tic-Tac-Toe web application.

Wiring (as in the design): the in-memory session store lives in
``GameController``, which delegates every rule to ``GameService``, which in
turn creates and drives ``Game`` entities.  ``create_app`` only registers the
HTTP routes and the static-asset mount; no game rules live here.
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from tic_tac_toe.controllers import (
    restart_page,
    show_game_page,
    submit_move_page,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STATIC_DIR = BASE_DIR / "static"


def create_app() -> FastAPI:
    """Build and return the FastAPI application object."""
    app = FastAPI(title="Tic-Tac-Toe", version="1.0.0")

    # Self-hosted assets (REQ-14): everything is served from this application.
    static_dir = Path(
        os.environ.get("TIC_TAC_TOE_STATIC_DIR", str(DEFAULT_STATIC_DIR))
    )
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # GameController (session store) -> GameService (rules) -> Game (entity).
    # The page handlers below are the thin HTTP adapters around that chain.
    app.add_api_route(
        "/",
        show_game_page,
        methods=["GET"],
        response_class=HTMLResponse,
        name="show_game",
    )
    app.add_api_route(
        "/move",
        submit_move_page,
        methods=["POST"],
        response_class=HTMLResponse,
        name="submit_move",
    )
    app.add_api_route(
        "/restart",
        restart_page,
        methods=["POST"],
        response_class=HTMLResponse,
        name="restart",
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness probe used by the container deployment (REQ-17)."""
        return {"status": "ok"}

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "tic_tac_toe.main:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
    )
