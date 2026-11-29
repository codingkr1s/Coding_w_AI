import pytest
from fastapi.testclient import TestClient

BOARD_SIZE = 8
TOTAL_SHIP_CELLS = 17


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "battleships.db"
    monkeypatch.setenv("BATTLESHIPS_DB", str(db))
    monkeypatch.setenv("BATTLESHIPS_DB_PATH", str(db))
    from battleships_hot_seat.main import create_app

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def _make_client(db_path, monkeypatch):
    monkeypatch.setenv("BATTLESHIPS_DB", str(db_path))
    monkeypatch.setenv("BATTLESHIPS_DB_PATH", str(db_path))
    from battleships_hot_seat.main import create_app

    return TestClient(create_app())


def _post(client, path, token=None, **data):
    payload = dict(data)
    if token is not None:
        payload["token"] = token
    response = client.post(path, json=payload)
    if response.status_code == 422:
        params = dict(data)
        if token is not None:
            params["token"] = token
        response = client.post(path, params=params)
    if response.status_code == 422 and token is not None:
        response = client.post(
            path, json=dict(data), headers={"X-Player-Token": token}
        )
    return response


def _all_cells():
    return [(row, col) for row in range(BOARD_SIZE) for col in range(BOARD_SIZE)]


def _is_horizontal(value):
    text = str(value).upper()
    return "HORIZONTAL" in text or text == "H" or text.endswith("H")


def _create_game(client, player1_name="Alice", player2_name="Bob"):
    response = client.post(
        "/api/games",
        json={"player1_name": player1_name, "player2_name": player2_name},
    )
    if response.status_code == 422:
        response = client.post(
            "/api/games",
            json={"player1": player1_name, "player2": player2_name},
        )
    if response.status_code == 422:
        response = client.post(
            "/api/games",
            params={
                "player1_name": player1_name,
                "player2_name": player2_name,
            },
        )
    assert response.status_code in (200, 201), response.text
    body = response.json()
    players = body.get("players")
    if isinstance(players, dict):
        players = [players.get("player1"), players.get("player2")]
    if not players:
        players = [body.get("player1"), body.get("player2")]
    game_id = body.get("id") or body.get("game_id")
    assert game_id
    assert len(players) == 2
    return game_id, players


def _player_token(player):
    return player.get("token") or player.get("player_token")


def _ships(client, game_id, token):
    response = client.get(f"/api/games/{game_id}/board", params={"token": token})
    if response.status_code == 422:
        response = client.get(
            f"/api/games/{game_id}/board", headers={"X-Player-Token": token}
        )
    assert response.status_code == 200, response.text
    body = response.json()
    if isinstance(body, list):
        ships = body
    else:
        ships = body.get("ships") or body.get("board") or []
    cells = []
    for ship in ships:
        length = int(ship["length"])
        row = int(ship["row"])
        col = int(ship["col"])
        if _is_horizontal(ship.get("orientation")):
            cells.extend((row, col + offset) for offset in range(length))
        else:
            cells.extend((row + offset, col) for offset in range(length))
    return cells


def _attack(client, game_id, token, cell):
    _post(client, f"/api/games/{game_id}/handover", token)
    row, col = cell
    response = _post(client, f"/api/games/{game_id}/attacks", token, row=row, col=col)
    assert response.status_code in (200, 201), response.text
    return response.json()


def _play_game(client, winner=1, player1_name="Alice", player2_name="Bob"):
    game_id, players = _create_game(client, player1_name, player2_name)
    token1 = _player_token(players[0])
    token2 = _player_token(players[1])

    assert _post(client, f"/api/games/{game_id}/ships/auto", token1).status_code == 200
    assert _post(client, f"/api/games/{game_id}/ready", token1).status_code == 200
    _post(client, f"/api/games/{game_id}/handover", token2)
    assert _post(client, f"/api/games/{game_id}/ships/auto", token2).status_code == 200
    assert _post(client, f"/api/games/{game_id}/ready", token2).status_code == 200
    _post(client, f"/api/games/{game_id}/handover", token1)

    cells1 = _ships(client, game_id, token1)
    cells2 = _ships(client, game_id, token2)
    assert len(cells1) == TOTAL_SHIP_CELLS
    assert len(cells2) == TOTAL_SHIP_CELLS

    empty1 = [cell for cell in _all_cells() if cell not in set(cells1)]
    empty2 = [cell for cell in _all_cells() if cell not in set(cells2)]

    if winner == 1:
        for index, cell in enumerate(cells2):
            _attack(client, game_id, token1, cell)
            if index < len(cells2) - 1:
                _attack(client, game_id, token2, empty1[index])
    else:
        for index, cell in enumerate(cells1):
            _attack(client, game_id, token1, empty2[index])
            _attack(client, game_id, token2, cell)

    state = client.get(f"/api/games/{game_id}").json()
    status_text = str(state.get("status", "")).lower()
    assert (
        "finish" in status_text
        or state.get("winner_id") is not None
        or state.get("winner") is not None
    )
    return game_id, players, state


