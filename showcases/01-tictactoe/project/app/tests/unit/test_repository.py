import pytest
from tic_tac_toe.models import Game
from tic_tac_toe.repositories import GameSessionRepository


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_load_game_with_no_session_data_returns_fresh_game():
    repo = GameSessionRepository()
    game = repo.load_game(None)
    assert game.status_text() == "X's turn"
    assert game.is_over() is False


@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 1)
def test_dump_and_load_roundtrip_preserves_state():
    repo = GameSessionRepository()
    game = Game()
    game.play_move(1, 1)
    data = repo.dump_game(game)
    assert isinstance(data, dict)
    restored = repo.load_game(data)
    assert restored.status_text() == "O's turn"
    result = restored.play_move(1, 1)
    assert result.accepted is False
    assert result.error_message == "That cell is already taken."


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_load_game_with_malformed_data_returns_fresh_game():
    repo = GameSessionRepository()
    game = repo.load_game({"garbage": True})
    assert game.status_text() == "X's turn"
