import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from blockworld_2d.main import create_app
from blockworld_2d.models import (
    BlockType,
    ItemType,
    Player,
    Position,
    Inventory,
    Hotbar,
)
from blockworld_2d.repositories import WorldRepository, PlayerRepository
from blockworld_2d.services import WorldService, PlayerService, CraftingService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOCKWORLD_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BLOCKWORLD_SEED", "0")
    app = create_app()
    return TestClient(app)


def make_services():
    conn = sqlite3.connect(":memory:")
    wr = WorldRepository(conn)
    wr.init_schema()
    pr = PlayerRepository(conn)
    pr.init_schema()
    ws = WorldService(wr, pr)
    ws.load_world(0)
    return ws, pr


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_e_opens_overlay(client):
    html = client.get("/").text
    assert "overlay" in html
    assert (
        re.search(r"key\s*===\s*['\"]e['\"]", html, re.I)
        or re.search(r"key\s*\.toLowerCase\(\)\s*===\s*['\"]e['\"]", html)
        or "KeyE" in html
    )


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_no_double_jump(client):
    html = client.get("/").text
    assert "onGround" in html or "grounded" in html
    assert re.search(r"if \(self\.onGround\)", html)
    assert "self.onGround = false" in html


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 2)
def test_landing_sets_vy_zero(client):
    html = client.get("/").text
    assert re.search(r"vy\s*=\s*0", html)


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 4)
def test_mine_sand_glass_bricks_yields_matching_item():
    ws, _ = make_services()
    world = ws.load_world(0)
    for block_type, item_type in [
        (BlockType.SAND, ItemType.SAND),
        (BlockType.GLASS, ItemType.GLASS),
        (BlockType.BRICKS, ItemType.BRICKS),
    ]:
        world.set_block(10, 10, block_type)
        player = Player("Alex", Position(9.5, 10.5))
        result = ws.mine_block(player, 10, 10)
        assert result.ok, f"mining {block_type} failed: {result.message}"
        assert player.inventory.count(item_type) == 1
        assert world.block_at(10, 10) == BlockType.AIR


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_name_17_chars_rejected():
    assert PlayerService.validate_name("a" * 17) is None
    ws, pr = make_services()
    ps = PlayerService(pr, ws)
    result = ps.join("a" * 17, ws.current_world_key())
    assert not result.ok


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 3)
def test_name_trimmed():
    assert PlayerService.validate_name("  Alex  ") == "Alex"
    ws, pr = make_services()
    ps = PlayerService(pr, ws)
    result = ps.join("  Alex  ", ws.current_world_key())
    assert result.ok
    assert result.player.name == "Alex"


@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 2)
def test_hotbar_fixed_order(client):
    expected = [
        ItemType.DIRT,
        ItemType.STONE,
        ItemType.WOOD,
        ItemType.PLANKS,
        ItemType.WORKBENCH,
        ItemType.TORCH,
        ItemType.BRICKS,
        ItemType.GLASS,
        ItemType.SAND,
        ItemType.LEAVES,
    ]
    assert Hotbar().slots == expected
    html = client.get("/").text
    order_pattern = re.compile(
        r"\[\s*['\"]dirt['\"]\s*,\s*['\"]stone['\"]\s*,\s*['\"]wood['\"]\s*,\s*"
        r"['\"]planks['\"]\s*,\s*['\"]workbench['\"]\s*,\s*['\"]torch['\"]\s*,\s*"
        r"['\"]bricks['\"]\s*,\s*['\"]glass['\"]\s*,\s*['\"]sand['\"]\s*,\s*"
        r"['\"]leaves['\"]\s*\]"
    )
    assert order_pattern.search(html)


@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 3)
def test_hotbar_key_selection(client):
    html = client.get("/").text
    assert "event.key === '0'" in html
    assert "activeSlot = 9" in html
    assert "parseInt" in html or "Number" in html
    assert Hotbar().item_for_slot(2) == ItemType.WOOD
    assert Hotbar().item_for_slot(9) == ItemType.LEAVES


@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 4)
def test_hotbar_scroll(client):
    html = client.get("/").text
    assert "wheel" in html
    assert "deltaY" in html


@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 2)
def test_e_closes_overlay(client):
    html = client.get("/").text
    assert "overlay" in html
    assert (
        re.search(r"key\s*===\s*['\"]e['\"]", html, re.I)
        or re.search(r"key\s*\.toLowerCase\(\)\s*===\s*['\"]e['\"]", html)
        or "KeyE" in html
    )
    assert "toggle" in html or "classList" in html


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 3)
def test_craft_glass():
    ws, pr = make_services()
    cs = CraftingService(pr, world_key=ws.current_world_key())
    player = Player("Alex", Position(0, 0), Inventory({ItemType.SAND: 1}))
    recipe = next(r for r in cs.list_recipes() if r.output == ItemType.GLASS)
    result = cs.craft(player, recipe.recipe_id)
    assert result.ok
    assert player.inventory.count(ItemType.SAND) == 0
    assert player.inventory.count(ItemType.GLASS) == 1


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 4)
def test_craft_bricks():
    ws, pr = make_services()
    cs = CraftingService(pr, world_key=ws.current_world_key())
    player = Player("Alex", Position(0, 0), Inventory({ItemType.STONE: 2}))
    recipe = next(r for r in cs.list_recipes() if r.output == ItemType.BRICKS)
    result = cs.craft(player, recipe.recipe_id)
    assert result.ok
    assert player.inventory.count(ItemType.STONE) == 0
    assert player.inventory.count(ItemType.BRICKS) == 2
