"""ASGI entry point for the Battleships hot-seat web application.

Wires the SQLite repositories into the game service and mounts the REST
controller plus the static frontend on a single FastAPI application.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from battleships_hot_seat.controllers import build_router, install_error_handlers
from battleships_hot_seat.repositories import AttackRepository, GameRepository
from battleships_hot_seat.services import GameRules, GameService

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
DEFAULT_DB_PATH = "battleships.db"


def create_app() -> FastAPI:
    """Build the ASGI application: repository -> service -> controller."""
    db_path = os.environ.get("BATTLESHIPS_DB_PATH", DEFAULT_DB_PATH)

    game_repository = GameRepository(db_path=db_path)
    attack_repository = AttackRepository(db_path=db_path)
    rules = GameRules()
    game_service = GameService(game_repository, attack_repository, rules)

    app = FastAPI(title="Battleships Hot Seat", version="1.0.0")
    install_error_handlers(app)
    app.include_router(build_router(game_service))

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "battleships_hot_seat.main:app",
        host=os.environ.get("BATTLESHIPS_HOST", "127.0.0.1"),
        port=int(os.environ.get("BATTLESHIPS_PORT", "8000")),
        reload=False,
    )
