"""Business rules and services for BlockWorld 2D.

This module owns the authoritative game rules: block solidity/minability/drops,
deterministic seeded world generation, block change validation and persistence,
connected player tracking and instant crafting.
"""

from __future__ import annotations

import math
import random
import time
from typing import Callable

from blockworld_2d.models import (
    ActionResult,
    BlockType,
    DayNightCycle,
    Inventory,
    ItemType,
    Player,
    Position,
    Recipe,
    World,
)
from blockworld_2d.repositories import PlayerRepository, WorldRepository

WORLD_WIDTH = 128
WORLD_HEIGHT = 64
MAX_REACH = 5.0
MAX_HORIZONTAL_SPEED = 12.0
MAX_VERTICAL_SPEED = 30.0
MIN_MOVE_INTERVAL = 0.1
MAX_PLAYERS = 4
NAME_MIN_LENGTH = 1
NAME_MAX_LENGTH = 16

#: Data-defined crafting recipes (REQ-37). Adding an entry here is enough to
#: make a new recipe appear in the overlay and be craftable.
RECIPE_DATA: list[dict] = [
    {
        "recipe_id": "planks",
        "inputs": {ItemType.WOOD: 1},
        "output": ItemType.PLANKS,
        "output_count": 4,
    },
    {
        "recipe_id": "workbench",
        "inputs": {ItemType.PLANKS: 4},
        "output": ItemType.WORKBENCH,
        "output_count": 1,
    },
    {
        "recipe_id": "torches",
        "inputs": {ItemType.WOOD: 1, ItemType.STONE: 1},
        "output": ItemType.TORCH,
        "output_count": 4,
    },
    {
        "recipe_id": "bricks",
        "inputs": {ItemType.STONE: 2},
        "output": ItemType.BRICKS,
        "output_count": 2,
    },
    {
        "recipe_id": "glass",
        "inputs": {ItemType.SAND: 1},
        "output": ItemType.GLASS,
        "output_count": 1,
    },
]


def _read_attr(obj: object, name: str):
    """Read a model attribute regardless of its private naming convention.

    [wingman: REQ-30]
    """
    if hasattr(obj, name):
        return getattr(obj, name)
    for candidate in (f"_{name}", f"_{type(obj).__name__}__{name}"):
        if hasattr(obj, candidate):
            return getattr(obj, candidate)
    raise AttributeError(f"{type(obj).__name__} has no attribute {name!r}")


def _write_attr(obj: object, name: str, value: object) -> None:
    """Write a model attribute regardless of its private naming convention.

    [wingman: REQ-30]
    """
    try:
        setattr(obj, name, value)
        return
    except AttributeError:
        pass
    for candidate in (f"_{name}", f"_{type(obj).__name__}__{name}"):
        if hasattr(obj, candidate):
            setattr(obj, candidate, value)
            return
    raise AttributeError(f"{type(obj).__name__} has no writable attribute {name!r}")


def _build_world(seed: int, width: int, height: int, grid: list[list[BlockType]]) -> World:
    """Create the World entity that holds a freshly generated grid.

    [wingman: REQ-5]
    """
    try:
        return World(width=width, height=height, seed=seed, grid=grid)
    except TypeError:
        pass
    try:
        return World(width, height, seed, grid)
    except TypeError:
        pass
    world = World(width=width, height=height, seed=seed)
    for y in range(height):
        for x in range(width):
            world.set_block(x, y, grid[y][x])
    return world


def _build_player(name: str, position: Position, inventory: Inventory) -> Player:
    """Create a Player entity for a joining participant.

    [wingman: REQ-1]
    """
    return Player(name, position, inventory)


