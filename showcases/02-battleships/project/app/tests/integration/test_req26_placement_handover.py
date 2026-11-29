import pytest

from _api import (
    auto_place,
    board,
    contains_cell,
    handover,
    make_client,
    new_game,
    ready,
    ship_cells,
    ships,
    state,
)


@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 1)
def test_handover_before_second_placement(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = new_game(client)
    assert auto_place(client, game_id, token1).status_code == 200
    alice_ships = ships(client, game_id, token1)
    assert ready(client, game_id, token1).status_code == 200
    public = state(client, game_id).json()
    assert public["handover_pending"] is True
    assert public["handover_player"] == "Bob"
    for ship in alice_ships:
        for row, col in ship_cells(ship):
            assert not contains_cell(public, row, col)


@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 2)
def test_second_player_sees_empty_board_after_handover(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = new_game(client)
    assert auto_place(client, game_id, token1).status_code == 200
    alice_ships = ships(client, game_id, token1)
    assert ready(client, game_id, token1).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    bob_board = board(client, game_id, token2)
    assert bob_board.status_code == 200
    assert bob_board.json()["ships"] == []
    public = state(client, game_id).json()
    for ship in alice_ships:
        for row, col in ship_cells(ship):
            assert not contains_cell(public, row, col)
