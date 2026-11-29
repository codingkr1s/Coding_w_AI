import pytest
from fastapi.testclient import TestClient
from tic_tac_toe_global_web_app.main import create_app

@pytest.fixture
def client():
    app = create_app()
    return TestClient(app)

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
@pytest.mark.category("happy path")
def test_get_initial_game_state(client):
    response = client.get("/state")
    assert response.status_code == 200
    data = response.json()
    assert data["board"] == [[None, None, None], [None, None, None], [None, None, None]]
    assert data["status"] == "PLAYING"
    assert data["current_player"] == "X"

@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
@pytest.mark.category("happy path")
def test_execute_move(client):
    # Given it is X's turn and cell (0,0) is empty
    # When a POST request is made with coordinates (0,0)
    response = client.post("/move", params={"row": 0, "col": 0})
    assert response.status_code == 200
    data = response.json()
    # Then the board updates cell (0,0) to 'X' and the turn switches to 'O'
    assert data["board"][0][0] == "X"
    assert data["current_player"] == "O"

@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
@pytest.mark.category("happy path")
def test_win_condition(client):
    # Setup: X completes row 0
    # X: (0,0), O: (1,0), X: (0,1), O: (1,1), X: (0,2)
    client.post("/move", json={"row": 0, "col": 0})
    client.post("/move", json={"row": 1, "col": 0})
    client.post("/move", json={"row": 0, "col": 1})
    client.post("/move", json={"row": 1, "col": 1})
    response = client.post("/move", json={"row": 0, "col": 2})
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "X_WINS"

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
@pytest.mark.category("happy path")
@pytest.mark.category("boundaries")
def test_draw_condition(client):
    # X O X
    # X O O
    # O X X
    moves = [
        (0,0), (0,1), (0,2), (1,1), (1,0), (1,2), (2,1), (2,0), (2,2)
    ]
    for i, move in enumerate(moves):
        response = client.post("/move", json={"row": move[0], "col": move[1]})
        if i == 8:
            assert response.status_code == 200
            assert response.json()["status"] == "DRAW"

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
@pytest.mark.category("invalid input")
def test_move_on_occupied_cell(client):
    client.post("/move", json={"row": 1, "col": 1})
    response = client.post("/move", json={"row": 1, "col": 1})
    assert response.status_code == 400
    assert "Cell already occupied" in response.json()["detail"]

@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
@pytest.mark.category("state transitions")
def test_restart_game(client):
    client.post("/move", json={"row": 0, "col": 0})
    response = client.post("/restart")
    assert response.status_code == 200
    data = response.json()
    assert data["board"] == [[None, None, None], [None, None, None], [None, None, None]]
    assert data["current_player"] == "X"
    assert data["status"] == "PLAYING"

@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
@pytest.mark.category("interaction between components")
def test_global_state_sync(client):
    # Simulate multiple clients by using same client (which hits same global singleton)
    client.post("/move", json={"row": 2, "col": 2})
    response = client.get("/state")
    assert response.json()["board"][2][2] == "X"

@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
@pytest.mark.category("invalid input")
def test_move_after_terminal_state(client):
    # X wins
    client.post("/move", json={"row": 0, "col": 0})
    client.post("/move", json={"row": 1, "col": 0})
    client.post("/move", json={"row": 0, "col": 1})
    client.post("/move", json={"row": 1, "col": 1})
    client.post("/move", json={"row": 0, "col": 2})
    
    # Attempt move after win
    response = client.post("/move", json={"row": 2, "col": 2})
    assert response.status_code == 400