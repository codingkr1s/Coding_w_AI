import pytest

from _api import attack, make_client, play_to_finish, setup_battle, state


def _finished_game(client):
    game_id, token1, token2 = setup_battle(client)
    play_to_finish(client, game_id, token1, token2)
    return game_id, token1, token2


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_game_finishes_when_fleet_destroyed(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    responses = play_to_finish(client, game_id, token1, token2)
    final = responses[-1].json()
    assert final["status"] == "finished"
    assert final["winner"] == "Alice"


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 2)
def test_attack_after_game_over_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = _finished_game(client)
    response = attack(client, game_id, token1, 0, 0)
    assert response.status_code == 400
    assert response.json()["message"] == "Game is over"


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 3)
def test_public_state_reports_finished_and_winner(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, _, _ = _finished_game(client)
    public = state(client, game_id).json()
    assert public["status"] == "finished"
    assert public["winner"] == "Alice"
