import pytest

from battleships_hot_seat.models import Attack, AttackResult, Coordinate, Orientation, Player, Ship
from battleships_hot_seat.services import GameRules


@pytest.fixture()
def rules():
    return GameRules()


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_validate_player_names_rejects_blank(rules):
    assert rules.validate_player_names("  ", "Bob") == "Both player names are required"


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 3)
def test_validate_player_names_rejects_long_names(rules):
    assert rules.validate_player_names("A" * 21, "Bob") == "Names must be 20 characters or fewer"


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_cells_for_horizontal(rules):
    cells = rules.cells_for(3, Coordinate(1, 1), Orientation.HORIZONTAL)
    assert [(cell.row, cell.col) for cell in cells] == [(1, 1), (1, 2), (1, 3)]


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_cells_for_vertical(rules):
    cells = rules.cells_for(3, Coordinate(1, 1), Orientation.VERTICAL)
    assert [(cell.row, cell.col) for cell in cells] == [(1, 1), (2, 1), (3, 1)]


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_generate_fleet_is_valid(rules):
    fleet = rules.generate_fleet()
    assert sorted(length for length, _, _ in fleet) == [2, 3, 3, 4, 5]
    cells = []
    for length, start, orientation in fleet:
        occupied = rules.cells_for(length, start, orientation)
        for cell in occupied:
            assert cell.is_on_board(rules.board_size)
            cells.append((cell.row, cell.col))
    assert len(cells) == len(set(cells))


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_validate_placement_rejects_off_board(rules):
    assert rules.validate_placement([], 5, Coordinate(4, 5), Orientation.HORIZONTAL) == "Ship does not fit on the board"


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_validate_placement_rejects_overlap(rules):
    ships = [Ship(length=3, row=2, col=2, orientation=Orientation.HORIZONTAL)]
    assert rules.validate_placement(ships, 2, Coordinate(2, 3), Orientation.HORIZONTAL) == "Ships cannot overlap"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_validate_fleet_complete_rejects_incomplete_fleet(rules):
    ships = [Ship(length=2, row=0, col=0, orientation=Orientation.HORIZONTAL)]
    assert rules.validate_fleet_complete(ships) == "Place all 5 ships before confirming"


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_resolve_attack_hit(rules):
    ships = [Ship(length=3, row=2, col=2, orientation=Orientation.HORIZONTAL)]
    assert rules.resolve_attack(ships, Coordinate(2, 3)) == AttackResult.HIT


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_resolve_attack_miss(rules):
    ships = [Ship(length=3, row=2, col=2, orientation=Orientation.HORIZONTAL)]
    assert rules.resolve_attack(ships, Coordinate(0, 0)) == AttackResult.MISS


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_next_player_id_returns_other_player(rules):
    players = [
        Player(id=1, name="Alice", token="token-alice", turn_order=0),
        Player(id=2, name="Bob", token="token-bob", turn_order=1),
    ]
    assert rules.next_player_id(players, 1) == 2
    assert rules.next_player_id(players, 2) == 1


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_mark_sunk_ships_flags_fully_hit_ship(rules):
    ships = [Ship(id=1, player_id=1, length=2, row=0, col=0, orientation=Orientation.HORIZONTAL)]
    attacks = [
        Attack(game_id="G", attacker_id=2, target_player_id=1, row=0, col=0, result=AttackResult.HIT),
        Attack(game_id="G", attacker_id=2, target_player_id=1, row=0, col=1, result=AttackResult.HIT),
    ]
    sunk = rules.mark_sunk_ships(ships, attacks)
    assert [ship.id for ship in sunk] == [1]


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_is_fleet_destroyed(rules):
    ships = [Ship(id=1, player_id=1, length=2, row=0, col=0, orientation=Orientation.HORIZONTAL)]
    partial = [Attack(game_id="G", attacker_id=2, target_player_id=1, row=0, col=0, result=AttackResult.HIT)]
    complete = partial + [
        Attack(game_id="G", attacker_id=2, target_player_id=1, row=0, col=1, result=AttackResult.HIT)
    ]
    assert rules.is_fleet_destroyed(ships, partial) is False
    assert rules.is_fleet_destroyed(ships, complete) is True
