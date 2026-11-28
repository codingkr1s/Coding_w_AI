import pytest
from fastapi.testclient import TestClient

from tic_tac_toe_web_game.main import create_app
from tic_tac_toe_web_game.repositories import SessionRepository
from tic_tac_toe_web_game.services import GameService


@pytest.fixture
def game_service():
    repo = SessionRepository()
    return GameService(repo)


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_new_or_restarted_game_move_counter_zero(game_service):
    # New game
    session = game_service.get_or_create_game(None)
    assert session.move_count == 0
    
    # Play a move
    session = game_service.make_move(session.session_id, 0)
    assert session.move_count > 0
    
    # Restart game
    restarted_session = game_service.restart_game(session.session_id)
    assert restarted_session.move_count == 0


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_valid_move_increments_move_counter(game_service):
    session = game_service.get_or_create_game(None)
    assert session.move_count == 0
    
    session = game_service.make_move(session.session_id, 4)
    assert session.move_count == 1
    
    session = game_service.make_move(session.session_id, 0)
    assert session.move_count == 2


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 3)
def test_invalid_move_does_not_increment_counter(game_service):
    session = game_service.get_or_create_game(None)
    session = game_service.make_move(session.session_id, 4)
    assert session.move_count == 1
    
    # Try to make an invalid move on the already occupied cell
    with pytest.raises(Exception):
        game_service.make_move(session.session_id, 4)
        
    # Fetch session to verify move count did not increment
    session_after_invalid = game_service.get_or_create_game(session.session_id)
    assert session_after_invalid.move_count == 1


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
@pytest.mark.criterion("REQ-13", 2)
@pytest.mark.criterion("REQ-13", 3)
def test_api_move_counter_flow():
    app = create_app()
    client = TestClient(app)
    
    # Start a new game
    response = client.get("/game")
    assert response.status_code == 200, "Expected /game to return the new game session"
    data = response.json()
    assert data["move_count"] == 0
    session_id = data["session_id"]
    
    # Valid move
    move_resp = client.post("/game/move", params={"session_id": session_id}, json={"position": 1})
    assert move_resp.status_code == 200, "Expected valid move to succeed"
    assert move_resp.json()["move_count"] == 1
    
    # Invalid move (same position)
    inv_resp = client.post("/game/move", params={"session_id": session_id}, json={"position": 1})
    assert inv_resp.status_code >= 400, "Expected invalid move to return a 4xx error"
    
    # Check game state remains unchanged
    get_resp = client.get("/game", params={"session_id": session_id})
    assert get_resp.status_code == 200
    assert get_resp.json()["move_count"] == 1
    
    # Restart
    rst_resp = client.post("/game/reset", params={"session_id": session_id})
    assert rst_resp.status_code == 200, "Expected reset to succeed"
    assert rst_resp.json()["move_count"] == 0
