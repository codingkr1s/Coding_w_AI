import pytest
from blockworld_2d.models import (
    BlockType, ItemType, Position, World, Inventory, Player, Recipe, Hotbar, ActionResult,
    DayNightCycle, DayPhase
)

@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 1)
def test_position_distance_to():
    p1 = Position(0.0, 0.0)
    p2 = Position(3.0, 4.0)
    assert p1.distance_to(p2) == 5.0

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 4)
def test_position_block_cell():
    p = Position(3.0, 4.0)
    assert p.block_cell() == (3, 4)

@pytest.mark.requirement("REQ-41")
@pytest.mark.criterion("REQ-41", 1)
def test_world_block_at_out_of_bounds():
    world = World(width=10, height=10, seed=0, grid=[[BlockType.AIR]*10 for _ in range(10)])
    assert world.block_at(-1, 0) == BlockType.AIR
    assert world.block_at(10, 0) == BlockType.AIR

@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 1)
def test_world_set_block():
    world = World(width=10, height=10, seed=0, grid=[[BlockType.AIR]*10 for _ in range(10)])
    world.set_block(2, 3, BlockType.STONE)
    assert world.block_at(2, 3) == BlockType.STONE

@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_world_in_bounds():
    world = World(width=10, height=10, seed=0, grid=[[BlockType.AIR]*10 for _ in range(10)])
    assert world.in_bounds(0, 0) is True
    assert world.in_bounds(9, 9) is True
    assert world.in_bounds(-1, 0) is False
    assert world.in_bounds(10, 0) is False

@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_world_is_solid_at():
    grid = [[BlockType.AIR]*10 for _ in range(10)]
    grid[5][5] = BlockType.STONE
    world = World(width=10, height=10, seed=0, grid=grid)
    assert world.is_solid_at(5, 5) is True
    assert world.is_solid_at(0, 0) is False

@pytest.mark.requirement("REQ-31")
@pytest.mark.criterion("REQ-31", 2)
def test_world_spawn_position():
    grid = [[BlockType.AIR]*10 for _ in range(20)]
    for x in range(10):
        grid[10][x] = BlockType.GRASS
        for y in range(11, 20):
            grid[y][x] = BlockType.STONE
    world = World(width=10, height=20, seed=0, grid=grid)
    pos = world.spawn_position()
    assert pos.x == 5.0
    assert world.block_at(int(pos.x), int(pos.y)) == BlockType.AIR
    assert world.is_solid_at(int(pos.x), int(pos.y)+1) is True

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_inventory_count_add_remove():
    inv = Inventory()
    assert inv.count(ItemType.DIRT) == 0
    inv.add(ItemType.DIRT, 5)
    assert inv.count(ItemType.DIRT) == 5
    assert inv.remove(ItemType.DIRT, 3) is True
    assert inv.count(ItemType.DIRT) == 2
    assert inv.remove(ItemType.DIRT, 3) is False
    assert inv.count(ItemType.DIRT) == 2

@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_inventory_has():
    inv = Inventory({ItemType.DIRT: 5, ItemType.STONE: 2})
    assert inv.has({ItemType.DIRT: 3}) is True
    assert inv.has({ItemType.DIRT: 6}) is False
    assert inv.has({ItemType.DIRT: 3, ItemType.STONE: 2}) is True

@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 1)
def test_inventory_to_dict():
    inv = Inventory({ItemType.DIRT: 5})
    assert inv.to_dict() == {"dirt": 5}

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_player_collect_consume():
    p = Player("Alex", Position(0,0))
    p.collect(ItemType.DIRT, 3)
    assert p.inventory.count(ItemType.DIRT) == 3
    assert p.consume(ItemType.DIRT, 2) is True
    assert p.inventory.count(ItemType.DIRT) == 1
    assert p.consume(ItemType.DIRT, 2) is False
    assert p.inventory.count(ItemType.DIRT) == 1

@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_player_has_items():
    p = Player("Alex", Position(0,0))
    p.collect(ItemType.DIRT, 3)
    assert p.has_items({ItemType.DIRT: 2}) is True
    assert p.has_items({ItemType.DIRT: 4}) is False

@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 1)
def test_player_snapshot():
    p = Player("Alex", Position(1.0, 2.0))
    p.collect(ItemType.DIRT, 3)
    snap = p.snapshot()
    assert snap["name"] == "Alex"
    assert snap["position"]["x"] == 1.0
    assert snap["position"]["y"] == 2.0
    assert snap["inventory"] == {"dirt": 3}
    assert snap["connected"] is True

