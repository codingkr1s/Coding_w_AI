"""Domain types for the shared Tic-Tac-Toe game.

This module holds the mutable game state and its lifecycle status. It is pure
Python and deliberately imports nothing from the web layer or the service
layer (REQ-16).
"""

from __future__ import annotations

import enum

__all__ = ["GameStatus", "Game"]


BOARD_SIZE = 9
VALID_MARKS = ("X", "O")


class GameStatus(enum.Enum):
    """Lifecycle status of the single shared game.

    [wingman: class:GameStatus REQ-6 REQ-7 REQ-10]
    """

    IN_PROGRESS = "IN_PROGRESS"
    X_WINS = "X_WINS"
    O_WINS = "O_WINS"
    DRAW = "DRAW"


class Game:
    """Mutable state of the single shared Tic-Tac-Toe game.

    The board is a flat list of nine cells in row-major order; an empty cell is
    the empty string. ``winning_line`` holds the three cell indices of the
    winning line, or ``None`` while the game is in progress or drawn.
    ``move_count`` tracks the number of accepted moves for the visible move
    counter.

    [wingman: class:Game REQ-2 REQ-3 REQ-6 REQ-7 REQ-8 REQ-9 REQ-20]
    """

    def __init__(self) -> None:
        """Create a fresh game with an empty board and X to move.

        [wingman: REQ-9 REQ-20]
        """
        self.board: list[str] = [""] * BOARD_SIZE
        self.current_mark: str = "X"
        self.status: GameStatus = GameStatus.IN_PROGRESS
        self.winning_line: list[int] | None = None
        self.move_count: int = 0
        self.reset()

    def reset(self) -> None:
        """Reset the board, status, winning line and move counter.

        [wingman: REQ-9 REQ-20]
        """
        self.board = [""] * BOARD_SIZE
        self.current_mark = "X"
        self.status = GameStatus.IN_PROGRESS
        self.winning_line = None
        self.move_count = 0

    def set_mark(self, cell: int, mark: str) -> None:
        """Write the given mark into the given cell index.

        [wingman: REQ-2]
        """
        index = self._validate_cell(cell)
        if mark not in VALID_MARKS:
            raise ValueError(f"Invalid mark: {mark!r}. Expected one of {VALID_MARKS}.")
        if self.board[index] != "":
            raise ValueError(f"Cell {index} is already occupied by {self.board[index]!r}.")
        self.board[index] = mark

    def increment_move_count(self) -> None:
        """Increment the accepted-move counter by one.

        [wingman: REQ-20]
        """
        self.move_count += 1

    def switch_turn(self) -> None:
        """Toggle the active mark between X and O.

        [wingman: REQ-3]
        """
        self.current_mark = "O" if self.current_mark == "X" else "X"

    def set_winner(self, line: list[int], mark: str) -> None:
        """Record the winning mark and the three cell indices forming the winning line.

        [wingman: REQ-6 REQ-8]
        """
        if mark not in VALID_MARKS:
            raise ValueError(f"Invalid winning mark: {mark!r}. Expected one of {VALID_MARKS}.")
        if line is None or len(line) != 3:
            raise ValueError("A winning line must contain exactly three cell indices.")
        indices = [self._validate_cell(cell) for cell in line]
        if len(set(indices)) != 3:
            raise ValueError(f"A winning line must contain three distinct cells, got {indices}.")
        self.winning_line = indices
        self.status = GameStatus.X_WINS if mark == "X" else GameStatus.O_WINS

    def set_draw(self) -> None:
        """Record that the game ended in a draw.

        [wingman: REQ-7]
        """
        self.status = GameStatus.DRAW
        self.winning_line = None

    def _validate_cell(self, cell: int) -> int:
        """Return ``cell`` as an int in 0-8 or raise ``ValueError``.

        [wingman: REQ-2]
        """
        if isinstance(cell, bool) or not isinstance(cell, int):
            raise ValueError(f"Cell index must be an integer, got {cell!r}.")
        if cell < 0 or cell >= BOARD_SIZE:
            raise ValueError(f"Cell index out of range 0-{BOARD_SIZE - 1}: {cell}.")
        return cell
