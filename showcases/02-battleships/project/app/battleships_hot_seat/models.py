"""Domain types for the battleships hot-seat game.

This module is the lowest layer of the application: it imports nothing from the
repository, service or controller layers (REQ-22).
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


def _utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class GameStatus(Enum):
    """Lifecycle status of a game session.

    [wingman: class:GameStatus REQ-1 REQ-11 REQ-27]
    """

    PLACING = "placing"
    BATTLE = "battle"
    FINISHED = "finished"


class Orientation(Enum):
    """Direction in which a ship extends from its start cell.

    [wingman: class:Orientation REQ-2]
    """

    HORIZONTAL = "HORIZONTAL"
    VERTICAL = "VERTICAL"


class AttackResult(Enum):
    """Outcome of a resolved attack.

    [wingman: class:AttackResult REQ-7]
    """

    HIT = "HIT"
    MISS = "MISS"


@dataclass(frozen=True)
class Coordinate:
    """An immutable zero-based board coordinate with board-bounds and display helpers.

    [wingman: class:Coordinate REQ-4 REQ-8 REQ-18 REQ-25]
    """

    row: int
    col: int

    def is_on_board(self, board_size: int) -> bool:
        """Return True when both row and col lie within ``0..board_size-1``.

        [wingman: REQ-4 REQ-8]
        """
        if not isinstance(board_size, int) or board_size <= 0:
            raise ValueError("board_size must be a positive integer")
        return 0 <= self.row < board_size and 0 <= self.col < board_size

    def label(self) -> str:
        """Return a human-readable label such as ``'C4'`` used in messages and history.

        [wingman: REQ-18 REQ-25]
        """
        if self.row < 0 or self.row > 25:
            raise ValueError("Row is outside the labelable range")
        return f"{chr(ord('A') + self.row)}{self.col + 1}"


class Ship:
    """A placed ship of a player's fleet, anchored at a start cell with an orientation and a length.

    The ``sunk`` flag is recomputed after every attack and persisted.

    [wingman: class:Ship REQ-2 REQ-10 REQ-11 REQ-14]
    """

    def __init__(
        self,
        id: int = 0,
        player_id: int = 0,
        length: int = 0,
        row: int = 0,
        col: int = 0,
        orientation: Orientation = Orientation.HORIZONTAL,
        sunk: bool = False,
    ) -> None:
        """Create a ship anchored at ``(row, col)`` extending in ``orientation``.

        [wingman: REQ-2]
        """
        if not isinstance(length, int) or length < 1:
            raise ValueError("Ship length must be a positive integer")
        if not isinstance(row, int) or not isinstance(col, int):
            raise ValueError("Ship coordinates must be integers")
        if not isinstance(orientation, Orientation):
            raise ValueError("orientation must be an Orientation value")
        self.id: int = id
        self.player_id: int = player_id
        self.length: int = length
        self.row: int = row
        self.col: int = col
        self.orientation: Orientation = orientation
        self.sunk: bool = bool(sunk)

    def occupied_cells(self) -> list[Coordinate]:
        """Return all board cells covered by this ship, derived from start cell, length and orientation.

        [wingman: REQ-10 REQ-14]
        """
        if self.orientation is Orientation.HORIZONTAL:
            return [Coordinate(self.row, self.col + offset) for offset in range(self.length)]
        return [Coordinate(self.row + offset, self.col) for offset in range(self.length)]

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"Ship(id={self.id!r}, player_id={self.player_id!r}, length={self.length!r}, "
            f"row={self.row!r}, col={self.col!r}, orientation={self.orientation!r}, "
            f"sunk={self.sunk!r})"
        )


class Attack:
    """A recorded attack by one player on one cell of the opponent's board, with its resolved result.

    [wingman: class:Attack REQ-7 REQ-18 REQ-24]
    """

    def __init__(
        self,
        id: int = 0,
        game_id: str = "",
        attacker_id: int = 0,
        target_player_id: int = 0,
        row: int = 0,
        col: int = 0,
        result: AttackResult = AttackResult.MISS,
        created_at: datetime | None = None,
    ) -> None:
        """Create an attack record for the given cell and result.

        [wingman: REQ-7]
        """
        if not isinstance(row, int) or not isinstance(col, int):
            raise ValueError("Attack coordinates must be integers")
        if not isinstance(result, AttackResult):
            raise ValueError("result must be an AttackResult value")
        self.id: int = id
        self.game_id: str = game_id
        self.attacker_id: int = attacker_id
        self.target_player_id: int = target_player_id
        self.row: int = row
        self.col: int = col
        self.result: AttackResult = result
        self.created_at: datetime = created_at if created_at is not None else _utcnow()

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"Attack(id={self.id!r}, game_id={self.game_id!r}, attacker_id={self.attacker_id!r}, "
            f"target_player_id={self.target_player_id!r}, row={self.row!r}, col={self.col!r}, "
            f"result={self.result!r})"
        )


class WinRecord:
    """A single lifetime-win credit for the winner of a finished game.

    [wingman: class:WinRecord REQ-30 REQ-31 REQ-33]
    """

    def __init__(
        self,
        id: int = 0,
        game_id: str = "",
        player_name: str = "",
        created_at: datetime | None = None,
    ) -> None:
        """Create a win record for ``game_id`` credited to ``player_name``.

        [wingman: REQ-30 REQ-33]
        """
        if not isinstance(player_name, str):
            raise ValueError("Player name must be a string")
        self.id: int = id
        self.game_id: str = game_id
        self.player_name: str = player_name.strip()
        self.created_at: datetime = created_at if created_at is not None else _utcnow()

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"WinRecord(id={self.id!r}, game_id={self.game_id!r}, "
            f"player_name={self.player_name!r})"
        )


class Player:
    """One of the two participants of a game, identified by a secret token and ordered by entry sequence.

    [wingman: class:Player REQ-1 REQ-5 REQ-14 REQ-17 REQ-20 REQ-28]
    """

    def __init__(
        self,
        id: int = 0,
        game_id: str = "",
        name: str = "",
        token: str = "",
        turn_order: int = 0,
        fleet_confirmed: bool = False,
    ) -> None:
        """Create a player belonging to ``game_id`` with the given secret token.

        [wingman: REQ-1 REQ-20]
        """
        if not isinstance(name, str):
            raise ValueError("Player name must be a string")
        if not isinstance(token, str) or not token:
            raise ValueError("Player token must be a non-empty string")
        self.id: int = id
        self.game_id: str = game_id
        self.name: str = name
        self._token: str = token
        self.turn_order: int = turn_order
        self.fleet_confirmed: bool = bool(fleet_confirmed)
        # Composition: a player owns ships and launches attacks.
        self.ships: list[Ship] = []
        self.attacks: list[Attack] = []

    @property
    def token(self) -> str:
        """Return the player's secret token (read-only accessor for the private attribute).

        [wingman: REQ-14 REQ-20 REQ-28]
        """
        return self._token

    def verify_token(self, token: str) -> bool:
        """Constant-time comparison of the supplied token with the stored player token.

        [wingman: REQ-14 REQ-17]
        """
        if not isinstance(token, str) or not token:
            return False
        return hmac.compare_digest(self._token.encode("utf-8"), token.encode("utf-8"))

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"Player(id={self.id!r}, game_id={self.game_id!r}, name={self.name!r}, "
            f"turn_order={self.turn_order!r}, fleet_confirmed={self.fleet_confirmed!r})"
        )


class Game:
    """A single game session with two players, a status, the active player and the pending handover.

    [wingman: class:Game REQ-1 REQ-6 REQ-9 REQ-11 REQ-15 REQ-16 REQ-26 REQ-27 REQ-29 REQ-30]
    """

    def __init__(
        self,
        id: str = "",
        status: GameStatus = GameStatus.PLACING,
        current_player_id: int | None = None,
        pending_handover_player_id: int | None = None,
        winner_id: int | None = None,
        created_at: datetime | None = None,
    ) -> None:
        """Create a game session in the given status.

        [wingman: REQ-1 REQ-27]
        """
        if not isinstance(status, GameStatus):
            raise ValueError("status must be a GameStatus value")
        self.id: str = id
        self.status: GameStatus = status
        self.current_player_id: int | None = current_player_id
        self.pending_handover_player_id: int | None = pending_handover_player_id
        self.winner_id: int | None = winner_id
        self.created_at: datetime = created_at if created_at is not None else _utcnow()
        # Composition: a game is played by two players and records attacks.
        self.players: list[Player] = []
        self.attacks: list[Attack] = []
        # Composition: a finished game credits at most one lifetime win.
        self.win_record: WinRecord | None = None

    def is_finished(self) -> bool:
        """Return True when the game status is FINISHED.

        [wingman: REQ-11 REQ-29]
        """
        return self.status is GameStatus.FINISHED

    def is_handover_pending(self) -> bool:
        """Return True when a player must still confirm the handover screen.

        [wingman: REQ-6 REQ-16 REQ-26]
        """
        return self.pending_handover_player_id is not None

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"Game(id={self.id!r}, status={self.status!r}, "
            f"current_player_id={self.current_player_id!r}, "
            f"pending_handover_player_id={self.pending_handover_player_id!r}, "
            f"winner_id={self.winner_id!r})"
        )
