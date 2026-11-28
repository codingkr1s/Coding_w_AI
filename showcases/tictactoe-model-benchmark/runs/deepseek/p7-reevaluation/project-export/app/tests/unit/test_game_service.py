"""Game rules exercised without the HTTP layer: REQ-2, REQ-3, REQ-4, REQ-5, REQ-6, REQ-7, REQ-9, REQ-13."""

import pytest

from tic_tac_toe_web_game.models import GameStatus
from tic_tac_toe_web_game.services import GameService

WIN_X_TOP_ROW = [0, 3, 1, 4, 2]        # X: 0,1,2 ; O: 3,4
WIN_O_COLUMN_TWO = [0, 1, 3, 4, 8, 7]  # X: 0,3,8 ; O: 1,4,7
DRAW = [0, 4, 8, 2, 6, 3, 5, 7, 1]


def play(service, cells):
    for cell in cells:
        assert service.place_mark(str(cell)) is None


def is_empty(board):
    return all(not str(cell).strip() for cell in board)


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_place_mark_writes_current_mark_into_cell():
    service = GameService()
    assert service.place_mark("0") is None

    game = service.get_game()
    assert game.board[0] == "X"
    assert sum(1 for cell in game.board if str(cell).strip()) == 1


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_turn_switches_after_accepted_move():
    service = GameService()
    assert service.get_game().current_mark == "X"

    assert service.place_mark("0") is None
    assert service.get_game().current_mark == "O"


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_turn_switches_back_to_x():
    service = GameService()
    service.place_mark("0")
    service.place_mark("4")
    assert service.get_game().current_mark == "X"


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 3)
def test_marks_are_recorded_in_play_order():
    service = GameService()
    play(service, [0, 4, 8])

    game = service.get_game()
    assert game.board[0] == "X"
    assert game.board[4] == "O"
    assert game.board[8] == "X"


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_occupied_cell_returns_exact_error_message():
    service = GameService()
    assert service.place_mark("0") is None
    assert service.place_mark("0") == "That cell is already taken."


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_occupied_cell_leaves_state_unchanged():
    service = GameService()
    service.place_mark("0")
    before = list(service.get_game().board)

    service.place_mark("0")

    game = service.get_game()
    assert game.board == before
    assert game.board[0] == "X"
    assert game.current_mark == "O"
    assert game.status is GameStatus.IN_PROGRESS


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_move_after_win_returns_exact_error_message():
    service = GameService()
    play(service, WIN_X_TOP_ROW)

    game = service.get_game()
    assert game.status is GameStatus.X_WINS
    before = list(game.board)

    assert service.place_mark("8") == "The game has ended. Press Restart to play again."
    assert service.get_game().board == before


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_move_after_draw_leaves_state_unchanged():
    service = GameService()
    play(service, DRAW)

    game = service.get_game()
    assert game.status is GameStatus.DRAW
    before = list(game.board)

    assert service.place_mark("0") is not None

    after = service.get_game()
    assert after.board == before
    assert after.status is GameStatus.DRAW


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_detects_x_win_on_row():
    service = GameService()
    play(service, WIN_X_TOP_ROW)

    game = service.get_game()
    assert game.status is GameStatus.X_WINS
    assert sorted(game.winning_line) == [0, 1, 2]


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_detects_o_win_on_column():
    service = GameService()
    play(service, WIN_O_COLUMN_TWO)

    game = service.get_game()
    assert game.status is GameStatus.O_WINS
    assert sorted(game.winning_line) == [1, 4, 7]


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 3)
def test_detects_x_win_on_diagonal():
    service = GameService()
    play(service, [0, 1, 4, 2, 8])

    game = service.get_game()
    assert game.status is GameStatus.X_WINS
    assert sorted(game.winning_line) == [0, 4, 8]


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_detects_draw():
    service = GameService()
    play(service, DRAW)

    game = service.get_game()
    assert game.status is GameStatus.DRAW
    assert all(str(cell).strip() for cell in game.board)


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_draw_has_no_winning_line():
    service = GameService()
    play(service, DRAW)
    assert not service.get_game().winning_line


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_restart_resets_the_game():
    service = GameService()
    play(service, WIN_X_TOP_ROW)

    service.restart()

    game = service.get_game()
    assert is_empty(game.board)
    assert game.current_mark == "X"
    assert game.status is GameStatus.IN_PROGRESS


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_restart_clears_winning_line():
    service = GameService()
    play(service, WIN_X_TOP_ROW)

    service.restart()

    assert not service.get_game().winning_line
    assert service.get_game().status is GameStatus.IN_PROGRESS


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_non_numeric_cell_is_rejected():
    service = GameService()
    assert service.place_mark("abc") == "Invalid move."
    assert is_empty(service.get_game().board)
    assert service.get_game().current_mark == "X"


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_out_of_range_cell_is_rejected():
    service = GameService()
    assert service.place_mark("9") == "Invalid move."
    assert is_empty(service.get_game().board)
    assert service.get_game().current_mark == "X"


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 3)
def test_missing_cell_is_rejected():
    service = GameService()
    assert service.place_mark(None) == "Invalid move."
    assert is_empty(service.get_game().board)
    assert service.get_game().current_mark == "X"
