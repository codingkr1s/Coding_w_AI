"""Pure domain types for the Tic-Tac-Toe game.

This module contains the game rules only. It has no dependency on Flask, on
HTTP request objects or on any other layer of the application (REQ-24).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

BOARD_SIZE = 3


class GameStatus(enum.Enum):
    """Lifecycle state of a game: in progress, won by X, won by O, or drawn.

    [wingman: class:GameStatus REQ-10 REQ-13 REQ-14]
    """

    IN_PROGRESS = "IN_PROGRESS"
    X_WINS = "X_WINS"
    O_WINS = "O_WINS"
    DRAW = "DRAW"


@dataclass
class MoveResult:
    """Outcome of a move attempt.

    Carries whether the move was accepted and, when it was not, the inline
    error message that the page must show.

    [wingman: class:MoveResult REQ-5 REQ-11 REQ-16 REQ-27]
    """

    accepted: bool
    error_message: str | None = None


class Board:
    """The 3x3 grid of nine cells.

    Pure data structure with no framework dependency; holds marks and answers
    questions about lines and fullness. Coordinates are 1-based: row and col
    are each in the range 1..3.

    [wingman: class:Board REQ-1 REQ-3 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-12 REQ-27]
    """

    def __init__(self) -> None:
        """Create an empty 3x3 board.

        [wingman: REQ-1]
        """
        self._cells: list[str | None] = [None] * (BOARD_SIZE * BOARD_SIZE)

    def _index(self, row: int, col: int) -> int:
        """Return the flat list index for 1-based row/col coordinates.

        [wingman: REQ-3]
        """
        return (row - 1) * BOARD_SIZE + (col - 1)

    def cell_at(self, row: int, col: int) -> str | None:
        """Return the mark in the given cell, or None when the cell is empty.

        [wingman: REQ-1 REQ-3]
        """
        if not self.is_within_bounds(row, col):
            return None
        return self._cells[self._index(row, col)]

    def is_within_bounds(self, row: int, col: int) -> bool:
        """Return True when the coordinates address a cell inside the 3x3 board.

        [wingman: REQ-27]
        """
        if not isinstance(row, int) or not isinstance(col, int):
            return False
        return 1 <= row <= BOARD_SIZE and 1 <= col <= BOARD_SIZE

    def is_empty(self, row: int, col: int) -> bool:
        """Return True when the addressed cell is inside the board and contains no mark.

        [wingman: REQ-5 REQ-27]
        """
        if not self.is_within_bounds(row, col):
            return False
        return self._cells[self._index(row, col)] is None

    def place_mark(self, row: int, col: int, mark: str) -> bool:
        """Write the mark into the addressed cell.

        Returns False when the cell is out of range or already occupied.

        [wingman: REQ-3 REQ-5 REQ-27]
        """
        if not self.is_within_bounds(row, col):
            return False
        if not self.is_empty(row, col):
            return False
        self._cells[self._index(row, col)] = mark
        return True

    def winning_mark(self) -> str | None:
        """Return the mark that occupies a complete row, column or diagonal.

        Returns None when no line is complete.

        [wingman: REQ-6 REQ-7 REQ-8]
        """
        lines: list[tuple[tuple[int, int], ...]] = []
        # Rows
        for row in range(1, BOARD_SIZE + 1):
            lines.append(tuple((row, col) for col in range(1, BOARD_SIZE + 1)))
        # Columns
        for col in range(1, BOARD_SIZE + 1):
            lines.append(tuple((row, col) for row in range(1, BOARD_SIZE + 1)))
        # Diagonals
        lines.append(tuple((i, i) for i in range(1, BOARD_SIZE + 1)))
        lines.append(tuple((i, BOARD_SIZE + 1 - i) for i in range(1, BOARD_SIZE + 1)))

        for line in lines:
            marks = [self._cells[self._index(row, col)] for row, col in line]
            first = marks[0]
            if first is not None and all(mark == first for mark in marks):
                return first
        return None

    def is_full(self) -> bool:
        """Return True when all nine cells contain a mark.

        [wingman: REQ-9]
        """
        return all(cell is not None for cell in self._cells)

    def reset(self) -> None:
        """Clear all nine cells back to empty.

        [wingman: REQ-12]
        """
        self._cells = [None] * (BOARD_SIZE * BOARD_SIZE)


class Game:
    """One game of Tic-Tac-Toe.

    Owns the board, tracks whose turn it is and how many accepted moves have
    been played, validates moves, detects win/draw and locks itself once
    finished. Pure Python, no web framework imports.

    [wingman: class:Game REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-12 REQ-13 REQ-14 REQ-16 REQ-24 REQ-27 REQ-28 REQ-29 REQ-30]
    """

    def __init__(self) -> None:
        """Create a fresh game with an empty board, X to move and no moves played.

        [wingman: REQ-2 REQ-30]
        """
        self._board: Board = Board()
        self._current_player: str = "X"
        self._status: GameStatus = GameStatus.IN_PROGRESS
        self._winner: str | None = None
        self._move_count: int = 0

    def play_move(self, row: int | None, col: int | None) -> MoveResult:
        """Validate and apply a move for the current player.

        Checks in order: missing coordinates, game already over, out-of-range
        cell, occupied cell. On a valid move the mark is placed, the move
        counter is incremented, win/draw is detected and the turn alternates or
        the game locks.

        [wingman: REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-16 REQ-27 REQ-28]
        """
        if row is None or col is None:
            return MoveResult(accepted=False, error_message="Please choose a cell.")

        if self.is_over():
            return MoveResult(
                accepted=False,
                error_message="The game is over. Press Restart to play again.",
            )

        if not self._board.is_within_bounds(row, col):
            return MoveResult(
                accepted=False, error_message="That cell is outside the board."
            )

        if not self._board.is_empty(row, col):
            return MoveResult(
                accepted=False, error_message="That cell is already taken."
            )

        placed = self._board.place_mark(row, col, self._current_player)
        if not placed:  # Defensive: the checks above should have caught this.
            return MoveResult(
                accepted=False, error_message="That cell is already taken."
            )

        self._move_count += 1

        winning = self._board.winning_mark()
        if winning is not None:
            self._winner = winning
            self._status = (
                GameStatus.X_WINS if winning == "X" else GameStatus.O_WINS
            )
        elif self._board.is_full():
            self._status = GameStatus.DRAW
        else:
            self._current_player = "O" if self._current_player == "X" else "X"

        return MoveResult(accepted=True, error_message=None)

    def is_over(self) -> bool:
        """Return True once the game has been won or drawn.

        [wingman: REQ-10 REQ-11]
        """
        return self._status is not GameStatus.IN_PROGRESS

    def restart(self) -> None:
        """Clear the board, reset the status, reset the move counter and give the first move back to X.

        [wingman: REQ-12 REQ-30]
        """
        self._board.reset()
        self._current_player = "X"
        self._status = GameStatus.IN_PROGRESS
        self._winner = None
        self._move_count = 0

    def status_text(self) -> str:
        """Return the status line text for the current game state.

        One of "X's turn", "O's turn", "X wins", "O wins" or "Draw".

        [wingman: REQ-13 REQ-14]
        """
        if self._status is GameStatus.X_WINS:
            return "X wins"
        if self._status is GameStatus.O_WINS:
            return "O wins"
        if self._status is GameStatus.DRAW:
            return "Draw"
        return f"{self._current_player}'s turn"

    def get_move_count(self) -> int:
        """Return the number of accepted moves in the current game.

        The value ranges from 0 to 9.

        [wingman: REQ-28 REQ-29 REQ-30]
        """
        return self._move_count
