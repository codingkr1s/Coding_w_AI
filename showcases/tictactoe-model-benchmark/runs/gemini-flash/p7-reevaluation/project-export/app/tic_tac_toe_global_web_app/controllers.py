from __future__ import annotations
from fastapi import HTTPException
from tic_tac_toe_global_web_app.services import GameService
from tic_tac_toe_global_web_app.models import Game

class GameController:
    """
    FastAPI REST endpoints for game interaction.
    [wingman: class:GameController REQ-8 REQ-1 REQ-2 REQ-6 REQ-12]
    """

    def __init__(self, service: GameService) -> None:
        """
        Initializes the GameController with the required GameService instance.
        """
        self.service = service

    def get_game_state(self) -> dict:
        """
        GET /state endpoint. Returns game state including move_count.
        [wingman: REQ-1 REQ-12]
        """
        game: Game = self.service.get_state()
        return {
            "board": game.board,
            "current_player": game.current_player,
            "status": game.status.name,
            "move_count": game.move_count
        }

    def post_move(self, row: int, col: int) -> dict:
        """
        POST /move endpoint. Returns 400 if invalid; updates state and move_count on success.
        [wingman: REQ-2 REQ-5 REQ-11 REQ-12]
        """
        try:
            game: Game = self.service.execute_move(row, col)
            return {
                "board": game.board,
                "current_player": game.current_player,
                "status": game.status.name,
                "move_count": game.move_count
            }
        except Exception as e:
            # Catching logic violations (e.g., cell occupied or game terminal) 
            # and returning HTTP 400 as per requirements.
            raise HTTPException(status_code=400, detail=str(e))

    def post_restart(self) -> dict:
        """
        POST /restart endpoint. Resets board and move_count.
        [wingman: REQ-6 REQ-12]
        """
        game: Game = self.service.reset()
        return {
            "board": game.board,
            "current_player": game.current_player,
            "status": game.status.name,
            "move_count": game.move_count
        }
