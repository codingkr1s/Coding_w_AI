_WINNING_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2),
    (3, 4, 5),
    (6, 7, 8),
    (0, 3, 6),
    (1, 4, 7),
    (2, 5, 8),
    (0, 4, 8),
    (2, 4, 6),
)


class Game:
    '''One Tic-Tac-Toe game: the nine-square board, whose turn it is, and the game status.

    play_move performs one complete turn so the board, status, winner and current
    player cannot drift apart.

    [wingman: class:Game REQ-1 REQ-10 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9]
    '''

    board: list[str]
    current_player: str
    status: str
    winner: str | None

    def __init__(self) -> None:
        '''Create a new game with an empty board and X to move.

        [wingman: REQ-1 REQ-2]
        '''
        self.board = [''] * 9
        self.current_player = 'X'
        self.status = 'in progress'
        self.winner = None

    def play_move(self, square: int) -> str | None:
        '''Perform one complete turn.

        Reject a square outside 1..9, an occupied square or a finished game with
        the exact inline notice. Otherwise write current_player's mark, set status
        and winner via winning_mark() and is_full(), and switch the player only
        when the game continues. Return None on success.

        [wingman: REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9]
        '''
        if not isinstance(square, int) or isinstance(square, bool) or square < 1 or square > 9:
            return 'Invalid move'
        if self.status != 'in progress':
            return 'The game is over. Press Restart to play again.'
        index = square - 1
        if self.board[index] != '':
            return 'That square is taken'
        self.board[index] = self.current_player
        mark = self.winning_mark()
        if mark is not None:
            self.winner = mark
            self.status = 'won'
            return None
        if self.is_full():
            self.status = 'draw'
            return None
        self.current_player = 'O' if self.current_player == 'X' else 'X'
        return None

    def winning_mark(self) -> str | None:
        '''Return 'X' or 'O' if that mark occupies a full row, column or diagonal, otherwise None.

        [wingman: REQ-8]
        '''
        for a, b, c in _WINNING_LINES:
            mark = self.board[a]
            if mark != '' and mark == self.board[b] == self.board[c]:
                return mark
        return None

    def is_full(self) -> bool:
        '''Return True when all nine squares hold a mark.

        [wingman: REQ-9]
        '''
        return all(cell != '' for cell in self.board)

    def status_text(self) -> str:
        '''Render the status line: X's turn, O's turn, X wins, O wins or Draw.

        [wingman: REQ-2 REQ-8 REQ-9]
        '''
        if self.status == 'won' and self.winner is not None:
            return f'{self.winner} wins'
        if self.status == 'draw':
            return 'Draw'
        return f"{self.current_player}'s turn"

    def reset(self) -> None:
        '''Clear the board, set status to in progress, clear the winner and set X to move.

        [wingman: REQ-10]
        '''
        self.board[:] = [''] * 9
        self.current_player = 'X'
        self.status = 'in progress'
        self.winner = None
