import pytest

from _api import auto_place, make_client, move, new_game, place, ready, ships, state


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_ready_advances_after_complete_fleet(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    assert auto_place(client, game_id, token1).status_code == 200
    response = ready(client, game_id, token1)
    assert response.status_code == 200, response.text
    public = state(client, game_id).json()
    assert public["handover_pending"] is True
    assert public["handover_player"] == "Bob"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_ready_rejected_with_four_ships(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    for length, row, col in [(2, 0, 0), (3, 2, 0), (3, 4, 0), (4, 6, 0)]:
        assert place(client, game_id, token1, length, row, col).status_code == 200
    response = ready(client, game_id, token1)
    assert response.status_code == 400
    assert response.json()["message"] == "Place all 5 ships before confirming"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 3)
def test_move_rejected_after_confirmation(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    placed = auto_place(client, game_id, token1)
    assert placed.status_code == 200
    ship_id = placed.json()["ships"][0]["id"]
    assert ready(client, game_id, token1).status_code == 200
    response = move(client, game_id, token1, ship_id, 0, 0, "HORIZONTAL")
    assert response.status_code == 400
    assert response.json()["message"] == "Your fleet is locked"
