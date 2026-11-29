import pytest

from tic_tac_toe.models import Game


WIN_NOTICE = "The game is over. Press Restart to play again."
TAKEN_NOTICE = "That square is taken"
INVALID_NOTICE = "Invalid move"


def cell(game, square):
    """Return the board entry for a 1-based square number."""
    board = game.board
    if len(board) == 10:
        return board[square]
    return board[square - 1]


def play(game, *squares):
    for square in squares:
        assert game.play_move(square) is None


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_new_game_status_is_x_turn():
    game = Game()
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_first_move_places_x():
    game = Game()
    assert game.play_move(5) is None
    assert cell(game, 5) == "X"


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_move_places_mark_on_empty_square():
    game = Game()
    assert game.play_move(5) is None
    assert cell(game, 5) == "X"
    assert cell(game, 1) == ""


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_turn_switches_to_o_after_x_moves():
    game = Game()
    play(game, 5)
    assert game.status_text() == "O's turn"


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_turn_switches_back_to_x_after_o_moves():
    game = Game()
    play(game, 5, 1)
    assert cell(game, 1) == "O"
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_occupied_square_is_rejected_and_board_unchanged():
    game = Game()
    play(game, 5)
    notice = game.play_move(5)
    assert notice == TAKEN_NOTICE
    assert cell(game, 5) == "X"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 3)
def test_rejected_move_leaves_player_to_move_unchanged():
    game = Game()
    play(game, 5)
    assert game.play_move(5) == TAKEN_NOTICE
    assert game.status_text() == "O's turn"


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_move_after_win_is_rejected_and_board_unchanged():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    assert game.status_text() == "X wins"
    notice = game.play_move(9)
    assert notice == WIN_NOTICE
    assert cell(game, 9) == ""
    assert cell(game, 1) == "X"


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_move_after_end_returns_over_notice():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    assert game.play_move(9) == WIN_NOTICE


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_square_zero_is_rejected():
    game = Game()
    assert game.play_move(0) == INVALID_NOTICE
    assert all(cell(game, n) == "" for n in range(1, 10))


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_row_win_for_x():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    assert game.status_text() == "X wins"


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_diagonal_win_for_o():
    game = Game()
    play(game, 1, 3, 2, 5, 4, 7)
    assert game.status_text() == "O wins"


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 3)
def test_no_move_accepted_after_win():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    assert game.play_move(6) == WIN_NOTICE
    assert cell(game, 6) == ""


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_full_board_without_winner_is_draw():
    game = Game()
    play(game, 1, 2, 3, 5, 4, 7, 9, 6, 8)
    assert game.is_full() is True
    assert game.winning_mark() is None
    assert game.status_text() == "Draw"


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_move_after_draw_is_rejected():
    game = Game()
    play(game, 1, 2, 3, 5, 4, 7, 9, 6, 8)
    assert game.play_move(1) == WIN_NOTICE
    assert cell(game, 1) == "X"


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_reset_clears_the_board():
    game = Game()
    play(game, 1, 2, 3)
    game.reset()
    assert all(cell(game, n) == "" for n in range(1, 10))


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_reset_after_finished_game_returns_to_x_turn():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    assert game.status_text() == "X wins"
    game.reset()
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 3)
def test_first_move_after_reset_is_x():
    game = Game()
    play(game, 1, 4, 2, 5, 3)
    game.reset()
    assert game.play_move(9) is None
    assert cell(game, 9) == "X"
