import pytest

from _api import (
    attack,
    contains_cell,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
)


def _empty_cell(ship_list):
    occupied = {cell for ship in ship_list for cell in ship_cells(ship)}
    return next((r, c) for r in range(8) for c in range(8) if (r, c) not in occupied)


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_attack_on_ship_is_hit(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    response = attack(client, game_id, token1, *cell)
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "HIT"
    public = state(client, game_id).json()
    assert contains_cell(public, *cell)


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_attack_on_empty_cell_is_miss(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = _empty_cell(bob_ships)
    response = attack(client, game_id, token1, *cell)
    assert response.status_code == 200, response.text
    assert response.json()["result"] == "MISS"
    public = state(client, game_id).json()
    assert contains_cell(public, *cell)


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 3)
def test_attack_is_recorded_with_details(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    attacks = state(client, game_id).json()["attacks"]
    assert len(attacks) == 1
    entry = attacks[0]
    assert contains_cell(entry, *cell)
    assert str(entry.get("result", "")).upper() == "HIT"
    assert any(value == "Alice" for value in entry.values())
