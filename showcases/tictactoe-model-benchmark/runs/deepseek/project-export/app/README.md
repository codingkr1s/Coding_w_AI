# Tic-Tac-Toe Web Game

A small server-rendered Tic-Tac-Toe game for two players sharing one device and one browser.

## What it does

- Renders a 3×3 board server-side with Jinja2.
- Players alternate placing X and O, starting with X.
- Detects wins across rows, columns, and diagonals, and draws when the board is full.
- Highlights the three cells forming the winning line.
- Rejects occupied cells, malformed cell identifiers, and moves after game over with an inline error message.
- Provides an always-available Restart button.
- Keeps exactly one shared in-memory game, so every visitor sees the same board.
- Serves all styling from its own origin — no external CSS, fonts, scripts, or images.

## Requirements

- Python 3.12
- Flask 3
- pytest (for the test suite)

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run locally

```bash
python -m tic_tac_toe_web_game.main
```

Then open <http://127.0.0.1:5000/> in your browser.

Alternatively, using the Flask CLI:

```bash
flask --app tic_tac_toe_web_game.main run
```

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT`   | `5000`  | Port the development server listens on. |

## Tests

```bash
python -m pytest
```

## Project layout

- `tic_tac_toe_web_game/models.py` — `Game`, `GameStatus`.
- `tic_tac_toe_web_game/services.py` — `GameService` (game rules).
- `tic_tac_toe_web_game/controllers.py` — `BoardController` and the Flask `create_app()` factory.
- `tic_tac_toe_web_game/main.py` — entry point exposing `app` and `GET /health`.
- `tic_tac_toe_web_game/templates/board.html` — the board page.
