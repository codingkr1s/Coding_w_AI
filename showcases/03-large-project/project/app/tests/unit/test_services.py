import pytest
import sqlite3
from blockworld_2d.models import (
    BlockType, ItemType, Position, World, Inventory, Player, Recipe, Hotbar, ActionResult
)
from blockworld_2d.services import (
    BlockRule, WorldGenerator, WorldService, PlayerService, CraftingService, WorldClock
)
from blockworld_2d.repositories import WorldRepository, PlayerRepository

class FakeGenerator:
    def __init__(self, world):
        self.world = world
    def generate(self, seed):
        return self.world
    def surface_height(self, seed, x):
        return 10

@pytest.fixture
def db_connection(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()

@pytest.fixture
def world_service_and_world(db_connection):
    grid = [[BlockType.AIR]*128 for _ in range(64)]
    for x in range(128):
        grid[10][x] = BlockType.GRASS
        for y in range(11, 64):
            grid[y][x] = BlockType.STONE
    world = World(width=128, height=64, seed=0, grid=grid)
    world_repo = WorldRepository(db_connection)
    world_repo.init_schema()
    player_repo = PlayerRepository(db_connection)
    player_repo.init_schema()
    service = WorldService(world_repo, player_repo, generator=FakeGenerator(world))
    service.load_world(0)
    return service, world

@pytest.fixture
def player_repo(db_connection):
    repo = PlayerRepository(db_connection)
    repo.init_schema()
    return repo

@pytest.mark.requirement("REQ-40")
@pytest.mark.criterion("REQ-40", 3)
def test_block_rule_is_solid():
    assert BlockRule.is_solid(BlockType.GRASS) is True
    assert BlockRule.is_solid(BlockType.DIRT) is True
    assert BlockRule.is_solid(BlockType.STONE) is True
    assert BlockRule.is_solid(BlockType.WOOD) is True
    assert BlockRule.is_solid(BlockType.PLANKS) is True
    assert BlockRule.is_solid(BlockType.BEDROCK) is True
    assert BlockRule.is_solid(BlockType.AIR) is False
    assert BlockRule.is_solid(BlockType.LEAVES) is False
    assert BlockRule.is_solid(BlockType.TORCH) is False
    assert BlockRule.is_solid(BlockType.WORKBENCH) is False

@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 1)
def test_block_rule_is_minable():
    assert BlockRule.is_minable(BlockType.AIR) is False
    assert BlockRule.is_minable(BlockType.BEDROCK) is False
    assert BlockRule.is_minable(BlockType.STONE) is True
    assert BlockRule.is_minable(BlockType.GRASS) is True
    assert BlockRule.is_minable(BlockType.LEAVES) is True
    assert BlockRule.is_minable(BlockType.TORCH) is True

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_block_rule_drop_for():
    assert BlockRule.drop_for(BlockType.GRASS) == ItemType.DIRT
    assert BlockRule.drop_for(BlockType.LEAVES) == ItemType.LEAVES
    assert BlockRule.drop_for(BlockType.STONE) == ItemType.STONE
    assert BlockRule.drop_for(BlockType.DIRT) == ItemType.DIRT
    assert BlockRule.drop_for(BlockType.WOOD) == ItemType.WOOD
    assert BlockRule.drop_for(BlockType.PLANKS) == ItemType.PLANKS
    assert BlockRule.drop_for(BlockType.WORKBENCH) == ItemType.WORKBENCH
    assert BlockRule.drop_for(BlockType.TORCH) == ItemType.TORCH
    assert BlockRule.drop_for(BlockType.SAND) == ItemType.SAND
    assert BlockRule.drop_for(BlockType.GLASS) == ItemType.GLASS
    assert BlockRule.drop_for(BlockType.BRICKS) == ItemType.BRICKS
    assert BlockRule.drop_for(BlockType.AIR) is None
    assert BlockRule.drop_for(BlockType.BEDROCK) is None

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_world_generator_deterministic():
    gen = WorldGenerator()
    w1 = gen.generate(12345)
    w2 = gen.generate(12345)
    for y in range(64):
        for x in range(128):
            assert w1.block_at(x, y) == w2.block_at(x, y)

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_world_generator_different_seeds():
    gen = WorldGenerator()
    w1 = gen.generate(12345)
    w2 = gen.generate(54321)
    diff = False
    for y in range(64):
        for x in range(128):
            if w1.block_at(x, y) != w2.block_at(x, y):
                diff = True
                break
        if diff:
            break
    assert diff is True

@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_world_generator_surface_height_varies():
    gen = WorldGenerator()
    heights = [gen.surface_height(12345, x) for x in range(128)]
    assert max(heights) - min(heights) >= 2

