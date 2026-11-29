"""FastAPI HTTP and WebSocket controllers for BlockWorld 2D.

The controllers translate JSON messages coming from the browser client into
calls on the service layer and broadcast the resulting state back to every
connected player.  The server is the sole authority for block state,
inventories and crafting results (REQ-34).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from blockworld_2d.client_core import CLIENT_CORE_JS
from blockworld_2d.client_render import CLIENT_RENDER_JS
from blockworld_2d.client_shell import CLIENT_SHELL_HTML
from blockworld_2d.client_ui import CLIENT_UI_JS
from blockworld_2d.models import BlockType, Hotbar, ItemType, Player, Position, Recipe
from blockworld_2d.services import CraftingService, PlayerService, WorldClock, WorldService

logger = logging.getLogger(__name__)

DEFAULT_SEED = 12345
SEED_ENV_VAR = "BLOCKWORLD_SEED"


# ---------------------------------------------------------------------------
# Support helpers (module private)
# ---------------------------------------------------------------------------
def _seed_from_env() -> int:
    """Read the world seed from the environment, falling back to the default.

    [wingman: REQ-36]
    """
    raw = os.environ.get(SEED_ENV_VAR)
    if raw is None or raw.strip() == "":
        logger.info("BLOCKWORLD_SEED is unset, using default seed %s", DEFAULT_SEED)
        return DEFAULT_SEED
    try:
        seed = int(raw.strip())
    except ValueError as exc:
        raise ValueError(
            "Environment variable " + SEED_ENV_VAR + " must be an integer, got " + repr(raw)
        ) from exc
    logger.info("Using world seed %s from %s", seed, SEED_ENV_VAR)
    return seed


def _world_dimensions(world: Any) -> tuple[int, int]:
    """Determine the grid size of a world through its public bounds check.

    [wingman: REQ-41]
    """
    width = 0
    while world.in_bounds(width, 0):
        width += 1
    height = 0
    while world.in_bounds(0, height):
        height += 1
    if width == 0 or height == 0:
        raise ValueError("World reports an empty grid")
    return width, height


def _serialise_grid(world: Any) -> tuple[int, int, list[list[str]]]:
    """Serialise the full block grid for the join payload.

    Every cell is written as the block type's lowercase enum value
    (``BlockType.value``), never the enum member name.

    [wingman: REQ-41]
    """
    width, height = _world_dimensions(world)
    grid = [[world.block_at(x, y).value for x in range(width)] for y in range(height)]
    return width, height, grid


def _jsonable(value: Any) -> Any:
    """Convert model objects into plain JSON serialisable structures.

    Block and item types are always serialised as their lowercase enum value
    (``BlockType.value`` / ``ItemType.value``), never the enum member name.

    [wingman: REQ-28]
    """
    if isinstance(value, Position):
        return {"x": value.x, "y": value.y}
    if isinstance(value, (BlockType, ItemType)):
        return value.value
    if isinstance(value, dict):
        return {
            (key.value if isinstance(key, (BlockType, ItemType)) else str(key)): _jsonable(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    snapshot = getattr(value, "snapshot", None)
    if callable(snapshot):
        return _jsonable(snapshot())
    return str(value)


def _serialise_recipe(recipe: Recipe) -> dict:
    """Serialise one data-defined recipe for the crafting overlay.

    Inputs and output are serialised as ``ItemType.value`` strings.

    [wingman: REQ-37]
    """
    return _jsonable(
        {
            "recipe_id": recipe.recipe_id,
            "inputs": recipe.inputs,
            "output": recipe.output,
            "output_count": recipe.output_count,
        }
    )


async def _await_result(awaitable: Any) -> Any:
    """Await an awaitable produced by an asynchronous websocket.

    [wingman: REQ-28]
    """
    return await awaitable


# ---------------------------------------------------------------------------
# WebSocket controller
# ---------------------------------------------------------------------------
class GameWebSocketController:
    """FastAPI WebSocket endpoint translating JSON messages into service calls.

    Wire-format rule: every block or item type sent to a client is the enum
    VALUE in lowercase (``BlockType.value`` / ``ItemType.value``, e.g. 'air',
    'grass', 'dirt', 'stone', 'wood', 'leaves', 'planks', 'workbench',
    'torch', 'bedrock'), never the enum member NAME.  This applies to the
    world_state 'grid', the block_changed 'block', the inventory_update keys
    and the recipe list; all serialisation uses ``.value``.

    [wingman: class:GameWebSocketController REQ-1 REQ-2 REQ-3 REQ-4 REQ-13 REQ-14 REQ-15 REQ-16 REQ-17 REQ-18 REQ-19 REQ-20 REQ-21 REQ-22 REQ-23 REQ-24 REQ-25 REQ-28 REQ-29 REQ-30 REQ-32 REQ-33 REQ-37 REQ-41 REQ-48]
    """

    def __init__(
        self,
        player_service: PlayerService,
        world_service: WorldService,
        crafting_service: CraftingService,
        clock: WorldClock | None = None,
    ) -> None:
        """Store the services the controller delegates to.

        [wingman: REQ-1]
        """
        self._player_service = player_service
        self._world_service = world_service
        self._crafting_service = crafting_service
        self.clock = clock if clock is not None else WorldClock()
        self._connections: dict[str, WebSocket] = {}

    # -- join ---------------------------------------------------------------
    def handle_join(self, websocket: WebSocket, name: str) -> None:
        """Join a player, send the full world state and announce the newcomer.

        The world state is sent directly to the joining player's websocket
        first.  Only afterwards is player_joined broadcast to the other
        connected players, excluding the newcomer.

        The world_state payload carries exactly five keys:

        * ``grid`` - the full 128x64 block grid, serialised cell by cell with
          ``BlockType.value``,
        * ``players`` - the list of connected player snapshots,
        * ``player_state`` - the joining player's own snapshot (name, position
          and inventory, with ``ItemType.value`` keys),
        * ``recipes`` - the recipe list, with ``ItemType.value`` inputs and
          output,
        * ``time_of_day`` - the shared clock position within the day/night
          cycle, from ``WorldClock.time_of_day()``.

        [wingman: REQ-1 REQ-2 REQ-3 REQ-4 REQ-22 REQ-30 REQ-37 REQ-41 REQ-48]
        """
        seed = _seed_from_env()
        world = self._world_service.load_world(seed)
        world_key = self._world_service.current_world_key()

        result = self._player_service.join(name, world_key)
        if not result.ok or result.player is None:
            self._send(websocket, {"type": "error", "message": result.message})
            return

        player = result.player
        self._connections[player.name] = websocket

        _width, _height, grid = _serialise_grid(world)
        recipes = self._crafting_service.list_recipes()

        self._send(
            websocket,
            {
                "type": "world_state",
                "grid": grid,
                "players": [other.snapshot() for other in self._player_service.list_players()],
                "player_state": player.snapshot(),
                "recipes": [_serialise_recipe(recipe) for recipe in recipes],
                "time_of_day": self.clock.time_of_day(),
            },
        )
        self.broadcast(
            {"type": "player_joined", "player": player.snapshot()},
            exclude=player.name,
        )

    # -- movement -----------------------------------------------------------
    def handle_move(self, name: str, x: float, y: float, timestamp: float) -> None:
        """Validate a reported position and broadcast it or send a correction.

        [wingman: REQ-13 REQ-14 REQ-28]
        """
        player = self._player_service.get_player(name)
        if player is None:
            return

        result = self._player_service.update_position(name, x, y, timestamp)
        if not result.ok:
            position = player.position
            self._send_to(
                name,
                {
                    "type": "position_correction",
                    "x": position.x,
                    "y": position.y,
                    "message": result.message,
                },
            )
            return

        self.broadcast({"type": "player_moved", "name": player.name, "x": x, "y": y})

    # -- mining -------------------------------------------------------------
    def handle_mine(self, name: str, x: int, y: int) -> None:
        """Apply a mining click and broadcast the block change or the feedback.

        The block_changed message carries the new block type as
        ``BlockType.value`` ('air'), never ``BlockType.AIR.name``.

        [wingman: REQ-15 REQ-16 REQ-17 REQ-18 REQ-29 REQ-33]
        """
        player = self._player_service.get_player(name)
        if player is None:
            return

        result = self._world_service.mine_block(player, x, y)
        if not result.ok:
            self._send_to(name, {"type": "feedback", "message": result.message})
            return

        self.broadcast(
            {"type": "block_changed", "x": x, "y": y, "block": BlockType.AIR.value}
        )
        self._send_to(
            name,
            {"type": "inventory_update", "inventory": player.inventory.to_dict()},
        )

    # -- placing ------------------------------------------------------------
    def handle_place(self, name: str, x: int, y: int, slot: int) -> None:
        """Resolve the hotbar slot, place the block and broadcast the change.

        The block_changed message carries the placed block type as
        ``BlockType.value`` ('dirt'), never the enum member name.

        [wingman: REQ-19 REQ-20 REQ-21 REQ-29 REQ-33]
        """
        player = self._player_service.get_player(name)
        if player is None:
            return

        item = self._item_for_slot(slot)
        if item is None:
            self._send_to(
                name,
                {"type": "feedback", "message": "You have none of that item left"},
            )
            return

        players = self._player_service.list_players()
        result = self._world_service.place_block(player, x, y, item, players)
        if not result.ok:
            self._send_to(name, {"type": "feedback", "message": result.message})
            return

        self.broadcast(
            {"type": "block_changed", "x": x, "y": y, "block": item.value}
        )
        self._send_to(
            name,
            {"type": "inventory_update", "inventory": player.inventory.to_dict()},
        )

    # -- crafting -----------------------------------------------------------
    def handle_craft(self, name: str, recipe_id: str) -> None:
        """Apply a craft request and return the new inventory or a rejection.

        The inventory_update message uses ``ItemType.value`` strings as keys
        (lowercase), never the enum member names.

        [wingman: REQ-23 REQ-24 REQ-25 REQ-33]
        """
        player = self._player_service.get_player(name)
        if player is None:
            return

        result = self._crafting_service.craft(player, recipe_id)
        if not result.ok:
            self._send_to(name, {"type": "feedback", "message": result.message})
            return

        self._send_to(
            name,
            {"type": "inventory_update", "inventory": player.inventory.to_dict()},
        )

    # -- disconnect ---------------------------------------------------------
    def handle_disconnect(self, name: str) -> None:
        """Remove a disconnected player, save their position and notify others.

        [wingman: REQ-32]
        """
        player = self._player_service.get_player(name)
        self._connections.pop(name, None)
        if player is None:
            return

        self._player_service.leave(name)
        self.broadcast({"type": "player_left", "name": name})

    # -- broadcast ----------------------------------------------------------
    def broadcast(self, message: dict, exclude: str | None = None) -> None:
        """Send a JSON message to every connected player except ``exclude``.

        With ``exclude`` set to None the message goes to everyone.

        [wingman: REQ-28 REQ-29 REQ-33]
        """
        payload = json.dumps(_jsonable(message))
        for name, websocket in list(self._connections.items()):
            if exclude is not None and name == exclude:
                continue
            try:
                self._send_raw(websocket, payload)
            except Exception:  # pragma: no cover - defensive, dead sockets
                logger.exception("Failed to send a message to %s", name)
                self._connections.pop(name, None)

    # -- private helpers ----------------------------------------------------
    def _item_for_slot(self, slot: int) -> ItemType | None:
        """Resolve a hotbar slot index to its item type.

        [wingman: REQ-21]
        """
        try:
            return Hotbar.item_for_slot(slot)
        except TypeError:
            return Hotbar().item_for_slot(slot)

    def _name_for_websocket(self, websocket: WebSocket) -> str | None:
        """Return the display name registered for a websocket, if any.

        [wingman: REQ-1]
        """
        for name, connection in self._connections.items():
            if connection is websocket:
                return name
        return None

    def _send_to(self, name: str, message: dict) -> None:
        """Send a JSON message to a single connected player.

        [wingman: REQ-33]
        """
        websocket = self._connections.get(name)
        if websocket is None:
            return
        self._send(websocket, message)

    def _send(self, websocket: WebSocket, message: dict) -> None:
        """Serialise and send one message on a websocket.

        [wingman: REQ-33]
        """
        self._send_raw(websocket, json.dumps(_jsonable(message)))

    @staticmethod
    def _send_raw(websocket: WebSocket, payload: str) -> None:
        """Send a raw payload, supporting both sync and async websockets.

        [wingman: REQ-33]
        """
        result = websocket.send_text(payload)
        if not inspect.isawaitable(result):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(_await_result(result))
        else:
            loop.create_task(_await_result(result))


# ---------------------------------------------------------------------------
# Page controller
# ---------------------------------------------------------------------------
class PageController:
    """FastAPI HTTP endpoint serving the single-page game client.

    GET / is declared with ``response_class=HTMLResponse`` and returns an
    ``HTMLResponse``, so the response content-type is ``text/html`` (charset
    utf-8) and the browser renders the game page.  It must never return a bare
    ``str``: FastAPI would JSON-serialise the markup (content-type
    application/json, body starting with a quoted "<!DOCTYPE html>\\n...") and
    the browser would show raw text instead of the game.

    The page markup is assembled from four string-constant modules in the
    ``blockworld_2d`` package, moved verbatim out of this module so no module
    exceeds a few hundred lines: ``client_shell.py`` (CLIENT_SHELL_HTML),
    ``client_core.py`` (CLIENT_CORE_JS), ``client_render.py``
    (CLIENT_RENDER_JS) and ``client_ui.py`` (CLIENT_UI_JS).  ``INDEX_HTML``
    concatenates them with the ``<script>`` opening and closing tags, so the
    served page is byte-for-byte identical to the previous single-string
    version.

    [wingman: class:PageController REQ-1 REQ-7 REQ-21 REQ-51 REQ-52 REQ-53 REQ-54]
    """

    def serve_index(self) -> HTMLResponse:
        """Return the HTML page with the start screen and the canvas view.

        The page is served as an ``HTMLResponse`` so GET / responds with
        content-type 'text/html; charset=utf-8'.  The markup is ``INDEX_HTML``,
        assembled by concatenating ``CLIENT_SHELL_HTML``, ``'<script>\\n'``,
        ``CLIENT_CORE_JS``, ``CLIENT_RENDER_JS``, ``CLIENT_UI_JS`` and the
        closing ``'</script>'`` plus body/html tags, all imported from the four
        client modules.

        [wingman: REQ-1 REQ-7 REQ-21 REQ-51 REQ-52 REQ-53 REQ-54]
        """
        return HTMLResponse(content=INDEX_HTML, media_type="text/html")


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------
def create_app(
    player_service: PlayerService,
    world_service: WorldService,
    crafting_service: CraftingService,
) -> FastAPI:
    """Build the FastAPI application wiring the controllers to their services.

    [wingman: REQ-1 REQ-7]
    """
    app = FastAPI(title="BlockWorld 2D")
    controller = GameWebSocketController(player_service, world_service, crafting_service)
    page_controller = PageController()
    app.state.game_controller = controller

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        """Serve the single page game client as HTML.

        [wingman: REQ-1 REQ-7]
        """
        return page_controller.serve_index()

    @app.websocket("/ws")
    async def game_socket(websocket: WebSocket) -> None:
        """Dispatch incoming JSON messages to the game controller.

        [wingman: REQ-1]
        """
        await websocket.accept()
        joined: str | None = None
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": "Malformed message"})
                    )
                    continue
                if not isinstance(message, dict):
                    continue
                kind = message.get("type")
                if kind == "join":
                    controller.handle_join(websocket, str(message.get("name", "")))
                    joined = controller._name_for_websocket(websocket)
                elif kind == "move" and joined is not None:
                    controller.handle_move(
                        joined,
                        float(message.get("x", 0.0)),
                        float(message.get("y", 0.0)),
                        float(message.get("t", time.time())),
                    )
                elif kind == "mine" and joined is not None:
                    controller.handle_mine(
                        joined, int(message.get("x", 0)), int(message.get("y", 0))
                    )
                elif kind == "place" and joined is not None:
                    controller.handle_place(
                        joined,
                        int(message.get("x", 0)),
                        int(message.get("y", 0)),
                        int(message.get("slot", 0)),
                    )
                elif kind == "craft" and joined is not None:
                    controller.handle_craft(joined, str(message.get("recipe_id", "")))
        except WebSocketDisconnect:
            logger.info("Websocket for %s disconnected", joined)
        finally:
            if joined is not None:
                controller.handle_disconnect(joined)

    return app


# ---------------------------------------------------------------------------
# Client page
# ---------------------------------------------------------------------------
INDEX_HTML = (
    CLIENT_SHELL_HTML
    + "<script>\n"
    + CLIENT_CORE_JS
    + CLIENT_RENDER_JS
    + CLIENT_UI_JS
    + "</script>\n</body>\n</html>\n"
)
