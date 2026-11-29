"""SQLite persistence for BlockWorld 2D.

Two repositories live here: :class:`WorldRepository` stores the sparse table of
blocks that differ from the generated terrain, and :class:`PlayerRepository`
stores per-player inventory and last position keyed by world and display name.

[wingman: module:blockworld_2d.repositories REQ-30 REQ-38 REQ-39 REQ-41]
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

from blockworld_2d.models import BlockType, Inventory, ItemType, Player, Position

DEFAULT_DB_PATH = "blockworld.db"


# ---------------------------------------------------------------------------
# Support helpers (module private)
# ---------------------------------------------------------------------------


def _block_to_text(block_type: BlockType) -> str:
    """Return the stable text form of a block type used in the database.

    [wingman: REQ-38 REQ-39]
    """
    value = getattr(block_type, "value", None)
    if isinstance(value, str):
        return value
    return block_type.name


def _block_from_text(text: str) -> BlockType:
    """Rebuild a block type from its stored text form.

    [wingman: REQ-41]
    """
    if not isinstance(text, str):
        raise ValueError(f"Stored block type must be text, got {type(text)!r}")
    try:
        return BlockType(text)
    except ValueError:
        pass
    try:
        return BlockType[text.upper()]
    except KeyError as exc:
        raise ValueError(f"Unknown stored block type: {text!r}") from exc


def _item_from_text(text: str) -> ItemType:
    """Rebuild an item type from its stored text form.

    [wingman: REQ-30]
    """
    if not isinstance(text, str):
        raise ValueError(f"Stored item type must be text, got {type(text)!r}")
    try:
        return ItemType(text)
    except ValueError:
        pass
    try:
        return ItemType[text.upper()]
    except KeyError as exc:
        raise ValueError(f"Unknown stored item type: {text!r}") from exc


def _item_to_text(item: ItemType) -> str:
    """Return the stable text form of an item type used in the database.

    [wingman: REQ-30]
    """
    value = getattr(item, "value", None)
    if isinstance(value, str):
        return value
    return item.name


def _position_from_snapshot(value: Any) -> Position:
    """Extract a :class:`Position` from a player snapshot value.

    [wingman: REQ-30 REQ-31]
    """
    if isinstance(value, Position):
        return value
    if isinstance(value, dict):
        try:
            return Position(x=float(value["x"]), y=float(value["y"]))
        except KeyError as exc:
            raise ValueError("Player snapshot position is missing 'x' or 'y'") from exc
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return Position(x=float(value[0]), y=float(value[1]))
    raise ValueError(f"Cannot read a position from player snapshot value {value!r}")


def _inventory_from_snapshot(value: Any) -> Inventory:
    """Extract an :class:`Inventory` from a player snapshot value.

    [wingman: REQ-30]
    """
    if isinstance(value, Inventory):
        return value
    if isinstance(value, dict):
        counts: dict[ItemType, int] = {}
        for key, amount in value.items():
            item = key if isinstance(key, ItemType) else _item_from_text(str(key))
            counts[item] = int(amount)
        return _build_inventory(counts)
    raise ValueError(f"Cannot read an inventory from player snapshot value {value!r}")


def _build_inventory(counts: dict[ItemType, int]) -> Inventory:
    """Create an inventory holding the given item counts.

    [wingman: REQ-30]
    """
    try:
        return Inventory(items=dict(counts))
    except TypeError:
        inventory = Inventory()
        for item, amount in counts.items():
            if amount:
                inventory.add(item, amount)
        return inventory


def _build_player(name: str, position: Position, inventory: Inventory) -> Player:
    """Create a player entity restored from persisted state.

    [wingman: REQ-30 REQ-31]
    """
    try:
        return Player(name=name, position=position, inventory=inventory)
    except TypeError:
        player = Player(name=name, position=position)
        for item, amount in inventory.to_dict().items():
            if amount:
                player.collect(_item_from_text(str(item)), int(amount))
        return player


def _require_world_key(world_key: str) -> str:
    """Validate that a world key is a non-empty string.

    [wingman: REQ-30 REQ-38]
    """
    if not isinstance(world_key, str) or not world_key.strip():
        raise ValueError("world_key must be a non-empty string")
    return world_key


# ---------------------------------------------------------------------------
# WorldRepository
# ---------------------------------------------------------------------------


class WorldRepository:
    """SQLite access for the sparse table of blocks that differ from the generated terrain, keyed by world.

    [wingman: class:WorldRepository REQ-38 REQ-39 REQ-41]
    """

    def __init__(self, connection: sqlite3.Connection | None = None) -> None:
        """Open the SQLite connection used for block changes, or adopt a supplied one.

        [wingman: REQ-38]
        """
        if connection is None:
            db_path = os.environ.get("BLOCKWORLD_DB", DEFAULT_DB_PATH)
            connection = sqlite3.connect(db_path, check_same_thread=False)
        if not isinstance(connection, sqlite3.Connection):
            raise TypeError("connection must be a sqlite3.Connection")
        self._connection: sqlite3.Connection = connection

    def init_schema(self) -> None:
        """Create the block-change table when it does not exist.

        [wingman: REQ-38]
        """
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS world_blocks (
                world_key TEXT NOT NULL,
                x INTEGER NOT NULL,
                y INTEGER NOT NULL,
                block_type TEXT NOT NULL,
                PRIMARY KEY (world_key, x, y)
            )
            """
        )
        self._connection.commit()

    def load_changes(self, world_key: str) -> dict[tuple[int, int], BlockType]:
        """Load every stored block change for the given world to overlay on the generated terrain.

        [wingman: REQ-39 REQ-41]
        """
        key = _require_world_key(world_key)
        rows = self._connection.execute(
            "SELECT x, y, block_type FROM world_blocks WHERE world_key = ?",
            (key,),
        ).fetchall()
        changes: dict[tuple[int, int], BlockType] = {}
        for x, y, block_type in rows:
            changes[(int(x), int(y))] = _block_from_text(block_type)
        return changes

    def save_change(
        self, world_key: str, x: int, y: int, block_type: BlockType
    ) -> None:
        """Upsert one changed cell for the given world and commit before the change is acknowledged.

        [wingman: REQ-38 REQ-39]
        """
        key = _require_world_key(world_key)
        if not isinstance(block_type, BlockType):
            raise TypeError("block_type must be a BlockType")
        if not isinstance(x, int) or isinstance(x, bool):
            raise TypeError("x must be an int")
        if not isinstance(y, int) or isinstance(y, bool):
            raise TypeError("y must be an int")
        self._connection.execute(
            "INSERT INTO world_blocks (world_key, x, y, block_type) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(world_key, x, y) DO UPDATE SET block_type = excluded.block_type",
            (key, x, y, _block_to_text(block_type)),
        )
        self._connection.commit()


