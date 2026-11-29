"""HTTP controller layer for the hot-seat battleships game.

``GameController`` exposes the REST API of the game as a FastAPI router and
translates every domain error raised by :class:`GameService` into a consistent
JSON error body of the shape ``{"message": "..."}`` with an appropriate HTTP
status code, so no stack trace or file path ever reaches the browser.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from enum import Enum
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from battleships_hot_seat.models import Attack, Coordinate, Orientation, Player, Ship
from battleships_hot_seat.services import GameService

__all__ = ["GameController", "build_router", "install_error_handlers"]


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------

#: Status codes for the domain messages named by the requirements.
_STATUS_BY_MESSAGE: dict[str, int] = {
    "Game not found": 404,
    "Ship not found": 404,
    "Invalid player token for this game": 403,
    "It is not your turn": 403,
    "Confirm the handover before viewing your board": 403,
    "It is not your turn to place": 400,
    "Your fleet is locked": 400,
    "Game is over": 400,
    "Game is not in battle": 400,
    "Cell is outside the board": 400,
    "Cell already attacked": 400,
    "Both player names are required": 400,
    "Names must be 20 characters or fewer": 400,
    "Ship does not fit on the board": 400,
    "Ships cannot overlap": 400,
    "Place all 5 ships before confirming": 400,
    "Fleet must consist of ships of lengths 2, 3, 3, 4 and 5": 400,
    "Ship length is not available in the remaining fleet": 400,
}

#: Status codes for the domain exception classes used by the service layer.
_STATUS_BY_CLASS: dict[str, int] = {
    "NotFound": 404,
    "NotFoundError": 404,
    "GameNotFound": 404,
    "GameNotFoundError": 404,
    "ShipNotFound": 404,
    "ShipNotFoundError": 404,
    "AuthenticationError": 403,
    "AuthError": 403,
    "PermissionError": 403,
    "ForbiddenError": 403,
    "InvalidTokenError": 403,
    "TokenError": 403,
    "ValidationError": 400,
    "PlacementError": 400,
    "GameError": 400,
    "DomainError": 400,
    "ValueError": 400,
    "InvalidOrientationError": 400,
}

#: Exception names that signal a programming error rather than a domain error.
_BUILTIN_ERROR_NAMES: frozenset[str] = frozenset(
    {
        "Exception",
        "BaseException",
        "TypeError",
        "AttributeError",
        "KeyError",
        "IndexError",
        "RuntimeError",
        "NotImplementedError",
        "OSError",
        "IOError",
        "ZeroDivisionError",
        "RecursionError",
        "MemoryError",
        "SystemError",
        "AssertionError",
        "StopIteration",
        "ImportError",
        "ModuleNotFoundError",
        "NameError",
        "UnboundLocalError",
        "OverflowError",
        "ArithmeticError",
        "LookupError",
        "sqlite3.Error",
        "DatabaseError",
        "IntegrityError",
        "OperationalError",
        "ProgrammingError",
        "InterfaceError",
        "InternalError",
        "NotSupportedError",
        "DataError",
    }
)


class _ApiError(Exception):
    """Internal error carrying an explicit HTTP status code and message.

    [wingman: REQ-25]
    """

    def __init__(self, status_code: int, message: str) -> None:
        """Store the status code and the human readable message.

        [wingman: REQ-25]
        """
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _map_exception(exc: Exception) -> tuple[int, str]:
    """Map an arbitrary exception onto an HTTP status code and a safe message.

    [wingman: REQ-25]
    """
    message = str(exc).strip() or exc.__class__.__name__
    known_status = _STATUS_BY_MESSAGE.get(message)
    if known_status is not None:
        return known_status, message

    class_name = type(exc).__name__
    class_status = _STATUS_BY_CLASS.get(class_name)
    if class_status is not None:
        return class_status, message

    if class_name.endswith("Error") and class_name not in _BUILTIN_ERROR_NAMES:
        return 400, message

    return 500, "An unexpected error occurred"


def _error_response(exc: Exception) -> JSONResponse:
    """Build the JSON error body for ``exc`` with the matching status code.

    [wingman: REQ-25]
    """
    if isinstance(exc, _ApiError):
        return JSONResponse({"message": exc.message}, status_code=exc.status_code)
    if isinstance(exc, HTTPException):
        detail = exc.detail
        message = detail if isinstance(detail, str) else str(detail)
        return JSONResponse({"message": message}, status_code=exc.status_code)
    status_code, message = _map_exception(exc)
    return JSONResponse({"message": message}, status_code=status_code)


# ---------------------------------------------------------------------------
# Small serialisation helpers
# ---------------------------------------------------------------------------


def _enum_value(value: Any) -> Any:
    """Return the plain value of an enum member, or the value itself.

    [wingman: REQ-13]
    """
    if isinstance(value, Enum):
        return value.value
    return value


def _player_token(player: Player) -> str:
    """Read the secret token of a player regardless of its attribute name.

    [wingman: REQ-20 REQ-28]
    """
    for attribute in ("token", "_token"):
        value = getattr(player, attribute, None)
        if isinstance(value, str):
            return value
    getter = getattr(player, "get_token", None)
    if callable(getter):
        return str(getter())
    return ""


def _player_payload(player: Player) -> dict:
    """Serialise a player including the token handed to the browser.

    [wingman: REQ-1 REQ-20 REQ-28]
    """
    return {
        "id": player.id,
        "name": player.name,
        "token": _player_token(player),
        "turn_order": player.turn_order,
        "fleet_confirmed": bool(player.fleet_confirmed),
    }


def _ship_payload(ship: Ship) -> dict:
    """Serialise a ship together with the cells it occupies.

    [wingman: REQ-2 REQ-14]
    """
    cells = ship.occupied_cells()
    return {
        "id": ship.id,
        "length": ship.length,
        "row": ship.row,
        "col": ship.col,
        "orientation": _enum_value(ship.orientation),
        "sunk": bool(ship.sunk),
        "cells": [
            {"row": cell.row, "col": cell.col, "label": cell.label()} for cell in cells
        ],
    }


def _attack_payload(attack: Attack) -> dict:
    """Serialise a recorded attack for the attack history.

    [wingman: REQ-7 REQ-18]
    """
    created_at = attack.created_at
    return {
        "id": attack.id,
        "attacker_id": attack.attacker_id,
        "target_player_id": attack.target_player_id,
        "row": attack.row,
        "col": attack.col,
        "label": Coordinate(attack.row, attack.col).label(),
        "result": _enum_value(attack.result),
        "created_at": created_at.isoformat() if created_at is not None else None,
    }


def _player_name(players: list[Player], player_id: int | None) -> str | None:
    """Return the display name of the player with ``player_id``.

    [wingman: REQ-13]
    """
    if player_id is None:
        return None
    for player in players:
        if player.id == player_id:
            return player.name
    return None


def _to_orientation(value: str | Orientation) -> Orientation:
    """Convert the textual orientation sent by the browser into an enum member.

    [wingman: REQ-2 REQ-25]
    """
    if isinstance(value, Orientation):
        return value
    if not isinstance(value, str):
        raise _ApiError(400, "Orientation must be HORIZONTAL or VERTICAL")
    normalised = value.strip().upper()
    if normalised in {"HORIZONTAL", "H", "ROW", "ACROSS"}:
        return Orientation.HORIZONTAL
    if normalised in {"VERTICAL", "V", "COLUMN", "DOWN"}:
        return Orientation.VERTICAL
    raise _ApiError(400, "Orientation must be HORIZONTAL or VERTICAL")


async def _read_json(request: Request) -> dict[str, Any]:
    """Read the request body as a JSON object, tolerating an empty body.

    [wingman: REQ-25]
    """
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _ApiError(400, "Request body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise _ApiError(400, "Request body must be a JSON object")
    return data


def _text(
    body: dict[str, Any],
    request: Request,
    keys: Iterable[str],
    default: str = "",
) -> str:
    """Read a textual field from the JSON body, falling back to the query string.

    [wingman: REQ-25]
    """
    for key in keys:
        if key in body:
            value = body[key]
            if value is None:
                return default
            return value if isinstance(value, str) else str(value)
    for key in keys:
        value = request.query_params.get(key)
        if value is not None:
            return value
    return default


def _coerce_int(value: Any, key: str) -> int:
    """Convert ``value`` into an integer or raise a clear 400 error.

    [wingman: REQ-25]
    """
    if isinstance(value, bool):
        raise _ApiError(400, f"Field '{key}' must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as exc:
            raise _ApiError(400, f"Field '{key}' must be an integer") from exc
    raise _ApiError(400, f"Field '{key}' must be an integer")


def _int_field(body: dict[str, Any], request: Request, keys: Iterable[str]) -> int:
    """Read an integer field from the JSON body, falling back to the query string.

    [wingman: REQ-25]
    """
    key_list = list(keys)
    for key in key_list:
        if key in body:
            return _coerce_int(body[key], key)
    for key in key_list:
        value = request.query_params.get(key)
        if value is not None:
            return _coerce_int(value, key)
    raise _ApiError(400, f"Missing required field '{key_list[0]}'")


def _token_from(request: Request, body: dict[str, Any] | None = None) -> str:
    """Extract the player token from the body, the query string or a header.

    [wingman: REQ-14 REQ-28]
    """
    if body:
        for key in ("token", "player_token", "playerToken"):
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
    for key in ("token", "player_token"):
        value = request.query_params.get(key)
        if value:
            return value
    for header in ("x-player-token", "x-token", "authorization"):
        value = request.headers.get(header)
        if value:
            if header == "authorization" and value.lower().startswith("bearer "):
                return value[7:].strip()
            return value
    return ""


def _construct(factory: Any, *arguments: Any) -> Any:
    """Instantiate ``factory`` trying the argument lists from longest to shortest.

    [wingman: REQ-23]
    """
    last_error: TypeError | None = None
    for count in range(len(arguments), -1, -1):
        try:
            return factory(*arguments[:count])
        except TypeError as exc:
            last_error = exc
    raise RuntimeError(f"Could not construct {factory!r}: {last_error}")


def _build_default_service() -> GameService:
    """Build a service wired to a SQLite database taken from the environment.

    [wingman: REQ-15 REQ-23]
    """
    from battleships_hot_seat.repositories import (
        AttackRepository,
        GameRepository,
        StatisticsRepository,
    )
    from battleships_hot_seat.services import GameRules

    database_path = os.environ.get("BATTLESHIPS_DB_PATH", "battleships.db")
    connection = sqlite3.connect(database_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    game_repository = _construct(GameRepository, connection, database_path)
    attack_repository = _construct(AttackRepository, connection, database_path)
    statistics_repository = _construct(StatisticsRepository, connection, database_path)
    rules = _construct(GameRules, 8, [2, 3, 3, 4, 5])
    return _construct(
        GameService,
        game_repository,
        attack_repository,
        rules,
        statistics_repository,
    )


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


class GameController:
    """FastAPI router exposing the REST endpoints of the battleships game.

    [wingman: class:GameController REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-12 REQ-13 REQ-14 REQ-16 REQ-18 REQ-20 REQ-25 REQ-26 REQ-27 REQ-28 REQ-31 REQ-32]
    """

    def __init__(self, game_service: GameService | None = None) -> None:
        """Store the application service and build the router with all endpoints.

        [wingman: REQ-1 REQ-25]
        """
        self._game_service = (
            game_service if game_service is not None else _build_default_service()
        )
        self.router = APIRouter(tags=["games"])
        self._register_routes()

    # -- public API --------------------------------------------------------

    def create_game(self, player1_name: str, player2_name: str) -> dict:
        """Create a game and return its id plus both players with their tokens.

        [wingman: REQ-1 REQ-20 REQ-27]
        """
        game = self._game_service.create_game(player1_name, player2_name)
        players = self._players(game.id)
        return {
            "game_id": game.id,
            "id": game.id,
            "status": _enum_value(game.status),
            "current_player": _player_name(players, game.current_player_id),
            "players": [_player_payload(player) for player in players],
        }

    def get_game(self, game_id: str) -> dict:
        """Return the token-free public game state, or raise 'Game not found'.

        [wingman: REQ-6 REQ-13 REQ-16 REQ-18 REQ-26]
        """
        return self._public(game_id)

    def get_own_board(self, game_id: str, token: str) -> dict:
        """Return the caller's own ships, enforcing the token and the handover.

        [wingman: REQ-6 REQ-14 REQ-28]
        """
        return self._game_service.get_own_board(game_id, token)

    def place_ship(
        self,
        game_id: str,
        token: str,
        length: int,
        row: int,
        col: int,
        orientation: str,
    ) -> dict:
        """Place one ship of the caller's fleet and return the updated fleet.

        [wingman: REQ-2 REQ-4 REQ-5 REQ-25 REQ-26]
        """
        ship = self._game_service.place_ship(
            game_id,
            token,
            int(length),
            int(row),
            int(col),
            _to_orientation(orientation),
        )
        player = self._game_service.authenticate(game_id, token)
        ships = self._game_repository().find_ships(player.id)
        return {
            **self._public(game_id),
            "ship": _ship_payload(ship),
            "ships": [_ship_payload(item) for item in ships],
        }

    def move_ship(
        self,
        game_id: str,
        token: str,
        ship_id: int,
        row: int,
        col: int,
        orientation: str,
    ) -> dict:
        """Move a placed ship of the caller's fleet to a new position.

        [wingman: REQ-2 REQ-5 REQ-25]
        """
        ship = self._game_service.move_ship(
            game_id,
            token,
            int(ship_id),
            int(row),
            int(col),
            _to_orientation(orientation),
        )
        player = self._game_service.authenticate(game_id, token)
        ships = self._game_repository().find_ships(player.id)
        return {
            **self._public(game_id),
            "ship": _ship_payload(ship),
            "ships": [_ship_payload(item) for item in ships],
        }

    def auto_place(self, game_id: str, token: str) -> dict:
        """Replace the caller's fleet with a randomly generated valid fleet.

        [wingman: REQ-3 REQ-5 REQ-26]
        """
        ships = self._game_service.auto_place_fleet(game_id, token)
        return {
            **self._public(game_id),
            "ships": [_ship_payload(ship) for ship in ships],
        }

    def confirm_fleet(self, game_id: str, token: str) -> dict:
        """Lock the caller's fleet and advance the placement phase.

        [wingman: REQ-5 REQ-26 REQ-27]
        """
        game = self._game_service.confirm_fleet(game_id, token)
        return self._with_handover(game.id)

    def confirm_handover(self, game_id: str, token: str) -> dict:
        """Clear the pending handover for the incoming player.

        [wingman: REQ-6 REQ-16 REQ-26 REQ-28]
        """
        game = self._game_service.confirm_handover(game_id, token)
        return self._with_handover(game.id)

    def attack(self, game_id: str, token: str, row: int, col: int) -> dict:
        """Resolve an attack in the battle phase and return the new game state.

        [wingman: REQ-7 REQ-8 REQ-9 REQ-25]
        """
        attack = self._game_service.attack(game_id, token, int(row), int(col))
        state = self._with_handover(game_id)
        state["result"] = _enum_value(attack.result)
        state["attack"] = _attack_payload(attack)
        return state

    def new_game(self, game_id: str) -> dict:
        """Create a successor game reusing the two player names.

        [wingman: REQ-12]
        """
        game = self._game_service.start_new_game(game_id)
        players = self._players(game.id)
        return {
            "game_id": game.id,
            "id": game.id,
            "status": _enum_value(game.status),
            "current_player": _player_name(players, game.current_player_id),
            "players": [_player_payload(player) for player in players],
        }

    def get_statistics(self) -> dict:
        """Return the token-free lifetime win totals.

        [wingman: REQ-31 REQ-32]
        """
        return {"players": self._game_service.get_statistics()}

    # -- internals ---------------------------------------------------------

    def _game_repository(self) -> Any:
        """Return the game repository held by the application service.

        [wingman: REQ-15]
        """
        for attribute in ("game_repository", "_game_repository"):
            repository = getattr(self._game_service, attribute, None)
            if repository is not None:
                return repository
        raise RuntimeError("GameService does not expose a game repository")

    def _players(self, game_id: str) -> list[Player]:
        """Load both players of a game ordered by turn order.

        [wingman: REQ-1 REQ-14]
        """
        return self._game_repository().find_players(game_id)

    def _public(self, game_id: str) -> dict:
        """Return the token-free public projection of a game.

        [wingman: REQ-13 REQ-16]
        """
        state = self._game_service.get_public_state(game_id)
        return dict(state) if isinstance(state, dict) else {"state": state}

    def _with_handover(self, game_id: str) -> dict:
        """Return the public state with the handover block the UI expects.

        [wingman: REQ-6 REQ-26]
        """
        state = self._public(game_id)
        pending = bool(state.get("handover_pending"))
        player_name = state.get("handover_player")
        state["handover"] = {"player": player_name} if pending else None
        return state

    def _register_routes(self) -> None:
        """Attach every REST endpoint of the game to :attr:`router`.

        [wingman: REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-12 REQ-13 REQ-14 REQ-16 REQ-18 REQ-26 REQ-27 REQ-28 REQ-31 REQ-32]
        """
        routes: tuple[tuple[str, Any, list[str], str], ...] = (
            ("/api/games", self._create_game_route, ["POST"], "create_game"),
            ("/api/games/{game_id}", self._get_game_route, ["GET"], "get_game"),
            (
                "/api/games/{game_id}/board",
                self._get_own_board_route,
                ["GET"],
                "get_own_board",
            ),
            (
                "/api/games/{game_id}/ships",
                self._place_ship_route,
                ["POST"],
                "place_ship",
            ),
            (
                "/api/games/{game_id}/ships/auto",
                self._auto_place_route,
                ["POST"],
                "auto_place",
            ),
            (
                "/api/games/{game_id}/ships/{ship_id}",
                self._move_ship_route,
                ["PUT"],
                "move_ship",
            ),
            (
                "/api/games/{game_id}/ready",
                self._confirm_fleet_route,
                ["POST"],
                "confirm_fleet",
            ),
            (
                "/api/games/{game_id}/handover",
                self._confirm_handover_route,
                ["POST"],
                "confirm_handover",
            ),
            (
                "/api/games/{game_id}/attacks",
                self._attack_route,
                ["POST"],
                "attack",
            ),
            ("/api/games/{game_id}/new", self._new_game_route, ["POST"], "new_game"),
            ("/api/statistics", self._get_statistics_route, ["GET"], "get_statistics"),
        )
        for path, endpoint, methods, name in routes:
            self.router.add_api_route(path, endpoint, methods=methods, name=name)

    # -- route handlers ----------------------------------------------------

    async def _create_game_route(self, request: Request) -> JSONResponse:
        """Handle ``POST /api/games``.

        [wingman: REQ-1 REQ-20 REQ-25]
        """
        try:
            body = await _read_json(request)
            player1_name = _text(
                body,
                request,
                ("player1_name", "player1", "player_one", "name1", "player1Name"),
            )
            player2_name = _text(
                body,
                request,
                ("player2_name", "player2", "player_two", "name2", "player2Name"),
            )
            payload = self.create_game(player1_name, player2_name)
            return JSONResponse(jsonable_encoder(payload), status_code=201)
        except Exception as exc:  # noqa: BLE001 - mapped to a JSON error body
            return _error_response(exc)

    async def _get_game_route(self, game_id: str) -> JSONResponse:
        """Handle ``GET /api/games/{game_id}``.

        [wingman: REQ-13 REQ-16 REQ-25]
        """
        try:
            return JSONResponse(jsonable_encoder(self.get_game(game_id)))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _get_own_board_route(self, game_id: str, request: Request) -> JSONResponse:
        """Handle ``GET /api/games/{game_id}/board``.

        [wingman: REQ-14 REQ-28 REQ-25]
        """
        try:
            token = _token_from(request)
            return JSONResponse(jsonable_encoder(self.get_own_board(game_id, token)))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _place_ship_route(self, game_id: str, request: Request) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/ships``.

        [wingman: REQ-2 REQ-4 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            length = _int_field(body, request, ("length", "ship_length", "shipLength"))
            row = _int_field(body, request, ("row",))
            col = _int_field(body, request, ("col", "column"))
            orientation = _text(
                body, request, ("orientation", "direction"), default="HORIZONTAL"
            )
            payload = self.place_ship(game_id, token, length, row, col, orientation)
            return JSONResponse(jsonable_encoder(payload))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _move_ship_route(
        self, game_id: str, ship_id: int, request: Request
    ) -> JSONResponse:
        """Handle ``PUT /api/games/{game_id}/ships/{ship_id}``.

        [wingman: REQ-2 REQ-5 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            row = _int_field(body, request, ("row",))
            col = _int_field(body, request, ("col", "column"))
            orientation = _text(
                body, request, ("orientation", "direction"), default="HORIZONTAL"
            )
            payload = self.move_ship(game_id, token, ship_id, row, col, orientation)
            return JSONResponse(jsonable_encoder(payload))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _auto_place_route(self, game_id: str, request: Request) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/ships/auto``.

        [wingman: REQ-3 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            return JSONResponse(jsonable_encoder(self.auto_place(game_id, token)))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _confirm_fleet_route(self, game_id: str, request: Request) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/ready``.

        [wingman: REQ-5 REQ-26 REQ-27 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            return JSONResponse(jsonable_encoder(self.confirm_fleet(game_id, token)))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _confirm_handover_route(
        self, game_id: str, request: Request
    ) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/handover``.

        [wingman: REQ-6 REQ-26 REQ-28 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            return JSONResponse(jsonable_encoder(self.confirm_handover(game_id, token)))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _attack_route(self, game_id: str, request: Request) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/attacks``.

        [wingman: REQ-7 REQ-8 REQ-9 REQ-25]
        """
        try:
            body = await _read_json(request)
            token = _token_from(request, body)
            row = _int_field(body, request, ("row",))
            col = _int_field(body, request, ("col", "column"))
            payload = self.attack(game_id, token, row, col)
            return JSONResponse(jsonable_encoder(payload))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _new_game_route(self, game_id: str) -> JSONResponse:
        """Handle ``POST /api/games/{game_id}/new``.

        [wingman: REQ-12 REQ-25]
        """
        try:
            payload = self.new_game(game_id)
            return JSONResponse(jsonable_encoder(payload), status_code=201)
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)

    async def _get_statistics_route(self) -> JSONResponse:
        """Handle ``GET /api/statistics``.

        [wingman: REQ-31 REQ-32 REQ-25]
        """
        try:
            return JSONResponse(jsonable_encoder(self.get_statistics()))
        except Exception as exc:  # noqa: BLE001
            return _error_response(exc)


# ---------------------------------------------------------------------------
# Module level helpers used by the application entry point
# ---------------------------------------------------------------------------


def build_router(game_service: GameService | None = None) -> APIRouter:
    """Build and return the API router of the battleships game.

    [wingman: REQ-23]
    """
    return GameController(game_service).router


def install_error_handlers(app: FastAPI) -> None:
    """Register JSON error handlers so no stack trace ever reaches the client.

    [wingman: REQ-25]
    """

    @app.exception_handler(HTTPException)
    async def _handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        """Render an ``HTTPException`` as a JSON object with a message field.

        [wingman: REQ-25]
        """
        detail = exc.detail
        message = detail if isinstance(detail, str) else str(detail)
        return JSONResponse({"message": message}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Render a request validation failure as a 400 JSON error body.

        [wingman: REQ-25]
        """
        return JSONResponse({"message": "Invalid request"}, status_code=400)

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        """Render an unexpected failure as a generic 500 JSON error body.

        [wingman: REQ-25]
        """
        return JSONResponse(
            {"message": "An unexpected error occurred"}, status_code=500
        )
