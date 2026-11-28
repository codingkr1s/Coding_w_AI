import pytest
from tic_tac_toe_global_web_app.services import GameService

@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
@pytest.mark.category("happy path")
def test_move_latency():
    import time
    service = GameService()
    start_time = time.perf_counter()
    service.execute_move(0, 0)
    end_time = time.perf_counter()
    assert (end_time - start_time) < 0.1