# ---------------------------------------------------------------------------
# PlayerRepository
# ---------------------------------------------------------------------------


class PlayerRepository:
    """SQLite access for per-player inventory and last position keyed by world and display name.

    [wingman: class:PlayerRepository REQ-30 REQ-31 REQ-32]
    """

    def __init__(self, connection: sqlite3.Connection | None = None) -> None:
        """Open the SQLite connection used for player state, or adopt a supplied one.

        [wingman: REQ-30]
        """
        if connection is None:
            db_path = os.environ.get("BLOCKWORLD_DB", DEFAULT_DB_PATH)
            connection = sqlite3.connect(db_path, check_same_thread=False)
        if not isinstance(connection, sqlite3.Connection):
            raise TypeError("connection must be a sqlite3.Connection")
        self._connection: sqlite3.Connection = connection

    def init_schema(self) -> None:
        """Create the player-state table when it does not exist.

        [wingman: REQ-30]
        """
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_state (
                world_key TEXT NOT NULL,
                name TEXT NOT NULL COLLATE NOCASE,
                x REAL NOT NULL,
                y REAL NOT NULL,
                inventory TEXT NOT NULL,
                PRIMARY KEY (world_key, name)
            )
            """
        )
        self._connection.commit()

    def load(self, world_key: str, name: str) -> Player | None:
        """Restore a saved player's inventory and last position for the given world.

        [wingman: REQ-30 REQ-31]
        """
        key = _require_world_key(world_key)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        row = self._connection.execute(
            "SELECT name, x, y, inventory FROM player_state "
            "WHERE world_key = ? AND name = ? COLLATE NOCASE",
            (key, name.strip()),
        ).fetchone()
        if row is None:
            return None
        stored_name, x, y, inventory_json = row
        try:
            raw_counts = json.loads(inventory_json) if inventory_json else {}
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Stored inventory for player {stored_name!r} is not valid JSON"
            ) from exc
        if not isinstance(raw_counts, dict):
            raise ValueError(
                f"Stored inventory for player {stored_name!r} is not a JSON object"
            )
        counts: dict[ItemType, int] = {}
        for item_name, amount in raw_counts.items():
            counts[_item_from_text(str(item_name))] = int(amount)
        position = Position(x=float(x), y=float(y))
        inventory = _build_inventory(counts)
        return _build_player(str(stored_name), position, inventory)

    def save(self, world_key: str, player: Player) -> None:
        """Persist inventory counts and last position for the player in the given world.

        [wingman: REQ-30 REQ-32]
        """
        key = _require_world_key(world_key)
        if not isinstance(player, Player):
            raise TypeError("player must be a Player")
        snapshot = player.snapshot()
        if not isinstance(snapshot, dict):
            raise ValueError("Player.snapshot() must return a dict")
        name = snapshot.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Player snapshot is missing a display name")
        position = _position_from_snapshot(snapshot.get("position"))
        inventory = _inventory_from_snapshot(snapshot.get("inventory"))
        counts = {
            str(item): int(amount)
            for item, amount in inventory.to_dict().items()
            if int(amount) != 0
        }
        self._connection.execute(
            "INSERT INTO player_state (world_key, name, x, y, inventory) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(world_key, name) DO UPDATE SET "
            "x = excluded.x, y = excluded.y, inventory = excluded.inventory",
            (key, name.strip(), float(position.x), float(position.y), json.dumps(counts)),
        )
        self._connection.commit()
