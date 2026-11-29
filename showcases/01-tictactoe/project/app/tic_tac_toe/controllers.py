"""Flask controllers for the Tic-Tac-Toe game."""
from __future__ import annotations

from flask import session

from tic_tac_toe.models import Game, MoveResult
from tic_tac_toe.repositories import GameSessionRepository
from tic_tac_toe.services import PageRenderer

SESSION_KEY = "game"


class GameController:
    """Flask route handlers for the board page, move POST and restart POST.

    Reads and writes the signed cookie session, converts raw string form
    fields to integers before calling Game, and never trusts a client-supplied
    mark.  The move counter lives on the Game and is persisted and rendered
    through the repository and renderer.

    [wingman: class:GameController REQ-1 REQ-3 REQ-5 REQ-10 REQ-11 REQ-12 REQ-15 REQ-16 REQ-17 REQ-18 REQ-26 REQ-27 REQ-28 REQ-29 REQ-30]
    """

    def __init__(self) -> None:
        self._repository = GameSessionRepository()
        self._renderer = PageRenderer()

    def index(self) -> str:
        """Handle GET /: load the session game (or start a new one) and return the rendered board page.

        [wingman: REQ-1 REQ-15 REQ-17 REQ-18 REQ-26 REQ-29]
        """
        game: Game = self._repository.load_game(session.get(SESSION_KEY))
        return self._renderer.render_page(game, None)

    def submit_move(self, row: str | None, col: str | None) -> str:
        """Handle POST /move: parse coordinates, apply the move and re-render.

        [wingman: REQ-3 REQ-5 REQ-10 REQ-11 REQ-16 REQ-17 REQ-27 REQ-28]
        """
        row_int = self.parse_coordinate(row)
        col_int = self.parse_coordinate(col)
        game: Game = self._repository.load_game(session.get(SESSION_KEY))
        result: MoveResult = game.play_move(row_int, col_int)
        if result.accepted:
            session[SESSION_KEY] = self._repository.dump_game(game)
        return self._renderer.render_page(game, result.error_message)

    def parse_coordinate(self, value: str | None) -> int | None:
        """Convert a raw form value to an integer cell coordinate.

        Returns None when the value is missing, empty or not an integer.

        [wingman: REQ-16 REQ-27]
        """
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return int(stripped)
        except (TypeError, ValueError):
            return None

    def restart(self) -> str:
        """Handle POST /restart: reset the session game and re-render without an error.

        [wingman: REQ-12 REQ-17 REQ-30]
        """
        game: Game = self._repository.load_game(session.get(SESSION_KEY))
        game.restart()
        session[SESSION_KEY] = self._repository.dump_game(game)
        return self._renderer.render_page(game, None)
