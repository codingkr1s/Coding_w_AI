import pytest

from _api import make_client, play_to_finish, post, setup_battle, state


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_new_game_creates_fresh_session(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    play_to_finish(client, game_id, token1, token2)
    response = post(client, f"/api/games/{game_id}/new", {})
    assert response.status_code in (200, 201), response.text
    new_id = response.json()["game_id"]
    assert new_id
    assert new_id != game_id
    assert state(client, new_id).json()["status"] == "placing"


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 2)
def test_finished_game_is_preserved(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    play_to_finish(client, game_id, token1, token2)
    assert post(client, f"/api/games/{game_id}/new", {}).status_code in (200, 201)
    public = state(client, game_id).json()
    assert public["status"] == "finished"
    assert public["winner"] == "Alice"
