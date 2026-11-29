"""Shared helpers for the integration tests."""

from battleships_hot_seat.models import Coordinate, Orientation, Ship


def make_client(tmp_path, monkeypatch, filename="game.sqlite", raise_server_exceptions=True):
    db_path = tmp_path / filename
    monkeypatch.setenv("BATTLESHIPS_DB_PATH", str(db_path))
    monkeypatch.setenv("BATTLESHIPS_DB", str(db_path))
    from fastapi.testclient import TestClient
    from battleships_hot_seat.main import create_app

    return TestClient(create_app(), raise_server_exceptions=raise_server_exceptions)


def post(client, path, payload):
    response = client.post(path, json=payload)
    if response.status_code == 422:
        response = client.post(path, params=payload)
    return response


def put(client, path, payload):
    response = client.put(path, json=payload)
    if response.status_code == 422:
        response = client.put(path, params=payload)
    return response


def get(client, path, **params):
    response = client.get(path, params=params) if params else client.get(path)
    if response.status_code == 422 and params:
        response = client.get(path, headers={"X-Player-Token": str(params.get("token", ""))})
    return response


def new_game(client, player1="Alice", player2="Bob"):
    response = post(client, "/api/games", {"player1_name": player1, "player2_name": player2})
    assert response.status_code in (200, 201), response.text
    data = response.json()
    players = data["players"]
    return data["game_id"], players[0]["token"], players[1]["token"]


def state(client, game_id):
    return client.get(f"/api/games/{game_id}")


def board(client, game_id, token):
    return get(client, f"/api/games/{game_id}/board", token=token)


def ships(client, game_id, token):
    response = board(client, game_id, token)
    assert response.status_code == 200, response.text
    return response.json()["ships"]


def place(client, game_id, token, length, row, col, orientation="HORIZONTAL"):
    return post(
        client,
        f"/api/games/{game_id}/ships",
        {"token": token, "length": length, "row": row, "col": col, "orientation": orientation},
    )


def move(client, game_id, token, ship_id, row, col, orientation="HORIZONTAL"):
    return put(
        client,
        f"/api/games/{game_id}/ships/{ship_id}",
        {"token": token, "row": row, "col": col, "orientation": orientation},
    )


def auto_place(client, game_id, token):
    return post(client, f"/api/games/{game_id}/ships/auto", {"token": token})


def ready(client, game_id, token):
    return post(client, f"/api/games/{game_id}/ready", {"token": token})


def handover(client, game_id, token):
    return post(client, f"/api/games/{game_id}/handover", {"token": token})


def attack(client, game_id, token, row, col):
    return post(client, f"/api/games/{game_id}/attacks", {"token": token, "row": row, "col": col})


def ship_cells(ship):
    orientation = Orientation(str(ship["orientation"]).upper())
    model = Ship(length=ship["length"], row=ship["row"], col=ship["col"], orientation=orientation)
    return [(cell.row, cell.col) for cell in model.occupied_cells()]


def setup_battle(client, player1="Alice", player2="Bob"):
    game_id, token1, token2 = new_game(client, player1, player2)
    assert auto_place(client, game_id, token1).status_code == 200
    assert ready(client, game_id, token1).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    assert auto_place(client, game_id, token2).status_code == 200
    assert ready(client, game_id, token2).status_code == 200
    assert handover(client, game_id, token1).status_code == 200
    return game_id, token1, token2


def play_to_finish(client, game_id, token1, token2):
    bob_ships = ships(client, game_id, token2)
    alice_ships = ships(client, game_id, token1)
    bob_cells = [cell for ship in bob_ships for cell in ship_cells(ship)]
    alice_occupied = {cell for ship in alice_ships for cell in ship_cells(ship)}
    alice_empty = [(r, c) for r in range(8) for c in range(8) if (r, c) not in alice_occupied]
    responses = []
    for index, cell in enumerate(bob_cells):
        response = attack(client, game_id, token1, cell[0], cell[1])
        assert response.status_code == 200, response.text
        responses.append(response)
        if index == len(bob_cells) - 1:
            break
        assert handover(client, game_id, token2).status_code == 200
        assert attack(client, game_id, token2, *alice_empty[index]).status_code == 200
        assert handover(client, game_id, token1).status_code == 200
    return responses


def contains_cell(payload, row, col):
    label = Coordinate(row, col).label()

    def walk(value):
        if isinstance(value, dict):
            if value.get("row") == row and value.get("col") == col:
                return True
            return any(walk(item) for item in value.values())
        if isinstance(value, list):
            return any(walk(item) for item in value)
        if isinstance(value, str):
            return value == label
        return False

    return walk(payload)


def sunk_cells(payload):
    found = set()

    def parse_label(label):
        if not isinstance(label, str) or len(label) < 2:
            return None
        letter = label[0].upper()
        digits = label[1:]
        if not ("A" <= letter <= "H") or not digits.isdigit():
            return None
        col = int(digits) - 1
        if not 0 <= col <= 7:
            return None
        return (ord(letter) - ord("A"), col)

    def add_ship(entry):
        if isinstance(entry.get("cells"), list):
            for cell in entry["cells"]:
                if isinstance(cell, dict) and "row" in cell and "col" in cell:
                    found.add((cell["row"], cell["col"]))
                elif isinstance(cell, str):
                    parsed = parse_label(cell)
                    if parsed is not None:
                        found.add(parsed)
        elif all(key in entry for key in ("row", "col", "length", "orientation")):
            try:
                found.update(ship_cells(entry))
            except Exception:
                pass
        elif "row" in entry and "col" in entry:
            found.add((entry["row"], entry["col"]))

    def walk(value):
        if isinstance(value, dict):
            if value.get("sunk") is True:
                add_ship(value)
            for key, item in value.items():
                if key in ("sunk_ships", "sunkShips") and isinstance(item, list):
                    for entry in item:
                        if isinstance(entry, dict):
                            add_ship(entry)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(payload)
    return found
