# Tic-Tac-Toe

A browser-based Tic-Tac-Toe game for two players sharing one device. The
Python backend renders the 3x3 board as server-rendered HTML, keeps the
authoritative game state in a signed cookie session, and validates every move
server-side. It supports alternating X/O turns, win and draw detection, a
locked board once the game ends, and a restart button. There are no accounts,
no database, no AI and no network multiplayer.

## Install

```bash
pip install -r requirements.txt
```

## Run locally

```bash
flask --app tic_tac_toe.main run
```

or, equivalently:

```bash
python -m tic_tac_toe.main
```

Then open http://127.0.0.1:5000/ in a browser.

## Environment variables

- `SECRET_KEY` - secret used to sign the session cookie. Defaults to a
  development value; set a strong value in production.
- `PORT` - port used when running via `python -m tic_tac_toe.main`.
  Defaults to `5000`.

## Tests

```bash
python -m pytest
```
