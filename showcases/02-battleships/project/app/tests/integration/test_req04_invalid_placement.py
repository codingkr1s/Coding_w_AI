import pytest

from _api import make_client, new_game, place, ship_cells, ships


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_ship_off_board_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    response = place(client, game_id, token1, 5, 4, 5, "HORIZONTAL")
    assert response.status_code == 400
    assert response.json()["message"] == "Ship does not fit on the board"
    assert ships(client, game_id, token1) == []


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_overlapping_ship_is_rejected(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    assert place(client, game_id, token1, 3, 2, 2, "HORIZONTAL").status_code == 200
    response = place(client, game_id, token1, 2, 2, 3, "HORIZONTAL")
    assert response.status_code == 400
    assert response.json()["message"] == "Ships cannot overlap"
    placed = ships(client, game_id, token1)
    assert len(placed) == 1
    assert set(ship_cells(placed[0])) == {(2, 2), (2, 3), (2, 4)}
