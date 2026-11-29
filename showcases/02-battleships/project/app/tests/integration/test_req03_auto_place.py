import pytest

from _api import auto_place, make_client, new_game, place, ship_cells, ships


def _assert_valid_fleet(placed):
    assert sorted(ship["length"] for ship in placed) == [2, 3, 3, 4, 5]
    cells = []
    for ship in placed:
        occupied = ship_cells(ship)
        for row, col in occupied:
            assert 0 <= row < 8
            assert 0 <= col < 8
        cells.extend(occupied)
    assert len(cells) == len(set(cells))


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_auto_place_creates_complete_valid_fleet(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    response = auto_place(client, game_id, token1)
    assert response.status_code == 200, response.text
    _assert_valid_fleet(ships(client, game_id, token1))


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_auto_place_replaces_existing_placements(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = new_game(client)
    assert place(client, game_id, token1, 2, 0, 0, "HORIZONTAL").status_code == 200
    assert len(ships(client, game_id, token1)) == 1
    response = auto_place(client, game_id, token1)
    assert response.status_code == 200, response.text
    _assert_valid_fleet(ships(client, game_id, token1))