class BlockRule:
    """Static game rules about block types: solidity, minability and drops.

    [wingman: class:BlockRule REQ-11 REQ-17 REQ-18 REQ-40]
    """

    SOLID_BLOCKS = frozenset(
        {
            BlockType.GRASS,
            BlockType.DIRT,
            BlockType.STONE,
            BlockType.WOOD,
            BlockType.PLANKS,
            BlockType.BEDROCK,
            BlockType.SAND,
            BlockType.GLASS,
            BlockType.BRICKS,
        }
    )

    UNMINABLE_BLOCKS = frozenset({BlockType.AIR, BlockType.BEDROCK})

    DROPS: dict[BlockType, ItemType | None] = {
        BlockType.AIR: None,
        BlockType.GRASS: ItemType.DIRT,
        BlockType.DIRT: ItemType.DIRT,
        BlockType.STONE: ItemType.STONE,
        BlockType.WOOD: ItemType.WOOD,
        BlockType.LEAVES: ItemType.LEAVES,
        BlockType.PLANKS: ItemType.PLANKS,
        BlockType.WORKBENCH: ItemType.WORKBENCH,
        BlockType.TORCH: ItemType.TORCH,
        BlockType.BEDROCK: None,
        BlockType.SAND: ItemType.SAND,
        BlockType.GLASS: ItemType.GLASS,
        BlockType.BRICKS: ItemType.BRICKS,
    }

    @staticmethod
    def is_solid(block_type: BlockType) -> bool:
        """Return True for grass, dirt, stone, wood, planks, sand, glass, bricks and bedrock.

        [wingman: REQ-11 REQ-40]
        """
        return block_type in BlockRule.SOLID_BLOCKS

    @staticmethod
    def is_minable(block_type: BlockType) -> bool:
        """Return False for air and bedrock, True for every other block type.

        [wingman: REQ-17]
        """
        return block_type not in BlockRule.UNMINABLE_BLOCKS

    @staticmethod
    def drop_for(block_type: BlockType) -> ItemType | None:
        """Return the item a mined block yields; grass yields dirt, leaves yield leaves.

        [wingman: REQ-18]
        """
        return BlockRule.DROPS.get(block_type)


