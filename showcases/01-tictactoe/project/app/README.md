# Tic-Tac-Toe

A small server-rendered Tic-Tac-Toe game for two players sharing one device and
one browser.

Players alternate placing **X** and **O** on a 3x3 board by submitting plain
HTML forms. The board, the current player and the game status live in a
server-side session identified by an opaque cookie, so there is no database, no
account, no AI and no external asset: the page is fully playable with
JavaScript disabled and makes no outbound network requests.

The backend detects wins (row, column or diagonal) and draws, rejects invalid
moves (occupied square, out-of-range or missing square identifier, move after
the game has ended) with HTTP 400 and an inline notice, and offers a restart
button that clears the board and gives the move back to X.

## Project layout

```
.
├── tic_tac_toe/
│   ├── __init__.py
│   ├── main.py          # FastAPI app factory + ASGI entry point
│   ├── controllers.py   # GameController: HTTP layer and session store
│   ├── services.py      # GameService: application service
│   └── models.py        # Game: board, turn and status
├── templates/
│   └── board.html       # Jinja2 board page
├── static/
│   └── style.css        # self-hosted stylesheet
├── requirements.txt
└── README.md
```

## Requirements

* Python 3.12

## Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run locally

From the project root (the templates and static folders are resolved relative
to it):

```bash
uvicorn tic_tac_toe.main:app --reload
```

Then open <http://127.0.0.1:8000/> in a browser.

Alternatively:

```bash
python -m tic_tac_toe.main
```

A liveness endpoint is available at `GET /health`, which returns
`{"status": "ok"}`.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | Bind address used by `python -m tic_tac_toe.main`. |
| `PORT` | `8000` | HTTP port used by `python -m tic_tac_toe.main`. |
| `TIC_TAC_TOE_STATIC_DIR` | `<project root>/static` | Directory mounted at `/static`. |

No other configuration is required: the game state is kept in memory, keyed by
the session cookie, and is lost when the process restarts.

## Run the tests

```bash
python -m pytest
```

The suite covers the game logic (board, turn alternation, win and draw
detection, invalid moves and restart).

## Container deployment

The application is a single process serving one HTTP port, so it can be
containerised with a minimal image:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "tic_tac_toe.main:app", "--host", "0.0.0.0", "--port", "8000"]
```
