"""Application service layer for the Tic-Tac-Toe game.

Thin service: creates games, parses the raw form square identifier, delegates a
complete turn to :meth:`tic_tac_toe.models.Game.play_move` and restarts games.
No HTTP or session concerns live here.
"""

from __future__ import annotations

from tic_tac_toe.models import Game

INVALID_MOVE_NOTICE = "Invalid move"


class GameService:
    """Thin application service around :class:`Game`.

    Creates games, parses the raw form square identifier, delegates the complete
    turn to :meth:`Game.play_move`, and restarts games. Contains no HTTP or
    session concerns.

    [wingman: class:GameService REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-12]
    """

    def new_game(self) -> Game:
        """Create and return a Game with nine empty squares, in progress, X to move.

        [wingman: REQ-1 REQ-2 REQ-12]
        """
        return Game()

    def apply_move(self, game: Game, square: str | None) -> str | None:
        """Apply one turn to *game* from the raw form value *square*.

        If the raw identifier is missing or non-numeric, ``"Invalid move"`` is
        returned and the game is left untouched. Otherwise the value is parsed to
        an integer and delegated to :meth:`Game.play_move`, whose notice (or
        ``None`` on success) is returned unchanged.

        [wingman: REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9]
        """
        if game is None:
            raise ValueError("A game instance is required to apply a move")

        index = self._parse_square(square)
        if index is None:
            return INVALID_MOVE_NOTICE

        return game.play_move(index)

    def restart_game(self, game: Game) -> Game:
        """Reset *game* to an empty board with X to move and return it.

        [wingman: REQ-10]
        """
        if game is None:
            raise ValueError("A game instance is required to restart")

        game.reset()
        return game

    @staticmethod
    def _parse_square(square: str | None) -> int | None:
        """Parse the raw form square identifier into an int, or ``None`` when invalid.

        Missing, blank and non-numeric values (for example ``"abc"``) yield
        ``None``; range checking (1..9) is left to :meth:`Game.play_move`.

        [wingman: REQ-7]
        """
        if square is None:
            return None

        candidate = square.strip() if isinstance(square, str) else str(square).strip()
        if not candidate:
            return None

        try:
            return int(candidate, 10)
        except (TypeError, ValueError):
            return None