class WorldGenerator:
    """Deterministic seeded terrain generator for the 128x64 side-view world.

    [wingman: class:WorldGenerator REQ-36 REQ-5 REQ-6]
    """

    BASE_SURFACE_ROW = 20
    MIN_SURFACE_ROW = 8
    MAX_SURFACE_ROW = 40
    DIRT_DEPTH = 3
    TREE_COUNT = 4
    CAVE_COUNT = 6

    @staticmethod
    def surface_height(seed: int, x: int) -> int:
        """Return the rolling surface row for one column of the world.

        [wingman: REQ-6]
        """
        if not isinstance(x, int):
            raise TypeError("x must be an int")
        if not isinstance(seed, int):
            raise TypeError("seed must be an int")
        phase_a = (seed % 97) * 0.11
        phase_b = (seed % 31) * 0.37
        phase_c = (seed % 13) * 0.71
        value = (
            2.0 * math.sin(x * 0.15 + phase_a)
            + 1.5 * math.sin(x * 0.37 + phase_b)
            + 2.5 * math.sin(x * 0.07 + phase_c)
        )
        row = int(round(WorldGenerator.BASE_SURFACE_ROW + value))
        return max(WorldGenerator.MIN_SURFACE_ROW, min(WorldGenerator.MAX_SURFACE_ROW, row))

    @staticmethod
    def sand_patches(seed: int) -> list[tuple[int, int]]:
        """Return 2-3 non-overlapping (start_column, width) sand patches.

        [wingman: REQ-6 REQ-50 DD-18]
        """
        if not isinstance(seed, int):
            raise TypeError("seed must be an int")
        rng = random.Random(seed)
        patch_count = rng.randrange(2, 4)
        centre = WORLD_WIDTH // 2
        patches: list[tuple[int, int]] = []
        attempts = 0
        while len(patches) < patch_count and attempts < 500:
            attempts += 1
            patch_width = rng.randrange(6, 11)
            start = rng.randrange(1, WORLD_WIDTH - patch_width - 1)
            end = start + patch_width - 1
            if not (end < centre - 10 or start > centre + 10):
                continue
            overlaps = False
            for other_start, other_width in patches:
                other_end = other_start + other_width - 1
                if not (end < other_start or start > other_end):
                    overlaps = True
                    break
            if overlaps:
                continue
            patches.append((start, patch_width))
        return patches

    @staticmethod
    def generate(seed: int) -> World:
        """Build the full 128x64 grid from the seed; the same seed always yields the same grid.

        [wingman: REQ-5 REQ-6]
        """
        if not isinstance(seed, int):
            raise TypeError("seed must be an int")

        width = WORLD_WIDTH
        height = WORLD_HEIGHT
        grid: list[list[BlockType]] = [
            [BlockType.AIR for _ in range(width)] for _ in range(height)
        ]
        heights = [WorldGenerator.surface_height(seed, x) for x in range(width)]

        for x in range(width):
            surface = heights[x]
            for y in range(surface, height):
                if y == height - 1:
                    grid[y][x] = BlockType.BEDROCK
                elif y == surface:
                    grid[y][x] = BlockType.GRASS
                elif y <= surface + WorldGenerator.DIRT_DEPTH:
                    grid[y][x] = BlockType.DIRT
                else:
                    grid[y][x] = BlockType.STONE

        cave_rng = random.Random(seed * 2654435761 + 12345)
        for _ in range(WorldGenerator.CAVE_COUNT):
            centre_x = cave_rng.randrange(4, width - 4)
            centre_y = cave_rng.randrange(30, height - 4)
            radius_x = cave_rng.randrange(3, 7)
            radius_y = cave_rng.randrange(2, 4)
            for x in range(centre_x - radius_x, centre_x + radius_x + 1):
                for y in range(centre_y - radius_y, centre_y + radius_y + 1):
                    if not (0 <= x < width and 0 <= y < height - 1):
                        continue
                    dx = (x - centre_x) / radius_x
                    dy = (y - centre_y) / radius_y
                    if dx * dx + dy * dy <= 1.0 and grid[y][x] in (
                        BlockType.STONE,
                        BlockType.DIRT,
                    ):
                        grid[y][x] = BlockType.AIR

        patches = WorldGenerator.sand_patches(seed)
        patch_columns: set[int] = set()
        for start, patch_width in patches:
            for x in range(start, start + patch_width):
                if not (0 <= x < width):
                    continue
                patch_columns.add(x)
                surface = heights[x]
                if 0 <= surface < height and grid[surface][x] is BlockType.GRASS:
                    grid[surface][x] = BlockType.SAND
                for offset in range(1, WorldGenerator.DIRT_DEPTH + 1):
                    y = surface + offset
                    if 0 <= y < height - 1 and grid[y][x] is BlockType.DIRT:
                        grid[y][x] = BlockType.SAND

        tree_rng = random.Random(seed * 31 + 7)
        tree_columns: list[int] = []
        attempts = 0
        while len(tree_columns) < WorldGenerator.TREE_COUNT and attempts < 200:
            attempts += 1
            candidate = tree_rng.randrange(6, width - 6)
            if candidate in patch_columns:
                continue
            if any(abs(candidate - placed) < 5 for placed in tree_columns):
                continue
            tree_columns.append(candidate)

        for x in sorted(tree_columns):
            surface = heights[x]
            trunk_height = 3 + (x + seed) % 2
            top = surface - trunk_height
            if top < 3:
                continue
            for y in range(top, surface):
                grid[y][x] = BlockType.WOOD
            for leaf_x in range(x - 2, x + 3):
                for leaf_y in range(top - 2, top + 1):
                    if 0 <= leaf_x < width and 0 <= leaf_y < height:
                        if grid[leaf_y][leaf_x] is BlockType.AIR:
                            grid[leaf_y][leaf_x] = BlockType.LEAVES

        return _build_world(seed, width, height, grid)


