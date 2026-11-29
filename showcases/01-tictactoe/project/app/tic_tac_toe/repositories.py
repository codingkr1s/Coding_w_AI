"""Session-backed persistence for Tic-Tac-Toe games.

This module converts a :class:`tic_tac_toe.models.Game` to and from the plain,
JSON-safe ``dict`` that is stored in the signed cookie session, including the
move counter.  Each browser session therefore keeps its own independent game,
and a missing, unknown or malformed session payload simply yields a fresh game.

The module only depends on the model layer (never on Flask or on request
objects), so it can be imported in a plain Python interpreter.
"""

from __future__ import annotations

from typing import Any

from tic_tac_toe.models import Board, Game, GameStatus

__all__ = ["GameSessionRepository"]


#: Marks that may legally appear on the board.
_VALID_MARKS: tuple[str, ...] = ("X", "O")

#: Attribute names a model implementation may use for the game's board.
_BOARD_ATTRS: tuple[str, ...] = ("board", "_board", "_Game__board")

#: Attribute names a board implementation may use for its nine cells.
_CELLS_ATTRS: tuple[str, ...] = ("cells", "_cells", "_Board__cells")

#: Attribute names a game implementation may use for the active player.
_PLAYER_ATTRS: tuple[str, ...] = (
    "current_player",
    "_current_player",
    "_Game__current_player",
)

#: Attribute names a game implementation may use for its lifecycle status.
_STATUS_ATTRS: tuple[str, ...] = ("status", "_status", "_Game__status")

#: Attribute names a game implementation may use for the winning mark.
_WINNER_ATTRS: tuple[str, ...] = ("winner", "_winner", "_Game__winner")

#: Attribute names a game implementation may use for its move counter.
_MOVE_COUNT_ATTRS: tuple[str, ...] = (
    "move_count",
    "_move_count",
    "_Game__move_count",
)

#: The winner implied by each lifecycle status.
_EXPECTED_WINNER: dict[GameStatus, str | None] = {
    GameStatus.IN_PROGRESS: None,
    GameStatus.X_WINS: "X",
    GameStatus.O_WINS: "O",
    GameStatus.DRAW: None,
}


def _first_attr(obj: Any, names: tuple[str, ...]) -> Any:
    """Return the value of the first attribute in *names* that *obj* exposes.

    Returns ``None`` when none of the candidate attributes exist.
    """
    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)
    return None


def _set_attr(obj: Any, names: tuple[str, ...], value: Any) -> bool:
    """Assign *value* to the first existing attribute in *names*.

    Returns ``True`` when the assignment succeeded, ``False`` when no
    candidate attribute exists or every candidate is read-only.
    """
    for name in names:
        if not hasattr(obj, name):
            continue
        try:
            setattr(obj, name, value)
        except AttributeError:
            continue
        return True
    return False


def _board_of(game: Game) -> Board | None:
    """Return the board owned by *game*, or ``None`` when it cannot be found."""
    board = _first_attr(game, _BOARD_ATTRS)
    return board if board is not None else None


def _cells_of(board: Board) -> list[str | None]:
    """Return the nine cells of *board* as a plain list.

    Raises:
        ValueError: when the board does not expose a nine-element cell list.
    """
    cells = _first_attr(board, _CELLS_ATTRS)
    if not isinstance(cells, (list, tuple)):
        raise ValueError("The board does not expose a list of cells.")
    if len(cells) != 9:
        raise ValueError("The board must contain exactly nine cells.")
    return list(cells)


def _set_cells(board: Board, cells: list[str | None]) -> bool:
    """Write *cells* into *board*, replacing or mutating its cell storage."""
    for name in _CELLS_ATTRS:
        if not hasattr(board, name):
            continue
        try:
            setattr(board, name, list(cells))
        except AttributeError:
            continue
        return True
    # Fallback: the cell list may be exposed through a read-only property, so
    # mutate the existing list in place instead.
    try:
        existing = _first_attr(board, _CELLS_ATTRS)
    except Exception:  # pragma: no cover - defensive only
        return False
    if isinstance(existing, list):
        existing[:] = list(cells)
        return True
    return False


