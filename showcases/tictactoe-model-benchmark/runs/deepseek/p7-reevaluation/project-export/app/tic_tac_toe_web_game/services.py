"""Game rules for the single shared Tic-Tac-Toe game.

This module deliberately contains no web-framework imports so that it can be
imported and unit tested in a plain Python interpreter (REQ-16).  The
:class:`GameService` owns the one shared :class:`Game` instance, validates
moves, alternates turns, detects wins and draws, counts accepted moves, and
resets the board.
"""

from __future__ import annotations

from tic_tac_toe_web_game.models import Game, GameStatus

__all__ = ["GameService"]

#: Number of cells on the board (3 x 3, row-major order).
BOARD_SIZE = 9

#: Exact inline error wording required by the acceptance criteria.
INVALID_MOVE_ERROR = "Invalid move."
OCCUPIED_CELL_ERROR = "That cell is already taken."
GAME_OVER_ERROR = "The game has ended. Press Restart to play again."

#: Every three-in-a-row line on a 3 x 3 board, in row-major cell indices.
WINNING_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2),
    (3, 4, 5),
    (6, 7, 8),
    (0, 3, 6),
    (1, 4, 7),
    (2, 5, 8),
    (0, 4, 8),
    (2, 4, 6),
)


class GameService:
    """Pure game-rules service that owns the single shared game.

    The service validates and applies moves, alternates the active mark,
    detects wins and draws, increments the visible move counter for accepted
    moves, and restarts the game.  It never touches the HTTP layer: it returns
    an exact inline error message (or ``None`` on success) and lets the
    controller decide how to present it.

    [wingman: class:GameService REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-12 REQ-13 REQ-19 REQ-20]
    """

    def __init__(self) -> None:
        """Create the service together with its single shared, fresh game.

        [wingman: REQ-12 REQ-9 REQ-20]
        """
        self._game: Game = Game()
        self._game.reset()

    def get_game(self) -> Game:
        """Return the single shared game state for rendering.

        [wingman: REQ-1 REQ-10 REQ-12 REQ-20]
        """
        return self._game

    def place_mark(self, cell: str | None) -> str | None:
        """Validate and apply a move for the active mark.

        Returns the exact inline error message when the cell identifier is
        missing, non-numeric or outside 0-8 (``"Invalid move."``), when the
        game has already been won or drawn
        (``"The game has ended. Press Restart to play again."``) or when the
        target cell already holds a mark (``"That cell is already taken."``).
        Returns ``None`` when the move was accepted; in that case the board,
        the status, the active mark and the move counter have been updated.

        [wingman: REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-13 REQ-20]
        """
        index = self._parse_cell(cell)
        if index is None:
            return INVALID_MOVE_ERROR

        if self._game.status != GameStatus.IN_PROGRESS:
            return GAME_OVER_ERROR

        if self._is_occupied(index):
            return OCCUPIED_CELL_ERROR

        mark = self._game.current_mark
        self._game.set_mark(index, mark)
        self._game.increment_move_count()

        winning_line = self._find_winning_line(mark)
        if winning_line is not None:
            self._game.set_winner(winning_line, mark)
            return None

        if self._is_full():
            self._game.set_draw()
            return None

        self._game.switch_turn()
        return None

    def restart(self) -> None:
        """Reset the shared game to a fresh empty board with X to move.

        [wingman: REQ-9 REQ-12 REQ-20]
        """
        self._game.reset()

    # ------------------------------------------------------------------
    # Internal helpers (not part of the public contract)
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_cell(cell: str | None) -> int | None:
        """Convert a raw form value into a board index, or ``None`` if invalid.

        [wingman: REQ-13]
        """
        if cell is None or isinstance(cell, bool):
            return None

        if isinstance(cell, int):
            index = cell
        else:
            text = str(cell).strip()
            if not text:
                return None
            if not text.lstrip("+-").isdigit():
                return None
            try:
                index = int(text)
            except ValueError:  # pragma: no cover - defensive
                return None

        if 0 <= index < BOARD_SIZE:
            return index
        return None

    def _is_occupied(self, index: int) -> bool:
        """Return ``True`` when the given cell already holds a mark.

        [wingman: REQ-4]
        """
        board = self._game.board
        if index >= len(board):
            return False
        value = board[index]
        if value is None:
            return False
        return str(value).strip() != ""

    def _find_winning_line(self, mark: str) -> list[int] | None:
        """Return the three cell indices of a completed line, or ``None``.

        [wingman: REQ-6 REQ-8]
        """
        board = self._game.board
        for first, second, third in WINNING_LINES:
            if board[first] == mark and board[second] == mark and board[third] == mark:
                return [first, second, third]
        return None

    def _is_full(self) -> bool:
        """Return ``True`` when every cell on the board holds a mark.

        [wingman: REQ-7]
        """
        return all(self._is_occupied(index) for index in range(BOARD_SIZE))