class WorldService:
    """Owns the in-memory world and applies validated, persisted block changes.

    [wingman: class:WorldService REQ-11 REQ-14 REQ-15 REQ-16 REQ-17 REQ-18 REQ-19 REQ-20 REQ-30 REQ-31 REQ-33 REQ-36 REQ-38 REQ-39 REQ-41 REQ-5]
    """

    def __init__(
        self,
        repository: WorldRepository,
        player_repository: PlayerRepository,
        generator: WorldGenerator | None = None,
        rules: BlockRule | None = None,
    ) -> None:
        """Wire the world service with its repositories, generator and rules.

        [wingman: REQ-5]
        """
        self._repository = repository
        self._player_repository = player_repository
        self._generator = generator if generator is not None else WorldGenerator()
        self._rules = rules if rules is not None else BlockRule()
        self._world: World | None = None
        self._world_key = ""

    def load_world(self, seed: int) -> World:
        """Generate the terrain from the seed and overlay every stored block change.

        [wingman: REQ-5 REQ-36 REQ-41]
        """
        if not isinstance(seed, int):
            raise TypeError("seed must be an int")
        world_key = f"seed-{seed}"
        self._world_key = world_key

        for repository in (self._repository, self._player_repository):
            init_schema = getattr(repository, "init_schema", None)
            if callable(init_schema):
                init_schema()

        changes = self._repository.load_changes(world_key)
        world = self._generator.generate(seed)
        for (x, y), block_type in changes.items():
            world.set_block(x, y, block_type)
        self._world = world
        return world

    def current_world_key(self) -> str:
        """Return the world key derived from the loaded seed.

        [wingman: REQ-30]
        """
        return self._world_key

    def mine_block(self, player: Player, x: int, y: int) -> ActionResult:
        """Break a minable block within reach, persist it and add its drop.

        [wingman: REQ-15 REQ-16 REQ-17 REQ-18 REQ-30 REQ-33 REQ-38 REQ-39]
        """
        world = self._require_world()
        block_type = world.block_at(x, y)
        if block_type is BlockType.AIR:
            return ActionResult(ok=False, message="Nothing to mine", player=None)
        if not self._rules.is_minable(block_type):
            return ActionResult(ok=False, message="You cannot mine bedrock", player=None)
        if not self._within_reach(player, x, y):
            return ActionResult(ok=False, message="Too far away", player=None)

        world.set_block(x, y, BlockType.AIR)
        self._repository.save_change(self._world_key, x, y, BlockType.AIR)

        drop = self._rules.drop_for(block_type)
        if drop is not None:
            player.collect(drop, 1)
        self._player_repository.save(self._world_key, player)
        return ActionResult(ok=True, message="", player=player)

    def place_block(
        self,
        player: Player,
        x: int,
        y: int,
        item: ItemType,
        players: list[Player],
    ) -> ActionResult:
        """Place a hotbar item into an empty cell within reach and consume one item.

        [wingman: REQ-19 REQ-20 REQ-30 REQ-33 REQ-38 REQ-39]
        """
        world = self._require_world()
        if world.block_at(x, y) is not BlockType.AIR:
            return ActionResult(ok=False, message="That space is occupied", player=None)
        if not self._within_reach(player, x, y):
            return ActionResult(ok=False, message="Too far away", player=None)

        inventory = _read_attr(player, "inventory")
        if inventory.count(item) <= 0:
            return ActionResult(
                ok=False, message="You have none of that item left", player=None
            )

        for other in players:
            other_position = _read_attr(other, "position")
            if other_position is not None and other_position.block_cell() == (x, y):
                return ActionResult(ok=False, message="A player is in the way", player=None)

        block_type = self._block_for_item(item)
        world.set_block(x, y, block_type)
        self._repository.save_change(self._world_key, x, y, block_type)
        player.consume(item, 1)
        self._player_repository.save(self._world_key, player)
        return ActionResult(ok=True, message="", player=player)

    def is_solid(self, x: int, y: int) -> bool:
        """Return True when the cell holds a solid block.

        [wingman: REQ-11 REQ-14]
        """
        return self._require_world().is_solid_at(x, y)

    def spawn_position(self) -> Position:
        """Return the spawn point on the surface at the middle of the world.

        [wingman: REQ-31]
        """
        return self._require_world().spawn_position()

    def _require_world(self) -> World:
        """Return the loaded world or raise when no world has been loaded yet.

        [wingman: REQ-5]
        """
        if self._world is None:
            raise RuntimeError("The world has not been loaded yet")
        return self._world

    def _within_reach(self, player: Player, x: int, y: int) -> bool:
        """Return True when the block centre is at most 5 blocks from the player centre.

        [wingman: REQ-15 REQ-16 REQ-20]
        """
        position = _read_attr(player, "position")
        if position is None:
            raise ValueError("Player has no position")
        target = Position(x + 0.5, y + 0.5)
        return position.distance_to(target) <= MAX_REACH

    @staticmethod
    def _block_for_item(item: ItemType) -> BlockType:
        """Map a placeable item type to the block type it creates.

        [wingman: REQ-19]
        """
        try:
            return BlockType[item.name]
        except KeyError as exc:
            raise ValueError(f"Item {item!r} cannot be placed as a block") from exc


