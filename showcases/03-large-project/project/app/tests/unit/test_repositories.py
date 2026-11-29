import pytest
import sqlite3
from blockworld_2d.models import BlockType, ItemType, Position, Player
from blockworld_2d.repositories import WorldRepository, PlayerRepository

@pytest.fixture
def db_connection(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()

@pytest.mark.requirement("REQ-39")
@pytest.mark.criterion("REQ-39", 1)
def test_world_repository_empty(db_connection):
    repo = WorldRepository(db_connection)
    repo.init_schema()
    assert repo.load_changes("world1") == {}

@pytest.mark.requirement("REQ-39")
@pytest.mark.criterion("REQ-39", 2)
def test_world_repository_save_one_change(db_connection):
    repo = WorldRepository(db_connection)
    repo.init_schema()
    repo.save_change("world1", 10, 20, BlockType.AIR)
    changes = repo.load_changes("world1")
    assert changes == {(10, 20): BlockType.AIR}

@pytest.mark.requirement("REQ-38")
@pytest.mark.criterion("REQ-38", 1)
def test_world_repository_upsert(db_connection):
    repo = WorldRepository(db_connection)
    repo.init_schema()
    repo.save_change("world1", 10, 20, BlockType.AIR)
    repo.save_change("world1", 10, 20, BlockType.STONE)
    changes = repo.load_changes("world1")
    assert changes == {(10, 20): BlockType.STONE}

@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_player_repository_save_load(db_connection):
    repo = PlayerRepository(db_connection)
    repo.init_schema()
    assert repo.load("world1", "Alex") is None
    player = Player("Alex", Position(10.0, 20.0))
    player.collect(ItemType.DIRT, 5)
    repo.save("world1", player)
    loaded = repo.load("world1", "Alex")
    assert loaded is not None
    assert loaded.name == "Alex"
    assert loaded.position.x == 10.0
    assert loaded.position.y == 20.0
    assert loaded.inventory.count(ItemType.DIRT) == 5

@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_player_repository_update(db_connection):
    repo = PlayerRepository(db_connection)
    repo.init_schema()
    player = Player("Alex", Position(10.0, 20.0))
    player.collect(ItemType.DIRT, 5)
    repo.save("world1", player)
    player.position = Position(30.0, 40.0)
    player.collect(ItemType.STONE, 2)
    repo.save("world1", player)
    loaded = repo.load("world1", "Alex")
    assert loaded.position.x == 30.0
    assert loaded.position.y == 40.0
    assert loaded.inventory.count(ItemType.STONE) == 2
