import pytest

from tic_tac_toe.services import GameService


def cell(game, square):
    board = game.board
    if len(board) == 10:
        return board[square]
    return board[square - 1]


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_new_game_is_empty_and_x_to_move():
    service = GameService()
    game = service.new_game()
    assert all(cell(game, n) == "" for n in range(1, 10))
    assert game.status_text() == "X's turn"


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_missing_square_identifier_is_invalid():
    service = GameService()
    game = service.new_game()
    assert service.apply_move(game, None) == "Invalid move"
    assert all(cell(game, n) == "" for n in range(1, 10))


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 3)
def test_non_numeric_square_identifier_is_invalid():
    service = GameService()
    game = service.new_game()
    assert service.apply_move(game, "abc") == "Invalid move"
    assert all(cell(game, n) == "" for n in range(1, 10))


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_apply_move_places_current_mark():
    service = GameService()
    game = service.new_game()
    assert service.apply_move(game, "5") is None
    assert cell(game, 5) == "X"


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_restart_game_clears_board():
    service = GameService()
    game = service.new_game()
    service.apply_move(game, "1")
    service.apply_move(game, "2")
    restarted = service.restart_game(game)
    assert all(cell(restarted, n) == "" for n in range(1, 10))
    assert restarted.status_text() == "X's turn"
