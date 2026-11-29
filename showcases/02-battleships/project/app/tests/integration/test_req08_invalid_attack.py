import pytest

from _api import (
    attack,
    handover,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
)


def _empty_cell(ship_list):
    occupied = {cell for ship in ship_list for cell in ship_cells(ship)}
    return next((r, c) for r in range(8) for c in range(8) if (r, c) not in occupied)


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_duplicate_attack_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    assert attack(client, game_id, token2, *_empty_cell(alice_ships)).status_code == 200
    assert handover(client, game_id, token1).status_code == 200
    response = attack(client, game_id, token1, *cell)
    assert response.status_code == 400
    assert response.json()["message"] == "Cell already attacked"
    assert state(client, game_id).json()["current_player"] == "Alice"


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_attack_outside_board_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = setup_battle(client)
    response = attack(client, game_id, token1, 8, 8)
    assert response.status_code == 400
    assert response.json()["message"] == "Cell is outside the board"
    assert state(client, game_id).json()["current_player"] == "Alice"


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 3)
def test_attack_out_of_turn_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cells = [cell for ship in bob_ships for cell in ship_cells(ship)]
    assert attack(client, game_id, token1, *cells[0]).status_code == 200
    before = len(state(client, game_id).json()["attacks"])
    response = attack(client, game_id, token1, *cells[1])
    assert response.status_code == 403
    assert response.json()["message"] == "It is not your turn"
    after = len(state(client, game_id).json()["attacks"])
    assert after == before