@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 1)
def test_hotbar_item_for_slot():
    hb = Hotbar()
    assert hb.item_for_slot(0) == ItemType.DIRT
    assert hb.item_for_slot(1) == ItemType.STONE
    assert hb.item_for_slot(2) == ItemType.WOOD
    assert hb.item_for_slot(3) == ItemType.PLANKS
    assert hb.item_for_slot(4) == ItemType.WORKBENCH
    assert hb.item_for_slot(5) == ItemType.TORCH
    assert hb.item_for_slot(6) == ItemType.BRICKS
    assert hb.item_for_slot(7) == ItemType.GLASS
    assert hb.item_for_slot(8) == ItemType.SAND
    assert hb.item_for_slot(9) == ItemType.LEAVES
    assert hb.item_for_slot(10) is None
    assert hb.item_for_slot(-1) is None

@pytest.mark.requirement("REQ-33")
@pytest.mark.criterion("REQ-33", 1)
def test_action_result():
    ar = ActionResult(True, "ok", None)
    assert ar.ok is True
    assert ar.message == "ok"
    assert ar.player is None

@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 1)
def test_recipe():
    r = Recipe(recipe_id="test", inputs={ItemType.WOOD: 1}, output=ItemType.PLANKS, output_count=4)
    assert r.recipe_id == "test"
    assert r.inputs == {ItemType.WOOD: 1}
    assert r.output == ItemType.PLANKS
    assert r.output_count == 4

@pytest.mark.requirement("REQ-44")
@pytest.mark.criterion("REQ-44", 1)
def test_daynight_cycle_seconds():
    assert DayNightCycle().cycle_seconds == 270

@pytest.mark.requirement("REQ-44")
@pytest.mark.criterion("REQ-44", 1)
def test_daynight_phase_at():
    c = DayNightCycle()
    assert c.phase_at(0) == DayPhase.DAY
    assert c.phase_at(149.9) == DayPhase.DAY
    assert c.phase_at(150) == DayPhase.SUNSET
    assert c.phase_at(179.9) == DayPhase.SUNSET
    assert c.phase_at(180) == DayPhase.NIGHT
    assert c.phase_at(239.9) == DayPhase.NIGHT
    assert c.phase_at(240) == DayPhase.SUNRISE
    assert c.phase_at(269.9) == DayPhase.SUNRISE
    assert c.phase_at(270) == DayPhase.DAY
    assert c.phase_at(300) == DayPhase.DAY

@pytest.mark.requirement("REQ-45")
@pytest.mark.criterion("REQ-45", 1)
def test_daynight_sun_moon_stars():
    c = DayNightCycle()
    assert c.sun_position(75)[1] > 0
    assert c.sun_position(210)[1] < 0
    assert c.moon_position(210)[1] > 0
    assert c.moon_position(75)[1] < 0
    assert c.stars_visible(210) is True
    assert c.stars_visible(75) is False

@pytest.mark.requirement("REQ-46")
@pytest.mark.criterion("REQ-46", 1)
def test_daynight_sky_color():
    c = DayNightCycle()
    assert c.sky_color(75) == (110, 170, 235)
    assert c.sky_color(210) == (12, 18, 45)

@pytest.mark.requirement("REQ-46")
@pytest.mark.criterion("REQ-46", 1)
def test_daynight_sky_color_gradual_sunset():
    c = DayNightCycle()
    prev = c.sky_color(150)
    for t in range(151, 181):
        cur = c.sky_color(t)
        for a, b in zip(prev, cur):
            assert abs(a - b) <= 40
        prev = cur

@pytest.mark.requirement("REQ-47")
@pytest.mark.criterion("REQ-47", 1)
def test_daynight_night_darkening():
    c = DayNightCycle()
    assert c.night_darkening(75) == 1.0
    assert c.night_darkening(210) == 0.35
    assert 0.35 < c.night_darkening(165) < 1.0
    for t in range(0, 270):
        assert c.night_darkening(t) >= 0.35

@pytest.mark.requirement("REQ-54")
@pytest.mark.criterion("REQ-54", 1)
def test_world_ground_surface_y_ignores_trees():
    grid = [[BlockType.AIR] * 3 for _ in range(8)]
    # column 1: tree on top, ground surface at row 4
    grid[1][1] = BlockType.LEAVES
    grid[2][1] = BlockType.WOOD
    grid[3][1] = BlockType.WOOD
    grid[4][1] = BlockType.GRASS
    grid[5][1] = BlockType.DIRT
    grid[6][1] = BlockType.STONE
    grid[7][1] = BlockType.STONE
    # column 0: sand on top at row 5
    grid[5][0] = BlockType.SAND
    grid[6][0] = BlockType.DIRT
    grid[7][0] = BlockType.STONE
    # column 2: all air
    world = World(width=3, height=8, seed=0, grid=grid)
    assert world.ground_surface_y(1) == 4
    assert world.ground_surface_y(0) == 5
    assert world.ground_surface_y(2) == 7
    assert world.ground_surface_y(-1) == 7
    assert world.ground_surface_y(3) == 7
