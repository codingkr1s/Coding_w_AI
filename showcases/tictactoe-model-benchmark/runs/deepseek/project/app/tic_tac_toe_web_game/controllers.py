"""Flask HTTP layer for the single shared Tic-Tac-Toe game.

The controller renders the board page, accepts move and restart form POSTs and
always answers with an HTTP 303 redirect back to the board page. All styling is
inlined so the page never requests an external asset.
"""

from __future__ import annotations

import html
import os

from flask import Flask, Response, redirect, request

from tic_tac_toe_web_game.models import Game, GameStatus
from tic_tac_toe_web_game.services import GameService

__all__ = ["BoardController", "create_app", "app"]


_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
    margin: 0;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 1rem;
    padding: 1.5rem;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: #f4f5f7;
    color: #1f2430;
}
h1 { margin: 0; font-size: 1.6rem; letter-spacing: .02em; }
.status { margin: 0; font-size: 1.15rem; font-weight: 600; }
.moves { margin: 0; font-size: 1rem; font-weight: 600; color: #4a5365; }
.error {
    margin: 0;
    padding: .5rem .9rem;
    border: 1px solid #f0bcc6;
    border-radius: .5rem;
    background: #fdecef;
    color: #b00020;
    font-weight: 600;
}
.board {
    display: grid;
    grid-template-columns: repeat(3, 6rem);
    grid-auto-rows: 6rem;
    gap: .4rem;
}
.cell-form { margin: 0; padding: 0; }
.cell {
    width: 100%;
    height: 100%;
    font-family: inherit;
    font-size: 2.6rem;
    font-weight: 700;
    color: #1f2430;
    background: #ffffff;
    border: 2px solid #c9ced8;
    border-radius: .6rem;
    cursor: pointer;
}
.cell:hover { background: #eef1f6; }
.cell.winning { background: #d8f5dc; border-color: #3aa655; color: #14601f; }
.restart-form { margin: 0; }
.restart {
    font-family: inherit;
    font-size: 1rem;
    font-weight: 600;
    padding: .55rem 1.4rem;
    border: 2px solid #1f2430;
    border-radius: .5rem;
    background: #1f2430;
    color: #ffffff;
    cursor: pointer;
}
.restart:hover { background: #333a4a; }
"""

_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tic-Tac-Toe</title>
<style>{{STYLE}}</style>
</head>
<body>
<h1>Tic-Tac-Toe</h1>
{{ERROR}}
<p class="status">{{STATUS}}</p>
<p class="moves">Moves: {{MOVES}}</p>
<div class="board">
{{CELLS}}
</div>
<form method="post" action="/restart" class="restart-form">
<button type="submit" class="restart">Restart</button>
</form>
</body>
</html>
"""


def _status_message(game: Game) -> str:
    """Return the human readable status line for the given game state.

    [wingman: REQ-10]
    """
    if game.status == GameStatus.X_WINS:
        return "X wins!"
    if game.status == GameStatus.O_WINS:
        return "O wins!"
    if game.status == GameStatus.DRAW:
        return "It's a draw!"
    return f"{game.current_mark}'s turn"


def _winning_cells(game: Game) -> set[int]:
    """Return the set of cell indices that belong to the winning line.

    [wingman: REQ-8]
    """
    line = game.winning_line
    if not line:
        return set()
    return set(line)


def _render_cell(index: int, mark: str, winning: set[int]) -> str:
    """Render one board cell as a submit control inside its own form.

    [wingman: REQ-1 REQ-8 REQ-11]
    """
    classes = "cell winning" if index in winning else "cell"
    return (
        '<form method="post" action="/move" class="cell-form">'
        f'<input type="hidden" name="cell" value="{index}">'
        f'<button type="submit" class="{classes}" data-cell="{index}">'
        f"{html.escape(mark)}</button>"
        "</form>"
    )


class BoardController:
    """Flask HTTP layer that renders the board and handles move/restart POSTs.

    The controller delegates every rule decision to :class:`GameService` and
    only translates between HTTP and the shared in-memory game.

    [wingman: class:BoardController REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-12 REQ-13 REQ-14 REQ-17 REQ-18 REQ-19 REQ-20]
    """

    def __init__(self, service: GameService | None = None) -> None:
        """Create the controller around the single shared game service.

        [wingman: REQ-12]
        """
        self._service: GameService = service if service is not None else GameService()
        self._error: str | None = None

    def index(self) -> str:
        """Render the board page with the shared state and any flashed error.

        [wingman: REQ-1 REQ-10 REQ-12 REQ-14 REQ-18 REQ-20]
        """
        game = self._service.get_game()
        error = self._error
        self._error = None

        winning = _winning_cells(game)
        cells = "\n".join(
            _render_cell(index, mark, winning)
            for index, mark in enumerate(game.board)
        )
        error_html = (
            f'<p class="error" role="alert">{html.escape(error, quote=False)}</p>'
            if error
            else ""
        )
        status_html = html.escape(_status_message(game), quote=False)

        return (
            _PAGE.replace("{{STYLE}}", _STYLE)
            .replace("{{ERROR}}", error_html)
            .replace("{{STATUS}}", status_html)
            .replace("{{MOVES}}", str(game.move_count))
            .replace("{{CELLS}}", cells)
        )

    def move(self, cell: str | None) -> Response:
        """Handle a move form POST and redirect with HTTP 303 to the board page.

        [wingman: REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-11 REQ-13 REQ-19 REQ-20]
        """
        error = self._service.place_mark(cell)
        if error is not None:
            self.flash_error(error)
        return redirect("/", code=303)

    def restart(self) -> Response:
        """Handle the Restart form POST, clear errors and redirect with HTTP 303.

        [wingman: REQ-9 REQ-11 REQ-19 REQ-20]
        """
        self._service.restart()
        self._error = None
        return redirect("/", code=303)

    def flash_error(self, message: str) -> None:
        """Store the inline error for one-time display on the redirected page.

        [wingman: REQ-19]
        """
        self._error = message


def create_app(controller: BoardController | None = None) -> Flask:
    """Build the Flask application wired to a single shared board controller.

    [wingman: REQ-11 REQ-12 REQ-17]
    """
    app = Flask(__name__)
    board_controller = controller if controller is not None else BoardController()
    app.config["BOARD_CONTROLLER"] = board_controller

    @app.get("/")
    def index() -> str:
        """Serve the board page.

        [wingman: REQ-1]
        """
        return board_controller.index()

    @app.post("/move")
    def move() -> Response:
        """Accept a move form POST and redirect back to the board page.

        [wingman: REQ-11]
        """
        return board_controller.move(request.form.get("cell"))

    @app.post("/restart")
    def restart() -> Response:
        """Accept the Restart form POST and redirect back to the board page.

        [wingman: REQ-9 REQ-11]
        """
        return board_controller.restart()

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover - manual start command
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
