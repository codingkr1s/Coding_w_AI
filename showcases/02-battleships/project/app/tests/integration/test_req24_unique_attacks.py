import sqlite3

import pytest

from battleships_hot_seat.models import Attack, AttackResult
from battleships_hot_seat.repositories import AttackRepository


def _repository(tmp_path):
    connection = sqlite3.connect(str(tmp_path / "attacks.sqlite"))
    repository = AttackRepository(connection=connection)
    for game_id in ("G1", "G2"):
        connection.execute(
            "INSERT INTO games (id, status, created_at) VALUES (?, ?, ?)",
            (game_id, "BATTLE", "2024-01-01T00:00:00"),
        )
    connection.commit()
    return repository


def _attack(game_id, target_player_id, row=2, col=3):
    return Attack(
        game_id=game_id,
        attacker_id=1,
        target_player_id=target_player_id,
        row=row,
        col=col,
        result=AttackResult.HIT,
    )


@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 1)
def test_duplicate_attack_row_is_rejected(tmp_path):
    repository = _repository(tmp_path)
    repository.create(_attack("G1", 2))
    with pytest.raises(Exception) as excinfo:
        repository.create(_attack("G1", 2))
    message = str(excinfo.value).upper()
    assert isinstance(excinfo.value, sqlite3.IntegrityError) or "UNIQUE" in message


@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 2)
def test_same_cell_on_other_board_is_allowed(tmp_path):
    repository = _repository(tmp_path)
    repository.create(_attack("G1", 2))
    stored = repository.create(_attack("G1", 1))
    assert stored is not None
    assert repository.exists("G1", 1, 2, 3) is True
    assert repository.exists("G1", 2, 2, 3) is True


@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 3)
def test_same_cell_in_other_game_is_allowed(tmp_path):
    repository = _repository(tmp_path)
    repository.create(_attack("G1", 2))
    stored = repository.create(_attack("G2", 2))
    assert stored is not None
    assert repository.exists("G2", 2, 2, 3) is True
