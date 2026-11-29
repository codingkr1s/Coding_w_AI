import pytest

from _api import make_client, setup_battle, state


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 1)
def test_first_named_player_attacks_first(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, _, _ = setup_battle(client, "Alice", "Bob")
    public = state(client, game_id).json()
    assert public["status"] == "battle"
    assert public["current_player"] == "Alice"


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 2)
def test_second_named_player_attacks_first_when_listed_first(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, _, _ = setup_battle(client, "Bob", "Alice")
    public = state(client, game_id).json()
    assert public["status"] == "battle"
    assert public["current_player"] == "Bob"
