"""ASGI entry point for BlockWorld 2D.

Wires the SQLite repositories into the domain services and hands them to the
controller layer, which builds the FastAPI application (page route + WebSocket).
"""
from __future__ import annotations

import os
import sqlite3

from fastapi import FastAPI

from blockworld_2d.controllers import create_app as create_game_app
from blockworld_2d.repositories import PlayerRepository, WorldRepository
from blockworld_2d.services import CraftingService, PlayerService, WorldService

DEFAULT_DB_PATH = "blockworld.db"
DEFAULT_SEED = 1337


def _db_path() -> str:
    """SQLite file used for world changes and player state (REQ-38, REQ-30)."""
    return os.environ.get("BLOCKWORLD_DB", DEFAULT_DB_PATH)


def _seed() -> int:
    """World seed from the environment, falling back to a default (REQ-36)."""
    raw = os.environ.get("BLOCKWORLD_SEED", "")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return DEFAULT_SEED


def create_app() -> FastAPI:
    """Build the ASGI application: repository -> service -> controller."""
    connection = sqlite3.connect(_db_path(), check_same_thread=False)

    world_repository = WorldRepository(connection)
    player_repository = PlayerRepository(connection)
    world_repository.init_schema()
    player_repository.init_schema()

    world_service = WorldService(world_repository, player_repository)
    world_service.load_world(_seed())

    player_service = PlayerService(player_repository, world_service)
    crafting_service = CraftingService(
        player_repository, world_key=world_service.current_world_key()
    )

    app = create_game_app(player_service, world_service, crafting_service)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
