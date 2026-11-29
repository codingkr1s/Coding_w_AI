"""SQLite repositories for the battleships hot-seat game.

The module owns the database schema and every SQL statement used by the
application. All queries are parameterised and scoped by game id so that
concurrent games never leak into each other.
"""

from __future__ import annotations

import inspect
import os
import sqlite3
from datetime import datetime
from enum import Enum
from typing import Any

from battleships_hot_seat.models import (
    Attack,
    AttackResult,
    Game,
    GameStatus,
    Orientation,
    Player,
    Ship,
    WinRecord,
)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    current_player_id INTEGER,
    pending_handover_player_id INTEGER,
    winner_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    name TEXT NOT NULL,
    token TEXT NOT NULL,
    turn_order INTEGER NOT NULL,
    fleet_confirmed INTEGER NOT NULL DEFAULT 0,
    UNIQUE (game_id, turn_order),
    FOREIGN KEY (game_id) REFERENCES games (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL,
    length INTEGER NOT NULL,
    "row" INTEGER NOT NULL,
    "col" INTEGER NOT NULL,
    orientation TEXT NOT NULL,
    sunk INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (player_id) REFERENCES players (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS attacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    attacker_id INTEGER NOT NULL,
    target_player_id INTEGER NOT NULL,
    "row" INTEGER NOT NULL,
    "col" INTEGER NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (game_id, target_player_id, "row", "col"),
    FOREIGN KEY (game_id) REFERENCES games (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS win_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL UNIQUE,
    player_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_players_game ON players (game_id);
CREATE INDEX IF NOT EXISTS idx_ships_player ON ships (player_id);
CREATE INDEX IF NOT EXISTS idx_attacks_game ON attacks (game_id);
CREATE INDEX IF NOT EXISTS idx_win_records_player ON win_records (player_name);
"""


# ---------------------------------------------------------------------------
# Small helpers shared by both repositories
# ---------------------------------------------------------------------------


def _build(cls: type, **values: Any) -> Any:
    """Instantiate ``cls`` with the subset of ``values`` its constructor accepts."""
    try:
        signature = inspect.signature(cls)
    except (TypeError, ValueError):
        return cls(**values)

    parameters = signature.parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return cls(**values)

    kwargs = {name: value for name, value in values.items() if name in parameters}
    for name, parameter in parameters.items():
        if name in kwargs:
            continue
        if parameter.default is inspect.Parameter.empty and parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            if name in ("players", "attacks", "ships"):
                kwargs[name] = []
    return cls(**kwargs)


def _set_attr(obj: Any, name: str, value: Any) -> None:
    """Assign ``name`` on ``obj`` even when the object is a frozen dataclass."""
    try:
        setattr(obj, name, value)
    except AttributeError:
        object.__setattr__(obj, name, value)


def _enum_to_db(value: Any) -> Any:
    """Convert an enum member to the text stored in SQLite."""
    if isinstance(value, Enum):
        raw = value.value
        return raw if isinstance(raw, str) else value.name
    return value


def _enum_from_db(enum_cls: type[Enum], raw: Any) -> Any:
    """Convert a stored text value back into an enum member."""
    if raw is None:
        return None
    if isinstance(raw, enum_cls):
        return raw
    try:
        return enum_cls(raw)
    except ValueError:
        pass
    try:
        return enum_cls[raw]
    except KeyError:
        pass
    text = str(raw)
    for member in enum_cls:
        if str(member.value).lower() == text.lower() or member.name.lower() == text.lower():
            return member
    raise ValueError(f"{raw!r} is not a valid {enum_cls.__name__}")


def _datetime_to_db(value: datetime | None) -> str | None:
    """Serialise a datetime for storage."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _datetime_from_db(value: Any) -> datetime | None:
    """Parse a stored datetime value."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _player_token(player: Player) -> str:
    """Return the secret token of a player regardless of its attribute name."""
    for attribute in ("token", "_token"):
        value = getattr(player, attribute, None)
        if value is not None:
            return value
    raise AttributeError("Player object does not expose a token")


def _row_to_game(row: sqlite3.Row) -> Game:
    """Map a games row to a :class:`Game` entity."""
    return _build(
        Game,
        id=row["id"],
        status=_enum_from_db(GameStatus, row["status"]),
        current_player_id=row["current_player_id"],
        pending_handover_player_id=row["pending_handover_player_id"],
        winner_id=row["winner_id"],
        created_at=_datetime_from_db(row["created_at"]),
    )


def _row_to_player(row: sqlite3.Row) -> Player:
    """Map a players row to a :class:`Player` entity."""
    token = row["token"]
    return _build(
        Player,
        id=row["id"],
        game_id=row["game_id"],
        name=row["name"],
        token=token,
        _token=token,
        turn_order=row["turn_order"],
        fleet_confirmed=bool(row["fleet_confirmed"]),
    )


def _row_to_ship(row: sqlite3.Row) -> Ship:
    """Map a ships row to a :class:`Ship` entity."""
    return _build(
        Ship,
        id=row["id"],
        player_id=row["player_id"],
        length=row["length"],
        row=row["row"],
        col=row["col"],
        orientation=_enum_from_db(Orientation, row["orientation"]),
        sunk=bool(row["sunk"]),
    )


def _row_to_attack(row: sqlite3.Row) -> Attack:
    """Map an attacks row to an :class:`Attack` entity."""
    return _build(
        Attack,
        id=row["id"],
        game_id=row["game_id"],
        attacker_id=row["attacker_id"],
        target_player_id=row["target_player_id"],
        row=row["row"],
        col=row["col"],
        result=_enum_from_db(AttackResult, row["result"]),
        created_at=_datetime_from_db(row["created_at"]),
    )


def _row_to_win_record(row: sqlite3.Row) -> WinRecord:
    """Map a win_records row to a :class:`WinRecord` entity."""
    return _build(
        WinRecord,
        id=row["id"],
        game_id=row["game_id"],
        player_name=row["player_name"],
        created_at=_datetime_from_db(row["created_at"]),
    )


# ---------------------------------------------------------------------------
# GameRepository
# ---------------------------------------------------------------------------


class GameRepository:
    """SQLite persistence for games, players and ships.

    Every query is scoped by game id so that concurrently existing games stay
    independent of each other.

    [wingman: class:GameRepository REQ-1 REQ-10 REQ-11 REQ-14 REQ-15 REQ-16 REQ-17 REQ-2 REQ-26 REQ-3 REQ-5 REQ-6 REQ-9]
    """

    def __init__(
        self,
        connection: sqlite3.Connection | None = None,
        db_path: str | None = None,
    ) -> None:
        """Create the repository and ensure the SQLite schema exists.

        [wingman: REQ-15]
        """
        if connection is None:
            path = db_path or os.environ.get("BATTLESHIPS_DB", "battleships.db")
            connection = sqlite3.connect(path, check_same_thread=False)
        self._connection = connection
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()

    def _create_schema(self) -> None:
        """Create all tables and indexes when they do not exist yet."""
        self._connection.executescript(_SCHEMA)

    def create(self, game: Game, players: list[Player]) -> Game:
        """Insert the game row and its player rows in one transaction.

        [wingman: REQ-1 REQ-15]
        """
        created_at = game.created_at or datetime.utcnow()
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO games (
                    id, status, current_player_id, pending_handover_player_id,
                    winner_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    game.id,
                    _enum_to_db(game.status),
                    game.current_player_id,
                    game.pending_handover_player_id,
                    game.winner_id,
                    _datetime_to_db(created_at),
                ),
            )
            for player in players:
                cursor = self._connection.execute(
                    """
                    INSERT INTO players (game_id, name, token, turn_order, fleet_confirmed)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        game.id,
                        player.name,
                        _player_token(player),
                        player.turn_order,
                        int(bool(player.fleet_confirmed)),
                    ),
                )
                _set_attr(player, "id", cursor.lastrowid)
                _set_attr(player, "game_id", game.id)
        return game

    def find_by_id(self, game_id: str) -> Game | None:
        """Load a game by id or return ``None`` when the id is unknown.

        [wingman: REQ-15 REQ-16]
        """
        row = self._connection.execute(
            "SELECT * FROM games WHERE id = ?", (game_id,)
        ).fetchone()
        if row is None:
            return None
        return _row_to_game(row)

    def find_players(self, game_id: str) -> list[Player]:
        """Load both players of a game ordered by turn order.

        [wingman: REQ-14 REQ-17]
        """
        rows = self._connection.execute(
            "SELECT * FROM players WHERE game_id = ? ORDER BY turn_order, id",
            (game_id,),
        ).fetchall()
        return [_row_to_player(row) for row in rows]

    def save_game(self, game: Game) -> None:
        """Update the mutable game fields of an existing game.

        [wingman: REQ-6 REQ-9 REQ-11 REQ-15 REQ-26]
        """
        cursor = self._connection.execute(
            """
            UPDATE games
               SET status = ?,
                   current_player_id = ?,
                   pending_handover_player_id = ?,
                   winner_id = ?
             WHERE id = ?
            """,
            (
                _enum_to_db(game.status),
                game.current_player_id,
                game.pending_handover_player_id,
                game.winner_id,
                game.id,
            ),
        )
        self._connection.commit()
        if cursor.rowcount == 0:
            raise ValueError(f"Game {game.id!r} not found")

    def save_player(self, player: Player) -> None:
        """Update the mutable player fields, notably ``fleet_confirmed``.

        [wingman: REQ-5]
        """
        cursor = self._connection.execute(
            """
            UPDATE players
               SET name = ?,
                   token = ?,
                   turn_order = ?,
                   fleet_confirmed = ?
             WHERE id = ?
            """,
            (
                player.name,
                _player_token(player),
                player.turn_order,
                int(bool(player.fleet_confirmed)),
                player.id,
            ),
        )
        self._connection.commit()
        if cursor.rowcount == 0:
            raise ValueError(f"Player {player.id!r} not found")

    def save_ship(self, ship: Ship) -> Ship:
        """Insert or update a ship row and return it with its generated id.

        [wingman: REQ-2 REQ-5 REQ-10 REQ-15]
        """
        if not getattr(ship, "id", None):
            cursor = self._connection.execute(
                """
                INSERT INTO ships (player_id, length, "row", "col", orientation, sunk)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    ship.player_id,
                    ship.length,
                    ship.row,
                    ship.col,
                    _enum_to_db(ship.orientation),
                    int(bool(ship.sunk)),
                ),
            )
            _set_attr(ship, "id", cursor.lastrowid)
        else:
            cursor = self._connection.execute(
                """
                UPDATE ships
                   SET player_id = ?,
                       length = ?,
                       "row" = ?,
                       "col" = ?,
                       orientation = ?,
                       sunk = ?
                 WHERE id = ?
                """,
                (
                    ship.player_id,
                    ship.length,
                    ship.row,
                    ship.col,
                    _enum_to_db(ship.orientation),
                    int(bool(ship.sunk)),
                    ship.id,
                ),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Ship {ship.id!r} not found")
        self._connection.commit()
        return ship

    def find_ship(self, ship_id: int) -> Ship | None:
        """Load a single ship by id or return ``None``.

        [wingman: REQ-2 REQ-5]
        """
        row = self._connection.execute(
            "SELECT * FROM ships WHERE id = ?", (ship_id,)
        ).fetchone()
        if row is None:
            return None
        return _row_to_ship(row)

    def delete_ships(self, player_id: int) -> None:
        """Remove all ships of a player, used before auto-placement.

        [wingman: REQ-3]
        """
        self._connection.execute("DELETE FROM ships WHERE player_id = ?", (player_id,))
        self._connection.commit()

    def find_ships(self, player_id: int) -> list[Ship]:
        """Load all ships of a player ordered by id.

        [wingman: REQ-10 REQ-11 REQ-14]
        """
        rows = self._connection.execute(
            "SELECT * FROM ships WHERE player_id = ? ORDER BY id", (player_id,)
        ).fetchall()
        return [_row_to_ship(row) for row in rows]


# ---------------------------------------------------------------------------
# AttackRepository
# ---------------------------------------------------------------------------


class AttackRepository:
    """SQLite persistence for attacks.

    A unique constraint over ``(game_id, target_player_id, row, col)`` prevents
    duplicate attacks at the database level.

    [wingman: class:AttackRepository REQ-10 REQ-18 REQ-24 REQ-7 REQ-8]
    """

    def __init__(
        self,
        connection: sqlite3.Connection | None = None,
        db_path: str | None = None,
    ) -> None:
        """Create the repository and ensure the SQLite schema exists.

        [wingman: REQ-24]
        """
        if connection is None:
            path = db_path or os.environ.get("BATTLESHIPS_DB", "battleships.db")
            connection = sqlite3.connect(path, check_same_thread=False)
        self._connection = connection
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()

    def _create_schema(self) -> None:
        """Create all tables and indexes when they do not exist yet."""
        self._connection.executescript(_SCHEMA)

    def create(self, attack: Attack) -> Attack:
        """Insert an attack row; uniqueness violations surface as errors.

        [wingman: REQ-7 REQ-24]
        """
        created_at = attack.created_at or datetime.utcnow()
        cursor = self._connection.execute(
            """
            INSERT INTO attacks (
                game_id, attacker_id, target_player_id, "row", "col", result, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attack.game_id,
                attack.attacker_id,
                attack.target_player_id,
                attack.row,
                attack.col,
                _enum_to_db(attack.result),
                _datetime_to_db(created_at),
            ),
        )
        self._connection.commit()
        _set_attr(attack, "id", cursor.lastrowid)
        return attack

    def find_by_game(self, game_id: str) -> list[Attack]:
        """Load all attacks of a game in creation order.

        [wingman: REQ-10 REQ-18]
        """
        rows = self._connection.execute(
            "SELECT * FROM attacks WHERE game_id = ? ORDER BY created_at, id",
            (game_id,),
        ).fetchall()
        return [_row_to_attack(row) for row in rows]

    def exists(self, game_id: str, target_player_id: int, row: int, col: int) -> bool:
        """Return ``True`` when the cell has already been attacked in this game.

        [wingman: REQ-8 REQ-24]
        """
        found = self._connection.execute(
            """
            SELECT 1
              FROM attacks
             WHERE game_id = ?
               AND target_player_id = ?
               AND "row" = ?
               AND "col" = ?
             LIMIT 1
            """,
            (game_id, target_player_id, row, col),
        ).fetchone()
        return found is not None


# ---------------------------------------------------------------------------
# StatisticsRepository
# ---------------------------------------------------------------------------


class StatisticsRepository:
    """SQLite persistence for lifetime win records.

    A unique constraint over ``game_id`` ensures a finished game can be credited
    at most once; totals are aggregated per player name.

    [wingman: class:StatisticsRepository REQ-30 REQ-31 REQ-32 REQ-33]
    """

    def __init__(
        self,
        connection: sqlite3.Connection | None = None,
        db_path: str | None = None,
    ) -> None:
        """Create the repository and ensure the SQLite schema exists.

        [wingman: REQ-31]
        """
        if connection is None:
            path = db_path or os.environ.get("BATTLESHIPS_DB", "battleships.db")
            connection = sqlite3.connect(path, check_same_thread=False)
        self._connection = connection
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()

    def _create_schema(self) -> None:
        """Create all tables and indexes when they do not exist yet."""
        self._connection.executescript(_SCHEMA)

    def record_win(self, game_id: str, player_name: str) -> WinRecord:
        """Insert one win record for the finished game.

        [wingman: REQ-30 REQ-33]
        """
        created_at = datetime.utcnow()
        cursor = self._connection.execute(
            """
            INSERT INTO win_records (game_id, player_name, created_at)
            VALUES (?, ?, ?)
            """,
            (game_id, player_name.strip(), _datetime_to_db(created_at)),
        )
        self._connection.commit()
        return WinRecord(
            id=cursor.lastrowid,
            game_id=game_id,
            player_name=player_name.strip(),
            created_at=created_at,
        )

    def exists_for_game(self, game_id: str) -> bool:
        """Return True when the game already has a win record.

        [wingman: REQ-30 REQ-33]
        """
        found = self._connection.execute(
            "SELECT 1 FROM win_records WHERE game_id = ? LIMIT 1", (game_id,)
        ).fetchone()
        return found is not None

    def find_totals(self) -> list[tuple[str, int]]:
        """Group win records by player name and return totals.

        [wingman: REQ-31 REQ-32]
        """
        rows = self._connection.execute(
            """
            SELECT player_name, COUNT(*) AS wins
              FROM win_records
             GROUP BY player_name
             ORDER BY wins DESC, player_name ASC
            """
        ).fetchall()
        return [(row["player_name"], int(row["wins"])) for row in rows]
