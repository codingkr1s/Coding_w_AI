import pytest

from _api import (
    attack,
    board,
    contains_cell,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
)


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 1)
def test_resume_with_token_shows_own_board(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = setup_battle(client)
    response = board(client, game_id, token1)
    assert response.status_code == 200
    assert len(response.json()["ships"]) == 5


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 2)
def test_resume_shows_pending_handover(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    public = state(client, game_id).json()
    assert public["handover_pending"] is True
    assert public["handover_player"] == "Bob"
    assert board(client, game_id, token2).status_code == 403


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 3)
def test_no_token_gives_spectator_safe_view(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    public = state(client, game_id).json()
    for ship in alice_ships + bob_ships:
        for row, col in ship_cells(ship):
            assert not contains_cell(public, row, col)


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 4)
def test_unknown_game_id_reports_not_found(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = state(client, "does-not-exist")
    assert response.status_code == 404
    assert response.json()["message"] == "Game not found"
