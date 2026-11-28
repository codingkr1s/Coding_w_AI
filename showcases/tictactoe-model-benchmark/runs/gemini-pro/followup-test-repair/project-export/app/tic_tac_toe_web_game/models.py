import enum
from datetime import datetime, timezone
from dataclasses import dataclass


class PlayerSymbol(enum.Enum):
    """
    Represents the content of a cell and the players.
    [wingman: class:PlayerSymbol REQ-1 REQ-2]
    """
    X = "X"
    O = "O"
    EMPTY = "EMPTY"


class GameStatus(enum.Enum):
    """
    Represents the current state of the game.
    [wingman: class:GameStatus REQ-5 REQ-6]
    """
    IN_PROGRESS = "IN_PROGRESS"
    X_WON = "X_WON"
    O_WON = "O_WON"
    DRAW = "DRAW"


@dataclass
class GameSession:
    """
    Holds the state and enforces rules for a single game session.
    [wingman: class:GameSession REQ-1 REQ-11 REQ-12 REQ-13 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-8]
    """
    session_id: str
    board: list[str]
    current_turn: str
    status: str
    last_activity: datetime
    move_count: int

    def apply_move(self, position: int) -> None:
        """
        Validates the square, places the mark, determines win or draw, switches the turn, and increments the move counter only when the game continues.
        [wingman: GameSession.apply_move REQ-13 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6]
        """
        self.last_activity = datetime.now(timezone.utc)
        
        if self.status != GameStatus.IN_PROGRESS.value:
            raise ValueError("Game is not in progress")
        
        if not (0 <= position < 9):
            raise ValueError("Position must be between 0 and 8")
        
        if self.board[position] != PlayerSymbol.EMPTY.value:
            raise ValueError("Cell is already occupied")

        self.board[position] = self.current_turn
        self.move_count += 1

        win_lines = [
            [0, 1, 2], [3, 4, 5], [6, 7, 8],  # Horizontal
            [0, 3, 6], [1, 4, 7], [2, 5, 8],  # Vertical
            [0, 4, 8], [2, 4, 6]              # Diagonal
        ]

        won = any(
            self.board[line[0]] == self.current_turn and
            self.board[line[1]] == self.current_turn and
            self.board[line[2]] == self.current_turn
            for line in win_lines
        )

        if won:
            if self.current_turn == PlayerSymbol.X.value:
                self.status = GameStatus.X_WON.value
            else:
                self.status = GameStatus.O_WON.value
        elif all(cell != PlayerSymbol.EMPTY.value for cell in self.board):
            self.status = GameStatus.DRAW.value
        else:
            self.current_turn = (
                PlayerSymbol.O.value 
                if self.current_turn == PlayerSymbol.X.value 
                else PlayerSymbol.X.value
            )


@dataclass
class MoveRequest:
    """
    Data Transfer Object for submitting a move.
    [wingman: class:MoveRequest REQ-3]
    """
    position: int