def _statistics(client):
    response = client.get("/api/statistics")
    assert response.status_code == 200, response.text
    body = response.json()
    players = body.get("players", []) if isinstance(body, dict) else body
    return {row["name"]: row["wins"] for row in players}


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_finished_game_credits_winner_exactly_one_win(client):
    _play_game(client, winner=1)

    stats = _statistics(client)
    assert stats.get("Alice", 0) == 1
    assert stats.get("Bob", 0) == 0


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 2)
def test_repeated_state_requests_and_refreshes_do_not_double_credit(client):
    game_id, _players, _state = _play_game(client, winner=1)
    assert _statistics(client).get("Alice", 0) == 1

    for _ in range(5):
        response = client.get(f"/api/games/{game_id}")
        assert response.status_code == 200

    for _ in range(2):
        response = client.get("/api/statistics")
        assert response.status_code == 200

    assert _statistics(client).get("Alice", 0) == 1


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 3)
def test_requesting_unfinished_game_state_does_not_change_statistics(client):
    game_id, _players = _create_game(client)

    for _ in range(3):
        response = client.get(f"/api/games/{game_id}")
        assert response.status_code == 200

    assert _statistics(client) == {}


@pytest.mark.requirement("REQ-31")
@pytest.mark.criterion("REQ-31", 1)
def test_lifetime_wins_survive_backend_restart(tmp_path, monkeypatch):
    db_path = tmp_path / "restart.db"

    with _make_client(db_path, monkeypatch) as first_client:
        for _ in range(3):
            _play_game(first_client, winner=1)
        assert _statistics(first_client).get("Alice", 0) == 3

    with _make_client(db_path, monkeypatch) as second_client:
        stats = _statistics(second_client)
        assert stats.get("Alice", 0) == 3


@pytest.mark.requirement("REQ-31")
@pytest.mark.criterion("REQ-31", 2)
def test_new_game_does_not_reset_and_only_increases_on_a_win(client):
    for _ in range(3):
        _play_game(client, winner=1)
    assert _statistics(client).get("Alice", 0) == 3

    _play_game(client, winner=2, player1_name="Alice", player2_name="Bob")
    stats_after_loss = _statistics(client)
    assert stats_after_loss.get("Alice", 0) == 3
    assert stats_after_loss.get("Bob", 0) == 1

    _play_game(client, winner=1, player1_name="Alice", player2_name="Bob")
    stats_after_win = _statistics(client)
    assert stats_after_win.get("Alice", 0) == 4
    assert stats_after_win.get("Bob", 0) == 1


@pytest.mark.requirement("REQ-31")
@pytest.mark.criterion("REQ-31", 3)
def test_creating_new_game_keeps_finished_games_win_in_total(client):
    game_id, _players, _state = _play_game(client, winner=1)
    assert _statistics(client).get("Alice", 0) == 1

    response = client.post(f"/api/games/{game_id}/new")
    assert response.status_code in (200, 201), response.text
    body = response.json()
    new_id = body.get("id") or body.get("game_id")
    assert new_id and new_id != game_id

    assert _statistics(client).get("Alice", 0) == 1


@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 1)
def test_statistics_lists_every_winner_with_total(client):
    for _ in range(3):
        _play_game(client, winner=1, player1_name="Alice", player2_name="Bob")
    _play_game(client, winner=2, player1_name="Alice", player2_name="Bob")

    stats = _statistics(client)
    assert stats.get("Alice", 0) == 3
    assert stats.get("Bob", 0) == 1


@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 2)
def test_statistics_empty_before_any_game_completed(client):
    response = client.get("/api/statistics")
    assert response.status_code == 200
    body = response.json()
    players = body.get("players", []) if isinstance(body, dict) else body
    assert players == []


@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 3)
def test_refreshing_statistics_after_finish_shows_updated_total(client):
    assert _statistics(client) == {}

    _play_game(client, winner=1, player1_name="Alice", player2_name="Bob")

    refreshed = _statistics(client)
    assert refreshed.get("Alice", 0) == 1


@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 4)
def test_statistics_are_readable_without_a_player_token(client):
    _play_game(client, winner=1, player1_name="Alice", player2_name="Bob")

    response = client.get("/api/statistics")
    assert response.status_code == 200
    body = response.json()
    players = body.get("players", []) if isinstance(body, dict) else body
    by_name = {row["name"]: row["wins"] for row in players}
    assert by_name.get("Alice", 0) == 1
