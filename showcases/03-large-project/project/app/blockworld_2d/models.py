"""Domain models for BlockWorld 2D.

This module contains the pure domain types used by every other layer: block and
item enumerations, the world grid, player state, inventories, recipes, the
hotbar layout and the generic action result.  It imports nothing from the other
layers of the application.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class BlockType(Enum):
    """Every block type that can appear in the 128x64 grid.

    [wingman: class:BlockType REQ-17 REQ-40 REQ-6]
    """

    AIR = "air"
    GRASS = "grass"
    DIRT = "dirt"
    STONE = "stone"
    WOOD = "wood"
    LEAVES = "leaves"
    PLANKS = "planks"
    WORKBENCH = "workbench"
    TORCH = "torch"
    BEDROCK = "bedrock"
    SAND = "sand"
    GLASS = "glass"
    BRICKS = "bricks"


class ItemType(Enum):
    """Every item type a player can hold in the hotbar and inventory.

    [wingman: class:ItemType REQ-18 REQ-21 REQ-23]
    """

    DIRT = "dirt"
    STONE = "stone"
    WOOD = "wood"
    PLANKS = "planks"
    WORKBENCH = "workbench"
    TORCH = "torch"
    BRICKS = "bricks"
    GLASS = "glass"
    SAND = "sand"
    LEAVES = "leaves"


class DayPhase(str, Enum):
    """The four phases of the shared day/night cycle.

    [wingman: class:DayPhase REQ-44]
    """

    DAY = "day"
    SUNSET = "sunset"
    NIGHT = "night"
    SUNRISE = "sunrise"


#: Block types that stop player movement (REQ-40).  Kept in the domain layer so
#: that the world grid can answer solidity questions without importing services.
SOLID_BLOCK_TYPES: frozenset[BlockType] = frozenset(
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

#: Block types that form the natural surface used when resolving a spawn point.
SURFACE_BLOCK_TYPES: frozenset[BlockType] = frozenset(
    {
        BlockType.GRASS,
        BlockType.DIRT,
        BlockType.STONE,
        BlockType.BEDROCK,
        BlockType.SAND,
    }
)


@dataclass
class Position:
    """A point in world block units.

    [wingman: class:Position REQ-14 REQ-15 REQ-16 REQ-20 REQ-31]
    """

    x: float
    y: float

    def distance_to(self, other: Position) -> float:
        """Return the Euclidean distance in block units to ``other``.

        [wingman: REQ-15 REQ-16 REQ-20]
        """
        if not isinstance(other, Position):
            raise TypeError("other must be a Position")
        return math.hypot(self.x - other.x, self.y - other.y)

    def block_cell(self) -> tuple[int, int]:
        """Return the grid cell containing this position.

        [wingman: REQ-20]
        """
        return (math.floor(self.x), math.floor(self.y))


class World:
    """The single shared 128x64 block grid generated from a seed.

    [wingman: class:World REQ-11 REQ-14 REQ-15 REQ-29 REQ-31 REQ-38 REQ-40 REQ-41 REQ-5 REQ-6]
    """

    def __init__(
        self,
        width: int = 128,
        height: int = 64,
        seed: int = 0,
        grid: list[list[BlockType]] | None = None,
    ) -> None:
        """Create a world grid, defaulting to an empty air grid.

        [wingman: REQ-5 REQ-6]
        """
        if width <= 0 or height <= 0:
            raise ValueError("world dimensions must be positive")
        self.width = width
        self.height = height
        self.seed = seed
        if grid is None:
            self.grid = [
                [BlockType.AIR for _ in range(width)] for _ in range(height)
            ]
        else:
            if len(grid) != height:
                raise ValueError("grid height does not match world height")
            for row in grid:
                if len(row) != width:
                    raise ValueError("grid width does not match world width")
            self.grid = grid

    def block_at(self, x: int, y: int) -> BlockType:
        """Return the block type at a cell, air when out of bounds.

        [wingman: REQ-15 REQ-41]
        """
        if not self.in_bounds(x, y):
            return BlockType.AIR
        return self.grid[y][x]

    def set_block(self, x: int, y: int, block_type: BlockType) -> None:
        """Write a block type into the grid.

        [wingman: REQ-29 REQ-38]
        """
        if not isinstance(block_type, BlockType):
            raise TypeError("block_type must be a BlockType")
        if not self.in_bounds(x, y):
            raise ValueError(f"cell ({x}, {y}) is outside the world")
        self.grid[y][x] = block_type

    def in_bounds(self, x: int, y: int) -> bool:
        """Return True when the cell lies inside the grid.

        [wingman: REQ-14]
        """
        return 0 <= x < self.width and 0 <= y < self.height

    def is_solid_at(self, x: int, y: int) -> bool:
        """Return True when the cell holds a solid block.

        [wingman: REQ-11 REQ-14 REQ-40]
        """
        return self.block_at(x, y) in SOLID_BLOCK_TYPES

    def ground_surface_y(self, x: int) -> int:
        """Return the row of the first natural ground block in column ``x``.

        Scans from the top of the column and returns the row of the first
        GRASS, DIRT, SAND or STONE block.  Trees, leaves and player-placed
        blocks are ignored.  Returns ``self.height - 1`` when the column holds
        no ground block or ``x`` is out of bounds.

        [wingman: REQ-54 DD-17]
        """
        if x < 0 or x >= self.width:
            return self.height - 1
        ground_types = (
            BlockType.GRASS,
            BlockType.DIRT,
            BlockType.SAND,
            BlockType.STONE,
        )
        for y in range(self.height):
            if self.grid[y][x] in ground_types:
                return y
        return self.height - 1

    def spawn_position(self) -> Position:
        """Return the standing position on the surface at the middle of the world.

        [wingman: REQ-31]
        """
        middle = self.width // 2
        for offset in range(self.width):
            if offset == 0:
                columns = (middle,)
            else:
                columns = (middle + offset, middle - offset)
            for x in columns:
                if x < 0 or x >= self.width:
                    continue
                for y in range(self.height):
                    block = self.grid[y][x]
                    if block is BlockType.AIR:
                        continue
                    if block is BlockType.GRASS or block is BlockType.DIRT:
                        return Position(float(x), float(max(y - 1, 0)))
                    break
        return Position(float(middle), float(self.height - 1))


class Inventory:
    """Item counts for one player.

    [wingman: class:Inventory REQ-18 REQ-19 REQ-21 REQ-22 REQ-25 REQ-30]
    """

    def __init__(self, items: dict[ItemType, int] | None = None) -> None:
        """Create an inventory, optionally seeded with item counts.

        [wingman: REQ-18 REQ-30]
        """
        self.items: dict[ItemType, int] = {}
        if items:
            for item, amount in items.items():
                if not isinstance(item, ItemType):
                    raise TypeError("inventory keys must be ItemType values")
                if not isinstance(amount, int) or amount < 0:
                    raise ValueError("inventory counts must be non-negative integers")
                self.items[item] = amount

    def count(self, item: ItemType) -> int:
        """Return the number of items of that type held.

        [wingman: REQ-21]
        """
        if not isinstance(item, ItemType):
            raise TypeError("item must be an ItemType")
        return self.items.get(item, 0)

    def add(self, item: ItemType, amount: int) -> None:
        """Add items to the inventory.

        [wingman: REQ-18]
        """
        if not isinstance(item, ItemType):
            raise TypeError("item must be an ItemType")
        if not isinstance(amount, int) or amount <= 0:
            raise ValueError("amount must be a positive integer")
        self.items[item] = self.items.get(item, 0) + amount

    def remove(self, item: ItemType, amount: int) -> bool:
        """Remove items when enough are held, otherwise return False unchanged.

        [wingman: REQ-19 REQ-25]
        """
        if not isinstance(item, ItemType):
            raise TypeError("item must be an ItemType")
        if not isinstance(amount, int) or amount <= 0:
            raise ValueError("amount must be a positive integer")
        current = self.items.get(item, 0)
        if current < amount:
            return False
        self.items[item] = current - amount
        return True

    def has(self, required: dict[ItemType, int]) -> bool:
        """Return True when every required ingredient count is available.

        [wingman: REQ-25]
        """
        for item, amount in required.items():
            if not isinstance(item, ItemType):
                raise TypeError("required keys must be ItemType values")
            if not isinstance(amount, int) or amount < 0:
                raise ValueError("required counts must be non-negative integers")
            if self.items.get(item, 0) < amount:
                return False
        return True

    def to_dict(self) -> dict[str, int]:
        """Return serialisable item counts for persistence and the client overlay.

        [wingman: REQ-22 REQ-30]
        """
        return {
            item.value: amount
            for item, amount in self.items.items()
            if amount > 0
        }


class Player:
    """A connected or saved participant of the shared world.

    [wingman: class:Player REQ-1 REQ-14 REQ-18 REQ-19 REQ-23 REQ-25 REQ-28 REQ-30 REQ-31]
    """

    def __init__(
        self,
        name: str,
        position: Position,
        inventory: Inventory | None = None,
        connected: bool = True,
        last_accepted_at: float = 0.0,
    ) -> None:
        """Create a player with a name, position and optional saved state.

        [wingman: REQ-1 REQ-30 REQ-31]
        """
        if not isinstance(name, str) or not name:
            raise ValueError("name must be a non-empty string")
        if not isinstance(position, Position):
            raise TypeError("position must be a Position")
        self.name = name
        self.position = position
        self.inventory = inventory if inventory is not None else Inventory()
        self.connected = connected
        self.last_accepted_at = last_accepted_at

    def collect(self, item: ItemType, amount: int) -> None:
        """Add mined or crafted items to the player's inventory.

        [wingman: REQ-18 REQ-23]
        """
        self.inventory.add(item, amount)

    def consume(self, item: ItemType, amount: int) -> bool:
        """Remove items for a placement or craft, False when too few are held.

        [wingman: REQ-19 REQ-25]
        """
        return self.inventory.remove(item, amount)

    def has_items(self, required: dict[ItemType, int]) -> bool:
        """Return True when the inventory holds every required ingredient.

        [wingman: REQ-25]
        """
        return self.inventory.has(required)

    def snapshot(self) -> dict:
        """Return name, position, inventory and connected flag for broadcast.

        [wingman: REQ-28 REQ-30]
        """
        return {
            "name": self.name,
            "position": {"x": self.position.x, "y": self.position.y},
            "inventory": self.inventory.to_dict(),
            "connected": self.connected,
        }


@dataclass
class Recipe:
    """One data-defined crafting recipe: inputs, output and output count.

    [wingman: class:Recipe REQ-23 REQ-37]
    """

    recipe_id: str
    inputs: dict[ItemType, int]
    output: ItemType
    output_count: int

    def __post_init__(self) -> None:
        """Validate the recipe definition.

        [wingman: REQ-23 REQ-37]
        """
        if not isinstance(self.recipe_id, str) or not self.recipe_id:
            raise ValueError("recipe_id must be a non-empty string")
        if not isinstance(self.output, ItemType):
            raise TypeError("output must be an ItemType")
        if not isinstance(self.output_count, int) or self.output_count <= 0:
            raise ValueError("output_count must be a positive integer")
        for item, amount in self.inputs.items():
            if not isinstance(item, ItemType):
                raise TypeError("recipe inputs must be ItemType values")
            if not isinstance(amount, int) or amount <= 0:
                raise ValueError("recipe input counts must be positive integers")


class Hotbar:
    """The fixed ten-slot hotbar order shared by client and server.

    [wingman: class:Hotbar REQ-19 REQ-21]
    """

    def __init__(self, slots: list[ItemType | None] | None = None) -> None:
        """Create the hotbar with the fixed default order.

        [wingman: REQ-21]
        """
        if slots is None:
            slots = [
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
        if len(slots) != 10:
            raise ValueError("the hotbar must have exactly ten slots")
        for slot in slots:
            if slot is not None and not isinstance(slot, ItemType):
                raise TypeError("hotbar slots must be ItemType values or None")
        self.slots = slots

    def item_for_slot(self, slot: int) -> ItemType | None:
        """Resolve a hotbar slot index to its item type, or None.

        [wingman: REQ-19 REQ-21]
        """
        if not isinstance(slot, int) or isinstance(slot, bool):
            return None
        if slot < 0 or slot >= len(self.slots):
            return None
        return self.slots[slot]


class ActionResult:
    """Outcome of a server-side action: success flag, message and player.

    [wingman: class:ActionResult REQ-16 REQ-20 REQ-25 REQ-33]
    """

    def __init__(
        self,
        ok: bool,
        message: str = "",
        player: Player | None = None,
    ) -> None:
        """Create an action result.

        [wingman: REQ-16 REQ-20 REQ-25 REQ-33]
        """
        self.ok = ok
        self.message = message
        self.player = player


def _blend_color(
    start: tuple[int, int, int],
    end: tuple[int, int, int],
    factor: float,
) -> tuple[int, int, int]:
    """Linearly blend two RGB colours by ``factor`` in ``[0, 1]``.

    [wingman: REQ-46]
    """
    return (
        round(start[0] + (end[0] - start[0]) * factor),
        round(start[1] + (end[1] - start[1]) * factor),
        round(start[2] + (end[2] - start[2]) * factor),
    )


@dataclass
class DayNightCycle:
    """The shared repeating day/night cycle of the world.

    One full cycle lasts 270 seconds: 150 s day, 30 s sunset, 60 s night and
    30 s sunrise.  Every method is a pure function of the elapsed time within
    the cycle, so the server and the client derive the same phase, sky colour,
    sun/moon position, stars and night darkening from the shared time of day.

    [wingman: class:DayNightCycle REQ-44 REQ-45 REQ-46 REQ-47]
    """

    day_seconds: int = 150
    sunset_seconds: int = 30
    night_seconds: int = 60
    sunrise_seconds: int = 30

    @property
    def cycle_seconds(self) -> int:
        """Return the total length of one full cycle in seconds.

        [wingman: REQ-44]
        """
        return (
            self.day_seconds
            + self.sunset_seconds
            + self.night_seconds
            + self.sunrise_seconds
        )

    def _wrap(self, elapsed: float) -> float:
        """Return the elapsed time wrapped into ``[0, cycle_seconds)``.

        [wingman: REQ-44]
        """
        return elapsed % self.cycle_seconds

    def phase_at(self, elapsed: float) -> DayPhase:
        """Return the day phase at ``elapsed`` seconds into the cycle.

        [wingman: REQ-44]
        """
        t = self._wrap(elapsed)
        if t < self.day_seconds:
            return DayPhase.DAY
        if t < self.day_seconds + self.sunset_seconds:
            return DayPhase.SUNSET
        if t < self.day_seconds + self.sunset_seconds + self.night_seconds:
            return DayPhase.NIGHT
        return DayPhase.SUNRISE

    def sun_position(self, elapsed: float) -> tuple[float, float]:
        """Return the normalised sun position along its arc.

        The sun crosses the sky during day and sunset (0..180 s) and drops
        below the horizon afterwards.

        [wingman: REQ-45]
        """
        t = self._wrap(elapsed)
        arc = self.day_seconds + self.sunset_seconds
        progress = t / arc
        return (progress, math.sin(math.pi * progress))

    def moon_position(self, elapsed: float) -> tuple[float, float]:
        """Return the normalised moon position along the same arc.

        The moon crosses the sky during the night and is below the horizon
        during the day.

        [wingman: REQ-45]
        """
        t = self._wrap(elapsed)
        night_start = self.day_seconds + self.sunset_seconds
        night_end = night_start + self.night_seconds
        if night_start <= t < night_end:
            progress = (t - night_start) / self.night_seconds
            return (progress, math.sin(math.pi * progress))
        if t < night_start:
            progress = t / night_start
            return (progress, -math.sin(math.pi * progress))
        progress = (t - night_end) / self.sunrise_seconds
        return (1.0 - progress, -math.sin(math.pi * progress))

    def stars_visible(self, elapsed: float) -> bool:
        """Return True only during the night phase.

        [wingman: REQ-45]
        """
        return self.phase_at(elapsed) is DayPhase.NIGHT

    def sky_color(self, elapsed: float) -> tuple[int, int, int]:
        """Return the sky colour as an RGB triple, blended smoothly.

        [wingman: REQ-46]
        """
        day = (110, 170, 235)
        sunset = (240, 140, 90)
        night = (12, 18, 45)
        t = self._wrap(elapsed)
        sunset_start = self.day_seconds
        sunset_end = sunset_start + self.sunset_seconds
        night_end = sunset_end + self.night_seconds
        if t < sunset_start:
            return day
        if t < sunset_end:
            half = self.sunset_seconds / 2
            if t < sunset_start + half:
                return _blend_color(day, sunset, (t - sunset_start) / half)
            return _blend_color(sunset, night, (t - sunset_start - half) / half)
        if t < night_end:
            return night
        half = self.sunrise_seconds / 2
        if t < night_end + half:
            return _blend_color(night, sunset, (t - night_end) / half)
        return _blend_color(sunset, day, (t - night_end - half) / half)

    def night_darkening(self, elapsed: float) -> float:
        """Return the brightness multiplier for the surface at ``elapsed``.

        [wingman: REQ-47]
        """
        t = self._wrap(elapsed)
        sunset_start = self.day_seconds
        sunset_end = sunset_start + self.sunset_seconds
        night_end = sunset_end + self.night_seconds
        if t < sunset_start:
            return 1.0
        if t < sunset_end:
            progress = (t - sunset_start) / self.sunset_seconds
            return 1.0 + (0.35 - 1.0) * progress
        if t < night_end:
            return 0.35
        progress = (t - night_end) / self.sunrise_seconds
        return 0.35 + (1.0 - 0.35) * progress