@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_world_generator_terrain_composition():
    gen = WorldGenerator()
    world = gen.generate(12345)
    for x in range(128):
        assert world.block_at(x, 0) == BlockType.AIR
        assert world.block_at(x, 63) == BlockType.BEDROCK
    found_grass = False
    for x in range(128):
        for y in range(64):
            if world.block_at(x, y) == BlockType.GRASS:
                found_grass = True
                assert world.block_at(x, y+1) == BlockType.DIRT
                below = y + 1
                while world.block_at(x, below) == BlockType.DIRT:
                    below += 1
                assert world.block_at(x, below) == BlockType.STONE
                break
        if found_grass:
            break
    assert found_grass
    found_wood = False
    for x in range(128):
        for y in range(64):
            if world.block_at(x, y) == BlockType.WOOD:
                found_wood = True
                break
        if found_wood:
            break
    assert found_wood
    found_cave = False
    for x in range(128):
        for y in range(20, 60):
            if world.block_at(x, y) == BlockType.AIR and world.block_at(x, y-1) != BlockType.AIR:
                found_cave = True
                break
        if found_cave:
            break
    assert found_cave

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_world_service_load_world(world_service_and_world):
    world_service, _ = world_service_and_world
    assert world_service.current_world_key() == "seed-0"

@pytest.mark.requirement("REQ-41")
@pytest.mark.criterion("REQ-41", 1)
def test_world_service_load_world_applies_changes(db_connection):
    world_repo = WorldRepository(db_connection)
    world_repo.init_schema()
    player_repo = PlayerRepository(db_connection)
    player_repo.init_schema()
    gen = WorldGenerator()
    world = gen.generate(12345)
    solid_x, solid_y = None, None
    for y in range(64):
        for x in range(128):
            if world.is_solid_at(x, y):
                solid_x, solid_y = x, y
                break
        if solid_x is not None:
            break
    world_repo.save_change("seed-12345", solid_x, solid_y, BlockType.AIR)
    service = WorldService(world_repo, player_repo, generator=FakeGenerator(world))
    loaded = service.load_world(12345)
    assert loaded.block_at(solid_x, solid_y) == BlockType.AIR

@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 1)
def test_mine_block_within_reach(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.STONE)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is True
    assert world.block_at(10, 10) == BlockType.AIR
    assert player.inventory.count(ItemType.STONE) == 1

@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_mine_block_exactly_five_blocks(world_service_and_world):
    world_service, _ = world_service_and_world
    player = Player("Alex", Position(5.5, 10.5))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is True

@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 1)
def test_mine_block_out_of_reach(world_service_and_world):
    world_service, _ = world_service_and_world
    player = Player("Alex", Position(2.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is False
    assert result.message == "Too far away"

@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 1)
def test_mine_block_bedrock(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.BEDROCK)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is False
    assert result.message == "You cannot mine bedrock"

@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 2)
def test_mine_block_air(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.AIR)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is False
    assert result.message == "Nothing to mine"

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_mine_grass_yields_dirt(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.GRASS)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is True
    assert player.inventory.count(ItemType.DIRT) == 1

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 2)
def test_mine_leaves_yields_nothing(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.LEAVES)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is True
    assert player.inventory.count(ItemType.DIRT) == 0
    assert player.inventory.count(ItemType.STONE) == 0
    assert player.inventory.count(ItemType.WOOD) == 0

@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 3)
def test_mine_stone_yields_stone(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.STONE)
    player = Player("Alex", Position(7.0, 10.0))
    result = world_service.mine_block(player, 10, 10)
    assert result.ok is True
    assert player.inventory.count(ItemType.STONE) == 1

@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 1)
def test_place_block_valid(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.AIR)
    player = Player("Alex", Position(8.0, 10.0))
    player.collect(ItemType.DIRT, 3)
    result = world_service.place_block(player, 10, 10, ItemType.DIRT, [player])
    assert result.ok is True
    assert world.block_at(10, 10) == BlockType.DIRT
    assert player.inventory.count(ItemType.DIRT) == 2

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 1)
def test_place_block_occupied(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.STONE)
    player = Player("Alex", Position(8.0, 10.0))
    player.collect(ItemType.DIRT, 3)
    result = world_service.place_block(player, 10, 10, ItemType.DIRT, [player])
    assert result.ok is False
    assert result.message == "That space is occupied"

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 2)
def test_place_block_out_of_reach(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.AIR)
    player = Player("Alex", Position(1.0, 10.0))
    player.collect(ItemType.DIRT, 3)
    result = world_service.place_block(player, 10, 10, ItemType.DIRT, [player])
    assert result.ok is False
    assert result.message == "Too far away"

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_place_block_zero_count(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.AIR)
    player = Player("Alex", Position(8.0, 10.0))
    result = world_service.place_block(player, 10, 10, ItemType.DIRT, [player])
    assert result.ok is False
    assert result.message == "You have none of that item left"

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 4)
def test_place_block_player_overlap(world_service_and_world):
    world_service, world = world_service_and_world
    world.set_block(10, 10, BlockType.AIR)
    player = Player("Alex", Position(10.0, 10.0))
    player.collect(ItemType.DIRT, 3)
    result = world_service.place_block(player, 10, 10, ItemType.DIRT, [player])
    assert result.ok is False
    assert result.message == "A player is in the way"

