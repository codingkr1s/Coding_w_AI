from fastapi import APIRouter, HTTPException
from tic_tac_toe_web_game.models import GameSession, MoveRequest
from tic_tac_toe_web_game.services import GameService


class GameController:
    """
    FastAPI router handling HTTP requests for the game API.
    [wingman: class:GameController REQ-1 REQ-11 REQ-3 REQ-7 REQ-9]
    """

    def __init__(self, game_service: GameService) -> None:
        """
        Initializes the GameController with a GameService and binds routes.
        """
        self.game_service = game_service
        self.router = APIRouter()

        self.router.add_api_route(
            path="/game",
            endpoint=self.get_game,
            methods=["GET"],
            response_model=GameSession
        )
        self.router.add_api_route(
            path="/game/move",
            endpoint=self.play_move,
            methods=["POST"],
            response_model=GameSession
        )
        self.router.add_api_route(
            path="/game/reset",
            endpoint=self.reset_game,
            methods=["POST"],
            response_model=GameSession
        )

    def get_game(self, session_id: str | None = None) -> GameSession:
        """
        Endpoint to retrieve game state.
        [wingman: REQ-1 REQ-9 REQ-11]
        """
        try:
            return self.game_service.get_or_create_game(session_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    def play_move(self, session_id: str, move: MoveRequest) -> GameSession:
        """
        Endpoint to submit a move.
        [wingman: REQ-3 REQ-9]
        """
        try:
            return self.game_service.make_move(session_id, move.position)
        except ValueError as e:
            # Handled as 400 Bad Request as specified in the scenario
            raise HTTPException(status_code=400, detail=str(e))
        except KeyError:
            raise HTTPException(status_code=404, detail="Session not found")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    def reset_game(self, session_id: str) -> GameSession:
        """
        Endpoint to restart the game.
        [wingman: REQ-7 REQ-9]
        """
        try:
            return self.game_service.restart_game(session_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Session not found")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
