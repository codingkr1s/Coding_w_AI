import pytest

from _api import make_client, move, new_game, place, ship_cells, ships


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_horizontal_placement_covers_expected_cells(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    response = place(client, game_id, token1, 3, 1, 1, "HORIZONTAL")
    assert response.status_code == 200, response.text
    placed = ships(client, game_id, token1)
    assert len(placed) == 1
    assert set(ship_cells(placed[0])) == {(1, 1), (1, 2), (1, 3)}


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_vertical_placement_covers_expected_cells(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    response = place(client, game_id, token1, 3, 1, 1, "VERTICAL")
    assert response.status_code == 200, response.text
    placed = ships(client, game_id, token1)
    assert len(placed) == 1
    assert set(ship_cells(placed[0])) == {(1, 1), (2, 1), (3, 1)}


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 3)
def test_move_ship_clears_old_cells(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    assert place(client, game_id, token1, 3, 1, 1, "HORIZONTAL").status_code == 200
    ship_id = ships(client, game_id, token1)[0]["id"]
    response = move(client, game_id, token1, ship_id, 4, 4, "HORIZONTAL")
    assert response.status_code == 200, response.text
    placed = ships(client, game_id, token1)
    assert len(placed) == 1
    assert set(ship_cells(placed[0])) == {(4, 4), (4, 5), (4, 6)}