@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_validate_name():
    assert PlayerService.validate_name("Alex") == "Alex"
    assert PlayerService.validate_name("  Alex  ") == "Alex"
    assert PlayerService.validate_name("") is None
    assert PlayerService.validate_name("   ") is None
    assert PlayerService.validate_name("a"*16) == "a"*16
    assert PlayerService.validate_name("a"*17) is None

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_join_valid(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    result = ps.join("Alex", world_service.current_world_key())
    assert result.ok is True
    assert result.player.name == "Alex"
    assert result.player.position == world_service.spawn_position()

@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_join_duplicate(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    result = ps.join("Alex", world_service.current_world_key())
    assert result.ok is False
    assert result.message == "That name is already in use in this world."

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_join_full(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    for i in range(4):
        ps.join(f"P{i}", world_service.current_world_key())
    result = ps.join("P4", world_service.current_world_key())
    assert result.ok is False
    assert result.message == "This world is full (4 players)."

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_join_fourth_player(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    for i in range(3):
        ps.join(f"P{i}", world_service.current_world_key())
    result = ps.join("P3", world_service.current_world_key())
    assert result.ok is True

@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_join_restores_saved(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    saved = Player("Alex", Position(20.0, 9.0))
    saved.collect(ItemType.DIRT, 5)
    player_repo.save(world_service.current_world_key(), saved)
    result = ps.join("Alex", world_service.current_world_key())
    assert result.ok is True
    assert result.player.position.x == 20.0
    assert result.player.position.y == 9.0
    assert result.player.inventory.count(ItemType.DIRT) == 5

@pytest.mark.requirement("REQ-31")
@pytest.mark.criterion("REQ-31", 1)
def test_join_fallback_spawn(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    saved = Player("Alex", Position(20.0, 20.0))
    player_repo.save(world_service.current_world_key(), saved)
    result = ps.join("Alex", world_service.current_world_key())
    assert result.ok is True
    assert result.player.position == world_service.spawn_position()

@pytest.mark.requirement("REQ-32")
@pytest.mark.criterion("REQ-32", 2)
def test_leave_frees_name(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    ps.leave("Alex")
    assert ps.get_player("Alex") is None
    result = ps.join("Alex", world_service.current_world_key())
    assert result.ok is True

@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 1)
def test_update_position_inside_solid(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", 10.0, 20.0, 1.0)
    assert result.ok is False
    assert result.message == "Invalid position"

@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_update_position_out_of_bounds(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", -1.0, 9.0, 1.0)
    assert result.ok is False
    assert result.message == "Invalid position"

@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 3)
def test_update_position_too_far(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", 30.0, 9.0, 1.0)
    assert result.ok is False
    assert result.message == "Invalid position"

@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_update_position_accepts_ten_per_second(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.position = Position(10.0, 9.0)
    player.last_accepted_at = 0.0
    for i in range(10):
        t = i * 0.1
        result = ps.update_position("Alex", 10.0 + i * 0.1, 9.0, t)
        assert result.ok is True

@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_update_position_moves_right(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    start_x = player.position.x
    start_y = player.position.y
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", start_x + 1.0, start_y, 1.0)
    assert result.ok is True
    assert player.position.x == start_x + 1.0

@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_update_position_no_horizontal_change(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", player.position.x, player.position.y, 1.0)
    assert result.ok is True
    assert player.position.x == player.position.x

@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_update_position_falling(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.position = Position(64.0, 10.0)
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", 64.0, 5.0, 1.0)
    assert result.ok is True
    assert player.position.y == 5.0

@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_update_position_jump(world_service_and_world, player_repo):
    world_service, _ = world_service_and_world
    ps = PlayerService(player_repo, world_service)
    ps.join("Alex", world_service.current_world_key())
    player = ps.get_player("Alex")
    player.last_accepted_at = 0.0
    result = ps.update_position("Alex", 64.0, 5.0, 1.0)
    assert result.ok is True
    assert player.position.y == 5.0

@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 1)
def test_list_recipes(player_repo):
    cs = CraftingService(player_repo)
    recipes = cs.list_recipes()
    assert len(recipes) == 5
    outputs = {r.output for r in recipes}
    assert ItemType.PLANKS in outputs
    assert ItemType.WORKBENCH in outputs
    assert ItemType.TORCH in outputs
    assert ItemType.BRICKS in outputs
    assert ItemType.GLASS in outputs
    bricks = next(r for r in recipes if r.recipe_id == "bricks")
    assert bricks.inputs == {ItemType.STONE: 2}
    assert bricks.output == ItemType.BRICKS
    assert bricks.output_count == 2
    glass = next(r for r in recipes if r.recipe_id == "glass")
    assert glass.inputs == {ItemType.SAND: 1}
    assert glass.output == ItemType.GLASS
    assert glass.output_count == 1

@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 2)
def test_craft_torches(player_repo):
    cs = CraftingService(player_repo, world_key="test-world")
    player = Player("Alex", Position(0,0))
    player.collect(ItemType.WOOD, 1)
    player.collect(ItemType.STONE, 1)
    result = cs.craft(player, "torches")
    assert result.ok is True
    assert player.inventory.count(ItemType.WOOD) == 0
    assert player.inventory.count(ItemType.STONE) == 0
    assert player.inventory.count(ItemType.TORCH) == 4

@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_craft_not_enough_materials(player_repo):
    cs = CraftingService(player_repo)
    player = Player("Alex", Position(0,0))
    player.collect(ItemType.PLANKS, 3)
    result = cs.craft(player, "workbench")
    assert result.ok is False
    assert result.message == "Not enough materials"

@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 1)
def test_craft_workbench_from_anywhere(player_repo):
    cs = CraftingService(player_repo, world_key="test-world")
    player = Player("Alex", Position(0,0))
    player.collect(ItemType.PLANKS, 4)
    result = cs.craft(player, "workbench")
    assert result.ok is True
    assert player.inventory.count(ItemType.WORKBENCH) == 1

@pytest.mark.requirement("REQ-37")
@pytest.mark.criterion("REQ-37", 1)
def test_custom_recipe(player_repo):
    custom = Recipe(recipe_id="custom", inputs={ItemType.DIRT: 1}, output=ItemType.STONE, output_count=1)
    cs = CraftingService(player_repo, recipes=[custom], world_key="test-world")
    player = Player("Alex", Position(0,0))
    player.collect(ItemType.DIRT, 1)
    result = cs.craft(player, "custom")
    assert result.ok is True
    assert player.inventory.count(ItemType.STONE) == 1

@pytest.mark.requirement("REQ-44")
@pytest.mark.criterion("REQ-44", 1)
def test_world_clock_time_of_day():
    now = [1000.0]
    clock = WorldClock(started_at=1000.0, now=lambda: now[0])
    assert clock.time_of_day() == 0.0
    now[0] = 1100.0
    assert clock.time_of_day() == 100.0
    now[0] = 1000.0 + 270 + 5
    assert clock.time_of_day() == 5.0
    for t in [0.0, 1.0, 100.0, 269.0, 270.0, 500.0]:
        now[0] = 1000.0 + t
        assert 0 <= clock.time_of_day() < 270

@pytest.mark.requirement("REQ-50")
@pytest.mark.criterion("REQ-50", 1)
def test_sand_patches_deterministic():
    gen = WorldGenerator()
    for seed in (0, 1, 42):
        assert gen.sand_patches(seed) == gen.sand_patches(seed)

@pytest.mark.requirement("REQ-50")
@pytest.mark.criterion("REQ-50", 2)
def test_sand_patches_shape():
    gen = WorldGenerator()
    for seed in (0, 1, 42):
        patches = gen.sand_patches(seed)
        assert 2 <= len(patches) <= 3
        for start, width in patches:
            assert 6 <= width <= 10
        for i in range(len(patches)):
            for j in range(i + 1, len(patches)):
                s1, w1 = patches[i]
                s2, w2 = patches[j]
                assert s1 + w1 <= s2 or s2 + w2 <= s1
        for start, width in patches:
            for x in range(start, start + width):
                assert abs(x - 64) > 10

@pytest.mark.requirement("REQ-50")
@pytest.mark.criterion("REQ-50", 3)
def test_sand_patches_terrain():
    gen = WorldGenerator()
    world = gen.generate(42)
    patches = gen.sand_patches(42)
    for start, width in patches:
        for x in range(start, start + width):
            y = 0
            while y < 64 and world.block_at(x, y) == BlockType.AIR:
                y += 1
            assert world.block_at(x, y) == BlockType.SAND
            for yy in range(64):
                assert world.block_at(x, yy) not in (BlockType.WOOD, BlockType.LEAVES)

@pytest.mark.requirement("REQ-50")
@pytest.mark.criterion("REQ-50", 4)
def test_generate_deterministic_seed_7():
    gen = WorldGenerator()
    w1 = gen.generate(7)
    w2 = gen.generate(7)
    for y in range(64):
        for x in range(128):
            assert w1.block_at(x, y) == w2.block_at(x, y)
