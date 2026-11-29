import pytest

from _api import attack, board, make_client, setup_battle, ship_cells, ships, state


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 1)
def test_attack_in_one_game_does_not_affect_another(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_one, token1a, token2a = setup_battle(client)
    game_two, token1b, token2b = setup_battle(client)
    before = state(client, game_two).json()
    bob_ships = ships(client, game_one, token2a)
    cell = ship_cells(bob_ships[0])[0]
    assert attack(client, game_one, token1a, *cell).status_code == 200
    after = state(client, game_two).json()
    assert after == before


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 2)
def test_token_from_other_game_is_forbidden(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_one, token1a, _ = setup_battle(client)
    game_two, _, _ = setup_battle(client)
    response = board(client, game_two, token1a)
    assert response.status_code == 403
    assert response.json()["message"] == "Invalid player token for this game"