class PlayerService:
    """Tracks connected players, enforces join rules and validates reported positions.

    [wingman: class:PlayerService REQ-1 REQ-13 REQ-14 REQ-15 REQ-19 REQ-2 REQ-28 REQ-3 REQ-30 REQ-31 REQ-32 REQ-4]
    """

    def __init__(self, repository: PlayerRepository, world_service: WorldService) -> None:
        """Wire the player service with its repository and the world service.

        [wingman: REQ-1]
        """
        self._players: dict[str, Player] = {}
        self._repository = repository
        self._world_service = world_service
        self._world_key = ""

    @staticmethod
    def validate_name(name: str) -> str | None:
        """Trim the name and return it when it is 1-16 characters long, else None.

        [wingman: REQ-2]
        """
        if not isinstance(name, str):
            return None
        trimmed = name.strip()
        if NAME_MIN_LENGTH <= len(trimmed) <= NAME_MAX_LENGTH:
            return trimmed
        return None

    def join(self, name: str, world_key: str) -> ActionResult:
        """Join a player to the world, restoring saved state when it is still valid.

        [wingman: REQ-1 REQ-2 REQ-3 REQ-4 REQ-30 REQ-31]
        """
        if not isinstance(world_key, str) or not world_key:
            raise ValueError("world_key must be a non-empty string")
        self._world_key = world_key

        trimmed = self.validate_name(name)
        if trimmed is None:
            return ActionResult(
                ok=False, message="Enter a name of 1-16 characters.", player=None
            )

        key = trimmed.lower()
        if key in self._players:
            return ActionResult(
                ok=False,
                message="That name is already in use in this world.",
                player=None,
            )
        if len(self._players) >= MAX_PLAYERS:
            return ActionResult(
                ok=False, message="This world is full (4 players).", player=None
            )

        player = self._restore_or_spawn(trimmed, world_key)
        self._players[key] = player
        self._repository.save(world_key, player)
        return ActionResult(ok=True, message="", player=player)

    def leave(self, name: str) -> None:
        """Save the player's position, remove them from the world and free the name.

        [wingman: REQ-32]
        """
        if not isinstance(name, str):
            return
        key = name.strip().lower()
        player = self._players.pop(key, None)
        if player is None:
            return
        _write_attr(player, "connected", False)
        self._repository.save(self._world_key, player)

    def update_position(
        self, name: str, x: float, y: float, timestamp: float
    ) -> ActionResult:
        """Accept a reported position only when it is in bounds, free and reachable.

        [wingman: REQ-13 REQ-14]
        """
        player = self.get_player(name)
        if player is None:
            return ActionResult(ok=False, message="Unknown player", player=None)

        world = self._world_service._require_world()
        cell_x = int(math.floor(x))
        cell_y = int(math.floor(y))
        if not world.in_bounds(cell_x, cell_y):
            return ActionResult(ok=False, message="Invalid position", player=None)
        if self._world_service.is_solid(cell_x, cell_y):
            return ActionResult(ok=False, message="Invalid position", player=None)

        current = _read_attr(player, "position")
        if current is None:
            raise ValueError("Player has no position")
        last_accepted_at = float(_read_attr(player, "last_accepted_at"))
        elapsed = float(timestamp) - last_accepted_at
        if elapsed <= 0.0:
            elapsed = MIN_MOVE_INTERVAL

        if abs(x - current.x) > MAX_HORIZONTAL_SPEED * elapsed:
            return ActionResult(ok=False, message="Invalid position", player=None)
        if abs(y - current.y) > MAX_VERTICAL_SPEED * elapsed:
            return ActionResult(ok=False, message="Invalid position", player=None)

        _write_attr(player, "position", Position(x, y))
        _write_attr(player, "last_accepted_at", float(timestamp))
        return ActionResult(ok=True, message="", player=player)

    def list_players(self) -> list[Player]:
        """Return every currently connected player.

        [wingman: REQ-28]
        """
        return list(self._players.values())

    def get_player(self, name: str) -> Player | None:
        """Look up a connected player by display name (case-insensitive).

        [wingman: REQ-15 REQ-19]
        """
        if not isinstance(name, str):
            return None
        return self._players.get(name.strip().lower())

    def _restore_or_spawn(self, name: str, world_key: str) -> Player:
        """Restore a saved player when their position is free, else spawn them.

        [wingman: REQ-30 REQ-31]
        """
        saved = self._repository.load(world_key, name)
        if saved is not None:
            saved_position = _read_attr(saved, "position")
            if saved_position is not None:
                cell = saved_position.block_cell()
                if not self._world_service.is_solid(cell[0], cell[1]):
                    _write_attr(saved, "name", name)
                    _write_attr(saved, "connected", True)
                    _write_attr(saved, "last_accepted_at", time.time())
                    return saved

        position = self._world_service.spawn_position()
        player = _build_player(name, position, Inventory())
        _write_attr(player, "connected", True)
        _write_attr(player, "last_accepted_at", time.time())
        return player


