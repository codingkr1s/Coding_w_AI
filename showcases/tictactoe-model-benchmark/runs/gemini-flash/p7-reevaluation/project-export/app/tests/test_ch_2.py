import pytest
from fastapi.testclient import TestClient
from tic_tac_toe_global_web_app.main import create_app
from tic_tac_toe_global_web_app.services import GameService

@pytest.fixture
def client():
    app = create_app()
    return TestClient(app)

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
@pytest.mark.happy_path
def test_move_counter_increments_on_valid_move(client):
    """Given a valid move is made, when the board updates, then the move counter increments by 1 and is displayed in the UI."""
    # Initial state
    response = client.get("/state")
    assert response.status_code == 200
    assert response.json()["move_count"] == 0
    
    # First move
    response = client.post("/move", params={"row": 0, "col": 0})
    assert response.status_code == 200
    assert response.json()["move_count"] == 1
    
    # Second move
    response = client.post("/move", params={"row": 1, "col": 1})
    assert response.status_code == 200
    assert response.json()["move_count"] == 2

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 2)
@pytest.mark.invalid_input
def test_move_counter_unchanged_on_invalid_move(client):
    """Given an invalid move attempt, when the system rejects the request, then the move counter remains unchanged."""
    # Make a valid move first
    client.post("/move", params={"row": 0, "col": 0})
    
    # Try to move in the same cell (invalid)
    response = client.post("/move", params={"row": 0, "col": 0})
    assert response.status_code == 400
    
    # Verify counter is still 1
    response = client.get("/state")
    assert response.json()["move_count"] == 1

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 3)
@pytest.mark.state_transitions
def test_move_counter_returns_to_zero_on_restart(client):
    """Given a game restart, when the game is reset, then the move counter returns to 0."""
    # Make some moves
    client.post("/move", params={"row": 0, "col": 0})
    client.post("/move", params={"row": 1, "col": 1})
    
    # Verify counter is 2
    state_before = client.get("/state").json()
    assert state_before["move_count"] == 2
    
    # Restart the game
    response = client.post("/restart")
    assert response.status_code == 200
    assert response.json()["move_count"] == 0
    
    # Final check via state
    state_after = client.get("/state").json()
    assert state_after["move_count"] == 0

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_service_execute_move_increments_counter():
    """Unit test for service logic ensuring execute_move increments counter."""
    service = GameService()
    assert service.get_state().move_count == 0
    service.execute_move(0, 0)
    assert service.get_state().move_count == 1

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 3)
def test_service_reset_clears_counter():
    """Unit test for service logic ensuring reset clears counter."""
    service = GameService()
    service.execute_move(0, 0)
    service.reset()
    assert service.get_state().move_count == 0