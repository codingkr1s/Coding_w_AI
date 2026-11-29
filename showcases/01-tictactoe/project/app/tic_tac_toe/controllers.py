"""FastAPI HTTP layer for the Tic-Tac-Toe game.

The controller keeps an in-memory store of :class:`Game` objects keyed by an
opaque session id stored in a cookie.  No database or other persistent store is
used (REQ-11).  Every rule is delegated to :class:`GameService`; this module
only deals with cookies, HTTP status codes and HTML rendering.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from jinja2 import DictLoader, Environment, select_autoescape

from tic_tac_toe.models import Game
from tic_tac_toe.services import GameService

SESSION_COOKIE = "session_id"

#: Per-request scratch space used to carry the HTTP status code and the cookies
#: back to the FastAPI route wrappers, because the controller methods are
#: specified to return a plain ``str``.
_REQUEST_CONTEXT: ContextVar[dict[str, Any] | None] = ContextVar(
    "tic_tac_toe_request_context", default=None
)

_TEMPLATE_SOURCE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Tic-Tac-Toe</title>
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      background: #f4f5f7;
      color: #1f2430;
    }
    main { padding: 2rem; text-align: center; }
    h1 { font-size: 1.6rem; margin: 0 0 1rem; letter-spacing: 0.04em; }
    .status { font-size: 1.15rem; font-weight: 600; margin: 0 0 1rem; min-height: 1.5em; }
    .notice {
      margin: 0 0 1rem;
      padding: 0.6rem 0.9rem;
      border-radius: 0.5rem;
      background: #fde2e1;
      color: #8a1c1c;
      font-weight: 600;
    }
    .board {
      display: grid;
      grid-template-columns: repeat(3, 5rem);
      grid-template-rows: repeat(3, 5rem);
      gap: 0.5rem;
      justify-content: center;
    }
    .square {
      font-size: 2rem;
      font-weight: 700;
      line-height: 1;
      border: 2px solid #c3c8d4;
      border-radius: 0.6rem;
      background: #ffffff;
      color: #1f2430;
      cursor: pointer;
      padding: 0;
    }
    .square:hover { border-color: #6b7bd6; }
    .square:focus-visible { outline: 3px solid #6b7bd6; outline-offset: 2px; }
    .restart-form { margin-top: 1.5rem; }
    .restart {
      font-size: 1rem;
      font-weight: 600;
      padding: 0.6rem 1.4rem;
      border-radius: 0.6rem;
      border: 2px solid #6b7bd6;
      background: #6b7bd6;
      color: #ffffff;
      cursor: pointer;
    }
    .restart:hover { background: #5563bd; }
    .restart:focus-visible { outline: 3px solid #1f2430; outline-offset: 2px; }
  </style>
</head>
<body>
  <main>
    <h1>Tic-Tac-Toe</h1>
    <p class="status" id="status">{{ status_text }}</p>
    {% if notice %}<p class="notice" id="notice" role="alert">{{ notice }}</p>{% endif %}
    <form method="post" action="/move" class="board" id="board">
      {% for index in range(9) %}
      <button type="submit" class="square" name="square" value="{{ index + 1 }}" aria-label="Square {{ index + 1 }}">{{ board[index] }}</button>
      {% endfor %}
    </form>
    <form method="post" action="/restart" class="restart-form" id="restart-form">
      <button type="submit" class="restart" name="restart" value="1">Restart</button>
    </form>
  </main>
</body>
</html>
"""

_ENVIRONMENT = Environment(
    loader=DictLoader({"board.html": _TEMPLATE_SOURCE}),
    autoescape=select_autoescape(["html"]),
)


