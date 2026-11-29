import pytest

from _api import attack, make_client, setup_battle, ship_cells, ships, state


@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 1)
def test_game_survives_backend_restart(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    before = state(client, game_id).json()

    restarted = make_client(tmp_path, monkeypatch)
    after = state(restarted, game_id).json()
    assert after["status"] == before["status"]
    assert after["current_player"] == before["current_player"]
    assert after["attacks"] == before["attacks"]
    assert restarted.post(f"/api/games/{game_id}/handover", params={"token": token2}).status_code == 200
    assert ships(restarted, game_id, token1) == alice_ships


@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_refresh_returns_same_state(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    first = state(client, game_id).json()
    second = state(client, game_id).json()
    assert first == second