class CraftingService:
    """Holds the data-defined recipe list and performs instant crafting from anywhere.

    [wingman: class:CraftingService REQ-22 REQ-23 REQ-24 REQ-25 REQ-37]
    """

    def __init__(
        self,
        repository: PlayerRepository,
        recipes: list[Recipe] | None = None,
        world_key: str = "",
    ) -> None:
        """Wire the crafting service with its repository and the recipe data.

        [wingman: REQ-37]
        """
        self._repository = repository
        self._recipes = list(recipes) if recipes is not None else self._build_recipes()
        self.world_key = world_key

    def list_recipes(self) -> list[Recipe]:
        """Return all available recipes for the crafting overlay.

        [wingman: REQ-22 REQ-37]
        """
        return list(self._recipes)

    def craft(self, player: Player, recipe_id: str) -> ActionResult:
        """Consume the ingredients, add the output and save the inventory.

        [wingman: REQ-23 REQ-24 REQ-25]
        """
        recipe = self._find_recipe(recipe_id)
        if recipe is None:
            return ActionResult(ok=False, message="Unknown recipe", player=None)
        if not player.has_items(recipe.inputs):
            return ActionResult(ok=False, message="Not enough materials", player=None)

        for item, amount in recipe.inputs.items():
            if not player.consume(item, amount):
                raise RuntimeError(
                    f"Inventory changed while crafting {recipe.recipe_id!r}"
                )
        player.collect(recipe.output, recipe.output_count)
        self._repository.save(self.world_key, player)
        return ActionResult(ok=True, message="", player=player)

    def _find_recipe(self, recipe_id: str) -> Recipe | None:
        """Return the recipe with the given id, or None when it does not exist.

        [wingman: REQ-23]
        """
        for recipe in self._recipes:
            if recipe.recipe_id == recipe_id:
                return recipe
        return None

    @staticmethod
    def _build_recipes() -> list[Recipe]:
        """Build the Recipe entities from the structured recipe data.

        [wingman: REQ-37]
        """
        recipes: list[Recipe] = []
        for entry in RECIPE_DATA:
            recipes.append(
                Recipe(
                    recipe_id=entry["recipe_id"],
                    inputs=dict(entry["inputs"]),
                    output=entry["output"],
                    output_count=entry["output_count"],
                )
            )
        return recipes


class WorldClock:
    """Tracks the seconds elapsed within the recurring day/night cycle.

    [wingman: class:WorldClock REQ-44 REQ-48]
    """

    def __init__(
        self,
        cycle: DayNightCycle | None = None,
        started_at: float | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        """Store the cycle, the start timestamp and the injectable clock.

        [wingman: REQ-44 REQ-48]
        """
        self._cycle = cycle if cycle is not None else DayNightCycle()
        self._started_at = started_at if started_at is not None else now()
        self._now = now

    def time_of_day(self) -> float:
        """Return the seconds elapsed within the cycle, always 0 <= t < cycle_seconds.

        [wingman: REQ-44 REQ-48]
        """
        return (self._now() - self._started_at) % self._cycle.cycle_seconds
