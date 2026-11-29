import pytest
from fastapi.testclient import TestClient
from blockworld_2d.main import create_app

@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("BLOCKWORLD_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BLOCKWORLD_SEED", "12345")
    app = create_app()
    return TestClient(app)

def find_solid_block_near(grid, cx, cy, max_dist=5):
    for y in range(max(0, cy-max_dist), min(len(grid), cy+max_dist+1)):
        for x in range(max(0, cx-max_dist), min(len(grid[0]), cx+max_dist+1)):
            if grid[y][x] not in ("air", "torch", "leaves", "workbench"):
                dist = ((x-cx)**2 + (y-cy)**2)**0.5
                if dist <= max_dist:
                    return x, y
    return None

def find_air_block_near(grid, cx, cy, max_dist=5):
    for y in range(max(0, cy-max_dist), min(len(grid), cy+max_dist+1)):
        for x in range(max(0, cx-max_dist), min(len(grid[0]), cx+max_dist+1)):
            if grid[y][x] == "air":
                dist = ((x-cx)**2 + (y-cy)**2)**0.5
                if dist <= max_dist:
                    return x, y
    return None

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_websocket_join(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "join", "name": "Alex"})
        data = ws.receive_json()
        assert data["type"] == "world_state"
        assert "grid" in data
        assert "players" in data
        assert "player_state" in data
        assert "recipes" in data

@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_websocket_duplicate_name(client):
    with client.websocket_connect("/ws") as ws1:
        ws1.send_json({"type": "join", "name": "Alex"})
        ws1.receive_json()
        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({"type": "join", "name": "Alex"})
            data = ws2.receive_json()
            assert data["type"] == "error"
            assert data["message"] == "That name is already in use in this world."

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_websocket_full_world(client):
    connections = []
    for i in range(4):
        ws = client.websocket_connect("/ws").__enter__()
        ws.send_json({"type": "join", "name": f"P{i}"})
        ws.receive_json()
        connections.append(ws)
    with client.websocket_connect("/ws") as ws5:
        ws5.send_json({"type": "join", "name": "P5"})
        data = ws5.receive_json()
        assert data["type"] == "error"
        assert data["message"] == "This world is full (4 players)."
    for ws in connections:
        ws.__exit__(None, None, None)

@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 1)
def test_websocket_move_broadcast(client):
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.send_json({"type": "join", "name": "Alex"})
        data1 = ws1.receive_json()
        spawn = data1["player_state"]["position"]
        new_x = spawn["x"] + 0.5
        new_y = spawn["y"]
        ws2.send_json({"type": "join", "name": "Bob"})
        ws2.receive_json()
        data = ws1.receive_json()
        assert data["type"] == "player_joined"
        ws1.send_json({"type": "move", "x": new_x, "y": new_y, "t": 1.0})
        data = ws2.receive_json()
        assert data["type"] == "player_moved"
        assert data["name"] == "Alex"
        assert data["x"] == new_x
        assert data["y"] == new_y

@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 1)
def test_websocket_mine_broadcast(client):
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.send_json({"type": "join", "name": "Alex"})
        data1 = ws1.receive_json()
        ws2.send_json({"type": "join", "name": "Bob"})
        ws2.receive_json()
        ws1.receive_json()
        grid = data1["grid"]
        spawn = data1["player_state"]["position"]
        sx, sy = int(spawn["x"]), int(spawn["y"])
        block = find_solid_block_near(grid, sx, sy, 3)
        assert block is not None
        bx, by = block
        ws1.send_json({"type": "mine", "x": bx, "y": by})
        reply = ws1.receive_json()
        assert reply["type"] != "feedback"
        data = ws2.receive_json()
        assert data["type"] == "block_changed"
        assert data["x"] == bx
        assert data["y"] == by
        assert data["block"] == "air"

@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 2)
def test_websocket_place_broadcast(client):
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.send_json({"type": "join", "name": "Alex"})
        data1 = ws1.receive_json()
        ws2.send_json({"type": "join", "name": "Bob"})
        ws2.receive_json()
        ws1.receive_json()
        grid = data1["grid"]
        spawn = data1["player_state"]["position"]
        sx, sy = int(spawn["x"]), int(spawn["y"])
        grass_block = None
        for y in range(len(grid)):
            for x in range(len(grid[0])):
                if grid[y][x] == "grass":
                    dist = ((x-sx)**2 + (y-sy)**2)**0.5
                    if dist <= 3:
                        grass_block = (x, y)
                        break
            if grass_block:
                break
        assert grass_block is not None
        gx, gy = grass_block
        ws1.send_json({"type": "mine", "x": gx, "y": gy})
        reply = ws1.receive_json()
        assert reply["type"] != "feedback"
        mine_broadcast = ws2.receive_json()
        assert mine_broadcast["type"] == "block_changed"
        assert mine_broadcast["x"] == gx
        assert mine_broadcast["y"] == gy
        assert mine_broadcast["block"] == "air"
        air_block = find_air_block_near(grid, sx, sy, 3)
        assert air_block is not None
        ax, ay = air_block
        ws1.send_json({"type": "place", "x": ax, "y": ay, "slot": 0})
        reply = ws1.receive_json()
        assert reply["type"] != "feedback"
        data = ws2.receive_json()
        assert data["type"] == "block_changed"
        assert data["x"] == ax
        assert data["y"] == ay
        assert data["block"] == "dirt"

@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_websocket_craft_not_enough(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "join", "name": "Alex"})
        ws.receive_json()
        ws.send_json({"type": "craft", "recipe_id": "workbench"})
        while True:
            data = ws.receive_json()
            if data["type"] == "feedback":
                break
        assert data["message"] == "Not enough materials"

@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 1)
def test_websocket_disconnect(client):
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.send_json({"type": "join", "name": "Alex"})
        ws1.receive_json()
        ws2.send_json({"type": "join", "name": "Bob"})
        ws2.receive_json()
        ws1.receive_json()
        ws1.close()
        data = None
        for _ in range(10):
            data = ws2.receive_json()
            if data["type"] == "player_left":
                break
        assert data is not None
        assert data["type"] == "player_left"
        assert data["name"] == "Alex"

@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_websocket_persistence_across_restart(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("BLOCKWORLD_DB", str(db_path))
    monkeypatch.setenv("BLOCKWORLD_SEED", "12345")
    app1 = create_app()
    client1 = TestClient(app1)
    with client1.websocket_connect("/ws") as ws:
        ws.send_json({"type": "join", "name": "Alex"})
        data = ws.receive_json()
        grid = data["grid"]
        spawn = data["player_state"]["position"]
        sx, sy = int(spawn["x"]), int(spawn["y"])
        block = find_solid_block_near(grid, sx, sy, 5)
        assert block is not None
        bx, by = block
        ws.send_json({"type": "mine", "x": bx, "y": by})
        ws.receive_json()
        new_x = spawn["x"] + 0.5
        new_y = spawn["y"]
        ws.send_json({"type": "move", "x": new_x, "y": new_y, "t": 1.0})
        reply = ws.receive_json()
        assert reply["type"] != "position_correction"
    app2 = create_app()
    client2 = TestClient(app2)
    with client2.websocket_connect("/ws") as ws:
        ws.send_json({"type": "join", "name": "Alex"})
        data = ws.receive_json()
        assert data["player_state"]["position"]["x"] == new_x
        assert data["player_state"]["position"]["y"] == new_y
        inv = data["player_state"]["inventory"]
        assert sum(inv.values()) > 0
