import pytest

from _api import make_client, play_to_finish, setup_battle, state


@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 1)
def test_no_handover_after_winning_attack(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    responses = play_to_finish(client, game_id, token1, token2)
    final = responses[-1].json()
    assert final["status"] == "finished"
    assert final["winner"] == "Alice"
    public = state(client, game_id).json()
    assert public["handover_pending"] is False


@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 2)
def test_current_player_unchanged_after_finish(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    play_to_finish(client, game_id, token1, token2)
    public = state(client, game_id).json()
    assert public["status"] == "finished"
    assert public["current_player"] == "Alice"
    assert public["handover_pending"] is False
