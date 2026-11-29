import pytest

from _api import (
    attack,
    make_client,
    play_to_finish,
    setup_battle,
    ship_cells,
    ships,
    state,
)


def _empty_cell(ship_list):
    occupied = {cell for ship in ship_list for cell in ship_cells(ship)}
    return next((r, c) for r in range(8) for c in range(8) if (r, c) not in occupied)


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_turn_passes_after_hit(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    response = attack(client, game_id, token1, *cell)
    assert response.status_code == 200
    assert response.json()["result"] == "HIT"
    assert state(client, game_id).json()["current_player"] == "Bob"


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_turn_passes_after_miss(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = _empty_cell(bob_ships)
    response = attack(client, game_id, token1, *cell)
    assert response.status_code == 200
    assert response.json()["result"] == "MISS"
    assert state(client, game_id).json()["current_player"] == "Bob"


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 3)
def test_turn_does_not_pass_after_winning_attack(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    responses = play_to_finish(client, game_id, token1, token2)
    assert responses[-1].json()["status"] == "finished"
    assert state(client, game_id).json()["current_player"] == "Alice"
