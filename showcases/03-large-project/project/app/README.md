# BlockWorld 2D

BlockWorld 2D is a browser-based, side-view sandbox game in a Minecraft-like
pixel-art style. A single shared 128x64 world is generated deterministically
from a configured seed and persisted in SQLite. Up to four players join by
display name, walk and jump around, mine and place blocks, craft simple items
and light caves with torches.

The Python WebSocket server is authoritative over block state, inventories and
crafting, while each browser simulates its own movement at 60 fps for smooth
play. World changes plus per-player inventory and position survive refreshes
and server restarts.

## Features

- Deterministic seeded terrain: sky, rolling grass surface, dirt, stone, trees,
caves and an unminable bedrock bottom row.
- Join from a start screen with a display name (1-16 characters, unique, at
most 4 players connected).
- Client-side physics with server-side validation of reported positions.
- Mining within 5 blocks of the player, with per-block drops (grass yields
dirt, leaves yield nothing, bedrock and air cannot be mined).
- Nine-slot hotbar and block placement with reach, occupancy and body-overlap
checks.
- Crafting overlay (key `E`) with data-defined recipes: 1 wood -> 4 planks,
4 planks -> 1 workbench, 1 wood + 1 stone -> 4 torches.
- Torch glow and depth darkening rendered on the canvas.
- Every accepted block change is committed to SQLite before it is acknowledged
and broadcast to all connected players.

## Requirements

- Python 3.12

## Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run locally

```bash
uvicorn blockworld_2d.main:app --reload
```

Then open <http://127.0.0.1:8000/> in a browser. The WebSocket endpoint lives at
`/ws` and a health probe is available at `GET /health`, which returns
`{"status": "ok"}`.

## Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| `BLOCKWORLD_DB` | `blockworld.db` | Path to the SQLite database file holding block changes and player state. |
| `BLOCKWORLD_SEED` | `1337` | World seed. The same seed always produces the same terrain. |

Example:

```bash
BLOCKWORLD_DB=./data/world.db BLOCKWORLD_SEED=42 uvicorn blockworld_2d.main:app
```

## Tests

```bash
python -m pytest
```
