import pytest

from _api import (
    attack,
    handover,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
    sunk_cells,
)


def _empty_cells(ship_list, count):
    occupied = {cell for ship in ship_list for cell in ship_cells(ship)}
    free = [(r, c) for r in range(8) for c in range(8) if (r, c) not in occupied]
    return free[:count]


def _alternate(client, game_id, token1, token2, alice_cells, bob_cells):
    for index, cell in enumerate(alice_cells):
        response = attack(client, game_id, token1, *cell)
        assert response.status_code == 200, response.text
        if index < len(bob_cells):
            assert handover(client, game_id, token2).status_code == 200
            assert attack(client, game_id, token2, *bob_cells[index]).status_code == 200
            assert handover(client, game_id, token1).status_code == 200
    return response


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_ship_is_reported_sunk_when_all_cells_hit(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    alice_ships = ships(client, game_id, token1)
    target = next(ship for ship in bob_ships if ship["length"] == 3)
    cells = ship_cells(target)
    bob_cells = _empty_cells(alice_ships, len(cells) - 1)
    response = _alternate(client, game_id, token1, token2, cells, bob_cells)
    assert response.json()["result"] == "HIT"
    public = state(client, game_id).json()
    assert set(cells).issubset(sunk_cells(public))


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_ship_not_sunk_when_other_ship_hit(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    alice_ships = ships(client, game_id, token1)
    target_index = next(i for i, ship in enumerate(bob_ships) if ship["length"] == 3)
    target = bob_ships[target_index]
    other = next(ship for i, ship in enumerate(bob_ships) if i != target_index)
    target_cells = ship_cells(target)
    other_cell = ship_cells(other)[0]
    alice_cells = [target_cells[0], target_cells[1], other_cell]
    bob_cells = _empty_cells(alice_ships, 2)
    _alternate(client, game_id, token1, token2, alice_cells, bob_cells)
    public = state(client, game_id).json()
    assert not set(target_cells).issubset(sunk_cells(public))
