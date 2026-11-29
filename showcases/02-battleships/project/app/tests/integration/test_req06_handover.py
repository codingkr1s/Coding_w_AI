import pytest

from _api import (
    attack,
    board,
    contains_cell,
    handover,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
)


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_handover_shown_after_attack(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    public = state(client, game_id).json()
    assert public["handover_pending"] is True
    assert public["handover_player"] == "Bob"
    for ship in bob_ships:
        for row, col in ship_cells(ship):
            if (row, col) != cell:
                assert not contains_cell(public, row, col)


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_confirming_handover_reveals_own_board(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    bob_board = board(client, game_id, token2)
    assert bob_board.status_code == 200
    assert len(bob_board.json()["ships"]) == 5
    public = state(client, game_id).json()
    for ship in alice_ships:
        for row, col in ship_cells(ship):
            if (row, col) != cell:
                assert not contains_cell(public, row, col)


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 3)
def test_handover_survives_refresh(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    refreshed = state(client, game_id).json()
    assert refreshed["handover_pending"] is True
    assert refreshed["handover_player"] == "Bob"
    assert board(client, game_id, token2).status_code == 403
