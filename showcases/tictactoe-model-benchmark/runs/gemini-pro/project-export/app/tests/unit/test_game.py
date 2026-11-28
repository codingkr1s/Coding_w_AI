import pytest
from datetime import datetime, timedelta
from tic_tac_toe_web_game.models import GameSession, MoveRequest
from tic_tac_toe_web_game.repositories import SessionRepository
from tic_tac_toe_web_game.services import GameService, SessionCleanupTask

@pytest.fixture
def service():
    repo = SessionRepository()
    return GameService(repo)

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_initialize_game_session(service):
    session = service.get_or_create_game(None)
    assert session.session_id is not None
    assert len(session.board) == 9
    assert len(set(session.board)) == 1 or all("EMPTY" in str(cell).upper() for cell in session.board) or all(not cell or cell == "" or cell == " " for cell in session.board)

@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_first_move_is_x(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    assert "X" in str(session.board[0]).upper()

@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_second_move_is_o(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    service.make_move(session.session_id, 1)
    assert "O" in str(session.board[1]).upper()

@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_valid_move_updates_cell(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 4)
    assert "X" in str(session.board[4]).upper()

@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_move_ignored_when_game_completed(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    service.make_move(session.session_id, 3)
    service.make_move(session.session_id, 1)
    service.make_move(session.session_id, 4)
    service.make_move(session.session_id, 2)
    
    with pytest.raises((ValueError, Exception)):
        service.make_move(session.session_id, 8)
    
    session_after = service.get_or_create_game(session.session_id)
    assert "X" not in str(session_after.board[8]).upper()
    assert "O" not in str(session_after.board[8]).upper()

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_invalid_move_occupied_cell_error(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 4)
    
    with pytest.raises((ValueError, Exception)):
        service.make_move(session.session_id, 4)

@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_invalid_move_occupied_cell_turn_unchanged(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 4)
    
    try:
        service.make_move(session.session_id, 4)
    except Exception:
        pass
    
    service.make_move(session.session_id, 0)
    assert "O" in str(session.board[0]).upper()

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_win_detection_horizontal(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    service.make_move(session.session_id, 3)
    service.make_move(session.session_id, 1)
    service.make_move(session.session_id, 4)
    session = service.make_move(session.session_id, 2)
    
    assert "X_WON" in str(session.status).upper() or "X" in str(session.status).upper()

@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_win_detection_diagonal(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    service.make_move(session.session_id, 2)
    service.make_move(session.session_id, 1)
    service.make_move(session.session_id, 4)
    service.make_move(session.session_id, 3)
    session = service.make_move(session.session_id, 6)
    
    assert "O_WON" in str(session.status).upper() or "O" in str(session.status).upper()

@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_draw_detection(service):
    session = service.get_or_create_game(None)
    moves = [4, 0, 1, 7, 6, 2, 3, 5, 8]
    for m in moves:
        session = service.make_move(session.session_id, m)
    
    assert "DRAW" in str(session.status).upper()

@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_restart_game(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 0)
    
    session = service.restart_game(session.session_id)
    assert not any("X" in str(cell).upper() for cell in session.board)
    assert not any("O" in str(cell).upper() for cell in session.board)
    
    service.make_move(session.session_id, 1)
    assert "X" in str(session.board[1]).upper()

@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_concurrent_sessions(service):
    session_a = service.get_or_create_game(None)
    session_b = service.get_or_create_game(None)
    
    assert session_a.session_id != session_b.session_id
    
    service.make_move(session_a.session_id, 4)
    
    session_b_updated = service.get_or_create_game(session_b.session_id)
    assert not any("X" in str(cell).upper() for cell in session_b_updated.board)

@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_resume_existing_session(service):
    session = service.get_or_create_game(None)
    service.make_move(session.session_id, 4)
    
    resumed_session = service.get_or_create_game(session.session_id)
    assert "X" in str(resumed_session.board[4]).upper()

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_session_cleanup_timeout():
    repo = SessionRepository()
    service = GameService(repo)
    session = service.get_or_create_game(None)
    
    session.last_activity = datetime.now() - timedelta(minutes=35)
    repo.save_session(session)
    
    cleanup_task = SessionCleanupTask(repo)
    cleanup_task.run()
    
    assert repo.get_session(session.session_id) is None
