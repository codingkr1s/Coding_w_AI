# Battleships — Hot Seat

A browser-based, hot-seat naval strategy game for two human players sharing one
device. Each player enters a display name, places a fleet of five ships
(lengths 2, 3, 3, 4 and 5) on their own 8x8 board, and then the players
alternate attacks behind a handover screen until one fleet is sunk.

The backend is a Python REST API (FastAPI + Uvicorn) that persists the complete
game state in SQLite, so a game survives a page refresh and a backend restart.
Each player holds a secret 128-bit token that is required to see their own
unhit ship positions; the public game state never exposes unhit ship
coordinates.

## Features

- Create a game with two player names (max 20 characters each).
- Manual ship placement (click a cell with a horizontal or vertical orientation)
  or automatic placement of the whole fleet.
- Invalid placements (off the board, overlapping) are rejected and leave the
  board unchanged.
- A fleet can only be confirmed once all five ships are placed.
- A handover screen hides both boards whenever the active player changes,
  including between the two placement phases.
- Attacks resolve as HIT or MISS; already attacked cells and out-of-bounds cells
  are rejected without consuming the turn.
- Sunk ships are detected and reported; the game ends when a whole fleet is
  destroyed and the winner is announced.
- Ordered attack history is shown to both players.
- A finished game can be followed by a new game without deleting the old one.

## Requirements

- Python 3.12

## Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run locally

Single command (starts the backend, serves the frontend and creates the SQLite
schema on startup):

```bash
uvicorn battleships_hot_seat.main:app --host 127.0.0.1 --port 8000
```

Alternatively:

```bash
python -m battleships_hot_seat.main
```

Then open <http://127.0.0.1:8000/> in a browser. The interactive API docs are at
<http://127.0.0.1:8000/docs> and the health check at
<http://127.0.0.1:8000/health>.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `BATTLESHIPS_DB_PATH` | `battleships.db` | Path of the SQLite database file. The schema is created automatically on startup. |
| `BATTLESHIPS_HOST` | `127.0.0.1` | Bind host used by `python -m battleships_hot_seat.main`. |
| `BATTLESHIPS_PORT` | `8000` | Bind port used by `python -m battleships_hot_seat.main`. |

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/games` | Create a game; returns the game id and both players with their tokens. |
| `GET` | `/api/games/{game_id}` | Token-free public state (status, current player, handover, attack history, sunk cells). |
| `GET` | `/api/games/{game_id}/board?token=...` | The caller's own ships. |
| `POST` | `/api/games/{game_id}/ships` | Place one ship. |
| `PUT` | `/api/games/{game_id}/ships/{ship_id}` | Move a placed ship. |
| `POST` | `/api/games/{game_id}/ships/auto` | Replace the caller's fleet with a generated one. |
| `POST` | `/api/games/{game_id}/ready` | Confirm (lock) the caller's fleet. |
| `POST` | `/api/games/{game_id}/handover` | Confirm the handover as the incoming player. |
| `POST` | `/api/games/{game_id}/attacks` | Attack a cell. |
| `POST` | `/api/games/{game_id}/new` | Start a successor game from a finished one. |
| `GET` | `/health` | Health check, returns `{"status": "ok"}`. |

Every API error is returned as a JSON object with a human-readable `message`
and an appropriate HTTP status code.

## Project layout

```
battleships_hot_seat/
  __init__.py
  main.py          # ASGI entry point (create_app / app)
  models.py        # Game, Player, Ship, Attack, Coordinate, enums
  repositories.py  # GameRepository, AttackRepository (SQLite)
  services.py      # GameRules, GameService
  controllers.py   # GameController (FastAPI router)
  static/          # index.html, styles.css, app.js
```

## Run the tests

```bash
python -m pytest
```