class GameController:
    """FastAPI HTTP layer for the shared-device Tic-Tac-Toe game.

    Reads the opaque session cookie, keeps the in-memory session store of
    :class:`Game` objects, delegates every rule to :class:`GameService`,
    renders the Jinja2 page and maps rejections to HTTP 400 with an inline
    notice.  Every handler first resolves the game through
    :meth:`get_or_create_game`, so a request with no cookie or a stale cookie
    always gets a fresh game and a new cookie.

    [wingman: class:GameController REQ-1 REQ-3 REQ-5 REQ-6 REQ-7 REQ-10 REQ-11 REQ-12 REQ-13 REQ-14]
    """

    def __init__(self) -> None:
        """Create the controller with an empty session store and a service.

        [wingman: REQ-11 REQ-12]
        """
        self._sessions: dict[str, Game] = {}
        self._service = GameService()

    def show_game(self, session_id: str | None) -> str:
        """Render the board page for the session, creating a game if needed.

        [wingman: REQ-1 REQ-11 REQ-12 REQ-13 REQ-14]
        """
        game = self.get_or_create_game(session_id)
        return self._render(game, None)

    def submit_move(self, session_id: str | None, square: str | None) -> str:
        """Apply one move and render the board, or render it with a notice.

        A rejected move leaves the board and the player to move unchanged and
        is reported with HTTP 400 plus an inline notice.

        [wingman: REQ-3 REQ-5 REQ-6 REQ-7 REQ-11 REQ-12]
        """
        game = self.get_or_create_game(session_id)
        notice = self._service.apply_move(game, square)
        if notice is not None:
            self._set_status(400)
        return self._render(game, notice)

    def restart(self, session_id: str | None) -> str:
        """Clear the game for the session and render the empty board.

        [wingman: REQ-10 REQ-11 REQ-12]
        """
        game = self.get_or_create_game(session_id)
        game = self._service.restart_game(game)
        return self._render(game, None)

    def get_or_create_game(self, session_id: str | None) -> Game:
        """Return the game for a valid session, otherwise create a new one.

        When a new game is created it is stored under a freshly generated
        opaque session id and that id is set as a cookie on the response.

        [wingman: REQ-11 REQ-12]
        """
        if session_id:
            existing = self._sessions.get(session_id)
            if existing is not None:
                return existing
        game = self._service.new_game()
        new_session_id = secrets.token_urlsafe(32)
        self._sessions[new_session_id] = game
        self._set_cookie(SESSION_COOKIE, new_session_id)
        return game

    def _render(self, game: Game, notice: str | None) -> str:
        """Render the board page for ``game`` with an optional inline notice.

        [wingman: REQ-1 REQ-13 REQ-14]
        """
        template = _ENVIRONMENT.get_template("board.html")
        return template.render(
            board=game.board,
            status_text=game.status_text(),
            notice=notice,
        )

    def _set_status(self, status_code: int) -> None:
        """Record the HTTP status code for the current request, if any.

        [wingman: REQ-5 REQ-6 REQ-7]
        """
        context = _REQUEST_CONTEXT.get()
        if context is not None:
            context["status"] = status_code

    def _set_cookie(self, name: str, value: str) -> None:
        """Record a cookie to be set on the current response, if any.

        [wingman: REQ-11 REQ-12]
        """
        context = _REQUEST_CONTEXT.get()
        if context is not None:
            context["cookies"].append((name, value))


app = FastAPI(title="Tic-Tac-Toe")
controller = GameController()


def _run(handler: Callable[..., str], *args: Any) -> HTMLResponse:
    """Run a controller handler and turn its HTML into an HTTP response.

    [wingman: REQ-1 REQ-5 REQ-6 REQ-7 REQ-11]
    """
    context: dict[str, Any] = {"status": 200, "cookies": []}
    token = _REQUEST_CONTEXT.set(context)
    try:
        html = handler(*args)
    finally:
        _REQUEST_CONTEXT.reset(token)
    response = HTMLResponse(content=html, status_code=context["status"])
    for name, value in context["cookies"]:
        response.set_cookie(name, value, path="/", httponly=True, samesite="lax")
    return response


@app.get("/", response_class=HTMLResponse)
def show_game_page(request: Request) -> HTMLResponse:
    """GET handler that renders the board page.

    [wingman: REQ-1 REQ-11 REQ-12]
    """
    return _run(controller.show_game, request.cookies.get(SESSION_COOKIE))


@app.post("/move", response_class=HTMLResponse)
async def submit_move_page(request: Request) -> HTMLResponse:
    """POST handler that applies a move and renders the resulting board.

    [wingman: REQ-3 REQ-5 REQ-6 REQ-7]
    """
    square: str | None = None
    try:
        body = await request.body()
    except Exception:  # pragma: no cover - defensive: unreadable body
        body = b""
    if body:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        values = parse_qs(text, keep_blank_values=True)
        raw = values.get("square")
        if raw:
            square = raw[0]
    return _run(controller.submit_move, request.cookies.get(SESSION_COOKIE), square)


@app.post("/restart", response_class=HTMLResponse)
def restart_page(request: Request) -> HTMLResponse:
    """POST handler that restarts the game and renders the empty board.

    [wingman: REQ-10 REQ-11 REQ-12]
    """
    return _run(controller.restart, request.cookies.get(SESSION_COOKIE))
