import threading
from tic_tac_toe_global_web_app.models import Game, GameStatus


class GameService:
    """
    Business logic for moves, win detection, and state transitions.

    [wingman: class:GameService REQ-2 REQ-3 REQ-4 REQ-5 REQ-11 REQ-7 REQ-12]
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._game = Game(
            board=[[None for _ in range(3)] for _ in range(3)],
            current_player="X",
            status=GameStatus.PLAYING,
            move_count=0
        )

    def get_state(self) -> Game:
        """
        Returns the singleton game instance containing the current board and move count.

        [wingman: REQ-1 REQ-12]
        """
        return self._game

    def execute_move(self, row: int, col: int) -> Game:
        """
        Thread-safe move execution; validates that the cell is empty and the game is active (REQ-5, REQ-11), 
        places the mark (REQ-2), increments the move count (REQ-12), checks for win or draw conditions (REQ-3, REQ-4), 
        and toggles the active player if the game remains in PLAYING status.

        [wingman: REQ-2 REQ-3 REQ-4 REQ-5 REQ-11 REQ-12]
        """
        with self._lock:
            if self._game.status != GameStatus.PLAYING:
                raise ValueError("Game is not in PLAYING state")

            if not (0 <= row < 3 and 0 <= col < 3):
                raise ValueError("Coordinates out of bounds")

            if self._game.board[row][col] is not None:
                raise ValueError("Cell already occupied")

            # Place mark
            self._game.board[row][col] = self._game.current_player
            self._game.move_count += 1

            # Check for win or draw
            if self._check_win(self._game.current_player):
                self._game.status = GameStatus.X_WINS if self._game.current_player == "X" else GameStatus.O_WINS
            elif self._check_draw():
                self._game.status = GameStatus.DRAW
            else:
                # Toggle player only if game continues
                self._game.current_player = "O" if self._game.current_player == "X" else "X"

            return self._game

    def reset(self) -> Game:
        """
        Thread-safe reinitialization of the game board, move count (REQ-12), and state using _lock.

        [wingman: REQ-6 REQ-12]
        """
        with self._lock:
            self._game.board = [[None for _ in range(3)] for _ in range(3)]
            self._game.current_player = "X"
            self._game.status = GameStatus.PLAYING
            self._game.move_count = 0
            return self._game

    def _check_win(self, player: str) -> bool:
        """Helper to check if the specified player has won."""
        b = self._game.board
        # Rows and Columns
        for i in range(3):
            if all(b[i][j] == player for j in range(3)):
                return True
            if all(b[j][i] == player for j in range(3)):
                return True
        # Diagonals
        if all(b[i][i] == player for i in range(3)):
            return True
        if all(b[i][2 - i] == player for i in range(3)):
            return True
        return False

    def _check_draw(self) -> bool:
        """Helper to check if the board is full with no winner."""
        return all(cell is not None for row in self._game.board for cell in row)
