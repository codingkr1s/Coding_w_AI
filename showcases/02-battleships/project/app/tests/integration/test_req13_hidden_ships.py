import json

import pytest

from _api import (
    attack,
    contains_cell,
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


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_public_state_hides_unhit_ships(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    public = state(client, game_id).json()
    for ship in alice_ships + bob_ships:
        for row, col in ship_cells(ship):
            assert not contains_cell(public, row, col)


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_public_state_contains_required_fields(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    public = state(client, game_id).json()
    text = json.dumps(public)
    assert "Alice" in text
    assert "Bob" in text
    assert public["current_player"] in ("Alice", "Bob")
    assert public["status"] in ("placing", "battle", "finished")
    assert public.get("winner") is None
    assert isinstance(public["attacks"], list)
    assert len(public["attacks"]) == 1


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 3)
def test_public_state_includes_sunk_ship_cells(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    alice_ships = ships(client, game_id, token1)
    target = next(ship for ship in bob_ships if ship["length"] == 2)
    cells = ship_cells(target)
    bob_cells = _empty_cells(alice_ships, len(cells) - 1)
    for index, cell in enumerate(cells):
        assert attack(client, game_id, token1, *cell).status_code == 200
        if index < len(bob_cells):
            assert handover(client, game_id, token2).status_code == 200
            assert attack(client, game_id, token2, *bob_cells[index]).status_code == 200
            assert handover(client, game_id, token1).status_code == 200
    public = state(client, game_id).json()
    assert set(cells).issubset(sunk_cells(public))
