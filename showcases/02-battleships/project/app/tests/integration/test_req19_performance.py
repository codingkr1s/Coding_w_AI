import time

import pytest

from _api import attack, make_client, new_game, setup_battle, ship_cells, ships


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 1)
def test_state_requests_are_fast_with_many_games(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_ids = [new_game(client)[0] for _ in range(100)]
    durations = []
    for index in range(200):
        game_id = game_ids[index % len(game_ids)]
        start = time.perf_counter()
        response = client.get(f"/api/games/{game_id}")
        durations.append(time.perf_counter() - start)
        assert response.status_code == 200
    durations.sort()
    p95 = durations[int(0.95 * len(durations)) - 1]
    assert p95 < 0.3


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 2)
def test_attack_request_is_fast(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    bob_ships = ships(client, game_id, token2)
    cell = ship_cells(bob_ships[0])[0]
    start = time.perf_counter()
    response = attack(client, game_id, token1, *cell)
    elapsed = time.perf_counter() - start
    assert response.status_code == 200
    assert elapsed < 0.3
