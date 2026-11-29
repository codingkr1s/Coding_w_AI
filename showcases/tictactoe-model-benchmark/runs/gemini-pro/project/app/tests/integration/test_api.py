import pytest
from fastapi.testclient import TestClient
from tic_tac_toe_web_game.main import create_app

@pytest.fixture
def client():
    app = create_app()
    return TestClient(app)

def get_api_paths(app):
    paths = {}
    for route in app.routes:
        if hasattr(route, "endpoint"):
            name = route.endpoint.__name__
            if "get_game" in name:
                paths["get_game"] = route.path
            elif "play_move" in name:
                paths["play_move"] = route.path
            elif "reset" in name:
                paths["reset_game"] = route.path
    return paths

@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_rest_api_dispatch(client):
    paths = get_api_paths(client.app)
    get_path = paths.get("get_game", "/game")
    play_path = paths.get("play_move", "/game/{session_id}/move")
    
    response = client.get(get_path)
    if response.status_code == 404:
        get_path = "/api/game"
        play_path = "/api/game/{session_id}/move"
        response = client.get(get_path)
        
    assert response.status_code == 200, "Failed to reach GET game endpoint"
    
    data = response.json()
    session_id = data.get("session_id")
    assert session_id is not None
    
    url = play_path.format(session_id=session_id)
    move_payload = {"position": 0}
    response = client.post(url, json=move_payload)
    
    assert response.status_code == 200
    updated_data = response.json()
    assert any("X" in str(cell).upper() for cell in updated_data.get("board", []))
