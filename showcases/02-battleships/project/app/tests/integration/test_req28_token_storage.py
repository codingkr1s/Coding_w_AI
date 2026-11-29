import pytest

from _api import (
    attack,
    board,
    handover,
    make_client,
    post,
    setup_battle,
    ship_cells,
    ships,
    state,
)


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 1)
def test_both_tokens_returned_on_creation(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = post(client, "/api/games", {"player1_name": "Alice", "player2_name": "Bob"})
    assert response.status_code in (200, 201), response.text
    players = response.json()["players"]
    assert len(players) == 2
    tokens = [player["token"] for player in players]
    assert all(isinstance(token, str) and token for token in tokens)
    assert tokens[0] != tokens[1]


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 2)
def test_confirmed_player_uses_only_own_token(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    response = board(client, game_id, token2)
    assert response.status_code == 200
    returned = response.json()["ships"]
    assert len(returned) == 5
    assert sorted(ship["length"] for ship in returned) == [2, 3, 3, 4, 5]


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 3)
def test_no_token_sent_while_handover_pending(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_id, token1, *cell).status_code == 200
    public = state(client, game_id).json()
    assert public["handover_pending"] is True
    for token in (token1, token2):
        response = board(client, game_id, token)
        assert response.status_code == 403
        assert response.json()["message"] == "Confirm the handover before viewing your board"
