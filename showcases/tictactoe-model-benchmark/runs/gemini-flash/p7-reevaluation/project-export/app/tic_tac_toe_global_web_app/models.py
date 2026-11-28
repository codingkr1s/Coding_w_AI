from enum import Enum
from dataclasses import dataclass, field


class GameStatus(Enum):
    """
    Represents the current state of a match.

    [wingman: class:GameStatus REQ-1]
    """
    PLAYING = "PLAYING"
    X_WINS = "X_WINS"
    O_WINS = "O_WINS"
    DRAW = "DRAW"


@dataclass
class Game:
    """
    Core entity holding the 3x3 grid, turn state, and move counter.

    [wingman: class:Game REQ-1 REQ-7 REQ-12]
    """
    board: list[list[str | None]] = field(default_factory=lambda: [[None for _ in range(3)] for _ in range(3)])
    current_player: str = "X"
    status: GameStatus = GameStatus.PLAYING
    move_count: int = 0
