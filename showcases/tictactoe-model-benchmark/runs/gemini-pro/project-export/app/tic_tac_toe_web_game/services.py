import uuid
import time
from datetime import datetime, timezone

from tic_tac_toe_web_game.models import GameSession, PlayerSymbol, GameStatus
from tic_tac_toe_web_game.repositories import SessionRepository


class GameService:
    """
    Encapsulates Tic-Tac-Toe business rules orchestration and state transitions.
    [wingman: class:GameService REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7]
    """

    def __init__(self, repository: SessionRepository) -> None:
        self.repository = repository

    def get_or_create_game(self, session_id: str | None) -> GameSession:
        """
        Fetches an existing game or creates a new one.
        [wingman: GameService.get_or_create_game REQ-1 REQ-11]
        """
        if session_id is not None:
            session = self.repository.get_session(session_id)
            if session is not None:
                return session

        new_session_id = str(uuid.uuid4())
        session = GameSession(
            session_id=new_session_id,
            board=[PlayerSymbol.EMPTY.name for _ in range(9)],
            current_turn=PlayerSymbol.X.name,
            status=GameStatus.IN_PROGRESS.name,
            last_activity=datetime.now(timezone.utc),
            move_count=0
        )
        self.repository.save_session(session)
        return session

    def make_move(self, session_id: str, position: int) -> GameSession:
        """
        Retrieves the session, delegates move logic to it, and saves the updated state.
        [wingman: GameService.make_move REQ-2 REQ-3 REQ-4 REQ-5 REQ-6]
        """
        session = self.repository.get_session(session_id)
        if session is None:
            raise ValueError(f"Game session with id {session_id} not found.")

        session.apply_move(position)
        session.last_activity = datetime.now(timezone.utc)
        
        self.repository.save_session(session)
        return session

    def restart_game(self, session_id: str) -> GameSession:
        """
        Resets the board, resets the move count, and sets turn to X.
        [wingman: GameService.restart_game REQ-7]
        """
        session = self.repository.get_session(session_id)
        if session is None:
            raise ValueError(f"Game session with id {session_id} not found.")

        session.board = [PlayerSymbol.EMPTY.name for _ in range(9)]
        session.current_turn = PlayerSymbol.X.name
        session.status = GameStatus.IN_PROGRESS.name
        session.last_activity = datetime.now(timezone.utc)
        session.move_count = 0
        
        self.repository.save_session(session)
        return session


class SessionCleanupTask:
    """
    A background task that runs a periodic loop to clean up inactive sessions.
    [wingman: class:SessionCleanupTask REQ-12]
    """

    def __init__(self, repository: SessionRepository) -> None:
        self.repository = repository

    def run(self) -> None:
        """
        Runs a periodic background loop to regularly call cleanup_inactive_sessions.
        [wingman: SessionCleanupTask.run REQ-12]
        """
        while True:
            self.repository.cleanup_inactive_sessions(30)
            time.sleep(1800)  # Sleep for 30 minutes
