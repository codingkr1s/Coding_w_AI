import pytest

from _api import board, make_client, new_game, setup_battle, ships


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 1)
def test_own_board_returns_five_ships(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = setup_battle(client)
    response = board(client, game_id, token1)
    assert response.status_code == 200, response.text
    assert len(response.json()["ships"]) == 5


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_token_from_other_game_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, _, _ = setup_battle(client)
    _, other_token, _ = new_game(client, "Carol", "Dave")
    response = board(client, game_id, other_token)
    assert response.status_code == 403
    assert response.json()["message"] == "Invalid player token for this game"


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 3)
def test_missing_or_unknown_token_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, _, _ = setup_battle(client)
    missing = client.get(f"/api/games/{game_id}/board")
    assert missing.status_code == 403
    unknown = board(client, game_id, "not-a-real-token")
    assert unknown.status_code == 403
    assert "ships" not in unknown.json()
