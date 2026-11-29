import pytest
from tic_tac_toe.models import Game


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_new_game_status_is_x_turn():
    game = Game()
    assert game.status_text() == "X's turn"
    assert game.is_over() is False


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_after_x_move_it_is_o_turn():
    game = Game()
    result = game.play_move(1, 1)
    assert result.accepted is True
    assert result.error_message is None
    assert game.status_text() == "O's turn"


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_after_o_move_it_is_x_turn():
    game = Game()
    game.play_move(1, 1)
    result = game.play_move(2, 2)
    assert result.accepted is True
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_occupied_cell_rejected_with_message():
    game = Game()
    game.play_move(1, 1)
    result = game.play_move(1, 1)
    assert result.accepted is False
    assert result.error_message == "That cell is already taken."
    assert game.status_text() == "O's turn"


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 2)
def test_missing_coordinates_rejected():
    game = Game()
    result = game.play_move(None, None)
    assert result.accepted is False
    assert result.error_message == "Please choose a cell."
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 2)
def test_out_of_range_move_rejected_with_message():
    game = Game()
    result = game.play_move(4, 1)
    assert result.accepted is False
    assert result.error_message == "That cell is outside the board."
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_move_after_game_over_rejected_with_message():
    game = Game()
    for row, col in [(1, 1), (2, 1), (1, 2), (2, 2), (1, 3)]:
        game.play_move(row, col)
    assert game.is_over() is True
    result = game.play_move(2, 3)
    assert result.accepted is False
    assert result.error_message == "The game is over. Press Restart to play again."
    assert game.status_text() == "X wins"


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_horizontal_win_detected():
    game = Game()
    for row, col in [(1, 1), (2, 1), (1, 2), (2, 2), (1, 3)]:
        game.play_move(row, col)
    assert game.status_text() == "X wins"
    assert game.is_over() is True


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_draw_detected():
    game = Game()
    for row, col in [(1, 1), (2, 2), (1, 3), (3, 1), (2, 1), (3, 3), (2, 3), (1, 2), (3, 2)]:
        game.play_move(row, col)
    assert game.status_text() == "Draw"
    assert game.is_over() is True


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_restart_resets_to_x_turn():
    game = Game()
    game.play_move(1, 1)
    game.play_move(2, 2)
    game.restart()
    assert game.status_text() == "X's turn"
    assert game.is_over() is False
