import pytest

from _api import make_client, post, state


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_create_game_returns_new_placing_game(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = post(client, "/api/games", {"player1_name": "Alice", "player2_name": "Bob"})
    assert response.status_code in (200, 201), response.text
    game_id = response.json()["game_id"]
    assert game_id
    public = state(client, game_id)
    assert public.status_code == 200
    assert public.json()["status"] == "placing"


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_blank_name_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = post(client, "/api/games", {"player1_name": "   ", "player2_name": "Bob"})
    assert response.status_code == 400
    assert response.json()["message"] == "Both player names are required"


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 3)
def test_long_name_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = post(client, "/api/games", {"player1_name": "A" * 21, "player2_name": "Bob"})
    assert response.status_code == 400
    assert response.json()["message"] == "Names must be 20 characters or fewer"
