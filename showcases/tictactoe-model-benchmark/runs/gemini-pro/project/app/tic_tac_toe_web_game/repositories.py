from datetime import datetime, timedelta

from tic_tac_toe_web_game.models import GameSession


class SessionRepository:
    """
    In-memory dictionary managing game sessions.
    [wingman: class:SessionRepository REQ-1 REQ-8 REQ-11 REQ-12]
    """

    def __init__(self) -> None:
        """
        Initialize the session repository.
        """
        self._sessions: dict[str, GameSession] = {}

    def get_session(self, session_id: str) -> GameSession | None:
        """
        Retrieves a session by ID if it exists.
        [wingman: REQ-11]
        """
        if not session_id:
            raise ValueError("session_id must be provided")
        return self._sessions.get(session_id)

    def save_session(self, session: GameSession) -> None:
        """
        Saves or updates a session in memory.
        [wingman: REQ-1 REQ-8]
        """
        if not session:
            raise ValueError("session must be provided")
        if not session.session_id:
            raise ValueError("session must have a valid session_id")
            
        self._sessions[session.session_id] = session

    def cleanup_inactive_sessions(self, timeout_minutes: int) -> None:
        """
        Removes sessions with last_activity older than the timeout.
        [wingman: REQ-12]
        """
        if timeout_minutes < 0:
            raise ValueError("timeout_minutes cannot be negative")
            
        expired_keys = []
        for session_id, session in self._sessions.items():
            # Match the timezone awareness of the session's last_activity safely
            now = datetime.now(session.last_activity.tzinfo)
            if now - session.last_activity > timedelta(minutes=timeout_minutes):
                expired_keys.append(session_id)
                
        for key in expired_keys:
            del self._sessions[key]