class GameSessionRepository:
    """Convert a :class:`Game` to and from the signed cookie session payload.

    The repository stores a small, JSON-safe dictionary describing the board,
    the active player, the lifecycle status, the winner and the move counter.
    Loading is defensive: an absent, unknown or malformed payload produces a
    brand new game with X to move and a zero move counter, which satisfies the
    session-recovery requirement.

    [wingman: class:GameSessionRepository REQ-15 REQ-18 REQ-26 REQ-28 REQ-29 REQ-30]
    """

    def load_game(self, session_data: dict | None) -> Game:
        """Rebuild a :class:`Game` from the session dict, including its move counter.

        A fresh game is returned when *session_data* is absent, is not a
        mapping, or is malformed in any way (wrong cell count, unknown mark,
        unknown status, inconsistent winner or invalid move counter).  No
        exception escapes to the caller, so an expired or unknown cookie never
        breaks the page.

        [wingman: REQ-15 REQ-18 REQ-26 REQ-30]
        """
        game = Game()
        if not isinstance(session_data, dict):
            return game

        try:
            cells, current_player, status, winner, move_count = self._parse(
                session_data
            )
        except (KeyError, TypeError, ValueError):
            return Game()

        board = _board_of(game)
        if board is None:
            return Game()
        if not _set_cells(board, cells):
            return Game()
        if not _set_attr(game, _PLAYER_ATTRS, current_player):
            return Game()
        if not _set_attr(game, _STATUS_ATTRS, status):
            return Game()
        if not _set_attr(game, _WINNER_ATTRS, winner):
            return Game()
        if not _set_attr(game, _MOVE_COUNT_ATTRS, move_count):
            return Game()
        return game

    def dump_game(self, game: Game) -> dict:
        """Serialize *game* into a JSON-safe dict for the signed cookie session.

        The payload includes the move counter so that a reload preserves it.

        Raises:
            ValueError: when *game* is missing or its state is not a valid
                Tic-Tac-Toe position that could be restored later.

        [wingman: REQ-15 REQ-26 REQ-28 REQ-29 REQ-30]
        """
        if game is None:
            raise ValueError("Cannot serialize a missing game.")

        board = _board_of(game)
        if board is None:
            raise ValueError("The game does not expose a board.")

        cells = _cells_of(board)
        for value in cells:
            if value is not None and value not in _VALID_MARKS:
                raise ValueError(f"Invalid mark on the board: {value!r}.")

        current_player = _first_attr(game, _PLAYER_ATTRS)
        if current_player not in _VALID_MARKS:
            raise ValueError(f"Invalid current player: {current_player!r}.")

        status = _first_attr(game, _STATUS_ATTRS)
        if not isinstance(status, GameStatus):
            raise ValueError(f"Invalid game status: {status!r}.")

        winner = _first_attr(game, _WINNER_ATTRS)
        if winner is not None and winner not in _VALID_MARKS:
            raise ValueError(f"Invalid winner: {winner!r}.")
        expected_winner = _EXPECTED_WINNER[status]
        if winner is None:
            winner = expected_winner
        elif winner != expected_winner:
            raise ValueError(
                f"Winner {winner!r} contradicts the game status {status.name}."
            )

        move_count = _first_attr(game, _MOVE_COUNT_ATTRS)
        if not isinstance(move_count, int) or isinstance(move_count, bool):
            raise ValueError(f"Invalid move count: {move_count!r}.")
        if not 0 <= move_count <= 9:
            raise ValueError(f"Move count out of range: {move_count!r}.")

        return {
            "board": list(cells),
            "current_player": current_player,
            "status": status.name,
            "winner": winner,
            "move_count": move_count,
        }

    def _parse(
        self, session_data: dict
    ) -> tuple[list[str | None], str, GameStatus, str | None, int]:
        """Validate a session payload and return its normalised components.

        Raises:
            ValueError: when any part of the payload is malformed.

        [wingman: REQ-15 REQ-18 REQ-26 REQ-30]
        """
        raw_cells = session_data.get("board")
        if not isinstance(raw_cells, (list, tuple)) or len(raw_cells) != 9:
            raise ValueError("The stored board must be a list of nine cells.")

        cells: list[str | None] = []
        for value in raw_cells:
            if value is None:
                cells.append(None)
            elif isinstance(value, str) and value in _VALID_MARKS:
                cells.append(value)
            else:
                raise ValueError(f"Invalid stored mark: {value!r}.")

        raw_move_count = session_data.get("move_count")
        if not isinstance(raw_move_count, int) or isinstance(raw_move_count, bool):
            raise ValueError(f"Invalid stored move count: {raw_move_count!r}.")
        if not 0 <= raw_move_count <= 9:
            raise ValueError(
                f"Stored move count out of range: {raw_move_count!r}."
            )

        current_player = session_data.get("current_player")
        if current_player not in _VALID_MARKS:
            raise ValueError(f"Invalid stored current player: {current_player!r}.")

        raw_status = session_data.get("status")
        if not isinstance(raw_status, str):
            raise ValueError(f"Invalid stored status: {raw_status!r}.")
        try:
            status = GameStatus[raw_status]
        except KeyError as exc:
            raise ValueError(f"Unknown stored status: {raw_status!r}.") from exc

        winner = session_data.get("winner")
        if winner is not None and winner not in _VALID_MARKS:
            raise ValueError(f"Invalid stored winner: {winner!r}.")
        expected_winner = _EXPECTED_WINNER[status]
        if winner is None:
            winner = expected_winner
        elif winner != expected_winner:
            raise ValueError(
                f"Stored winner {winner!r} contradicts the stored status {status.name}."
            )

        return cells, current_player, status, winner, raw_move_count
