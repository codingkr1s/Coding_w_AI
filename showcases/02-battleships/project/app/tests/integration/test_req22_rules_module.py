import inspect

import pytest

from battleships_hot_seat.models import Coordinate, Orientation
from battleships_hot_seat.services import GameRules


@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 1)
def test_rules_module_has_no_db_or_http_imports():
    source = inspect.getsource(GameRules)
    assert "sqlite3" not in source
    assert "fastapi" not in source
    assert "starlette" not in source


@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 2)
def test_rules_work_without_database():
    rules = GameRules()
    assert rules.validate_player_names("Alice", "Bob") is None
    cells = rules.cells_for(3, Coordinate(1, 1), Orientation.HORIZONTAL)
    assert [(cell.row, cell.col) for cell in cells] == [(1, 1), (1, 2), (1, 3)]
