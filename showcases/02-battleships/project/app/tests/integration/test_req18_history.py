import pytest

from _api import (
    attack,
    contains_cell,
    handover,
    make_client,
    setup_battle,
    ship_cells,
    ships,
    state,
)


def _empty_cell(ship_list):
    occupied = {cell for ship in ship_list for cell in ship_cells(ship)}
    return next((r, c) for r in range(8) for c in range(8) if (r, c) not in occupied)


def _three_attacks(client, game_id, token1, token2):
    alice_ships = ships(client, game_id, token1)
    bob_ships = ships(client, game_id, token2)
    bob_cells = [cell for ship in bob_ships for cell in ship_cells(ship)]
    alice_cell = _empty_cell(alice_ships)
    first = bob_cells[0]
    second = alice_cell
    third = bob_cells[1]
    assert attack(client, game_id, token1, *first).status_code == 200
    assert handover(client, game_id, token2).status_code == 200
    assert attack(client, game_id, token2, *second).status_code == 200
    assert handover(client, game_id, token1).status_code == 200
    assert attack(client, game_id, token1, *third).status_code == 200
    return first, second, third, bob_cells


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_attack_history_is_ordered(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    first, second, third, _ = _three_attacks(client, game_id, token1, token2)
    attacks = state(client, game_id).json()["attacks"]
    assert len(attacks) == 3
    assert contains_cell(attacks[0], *first)
    assert contains_cell(attacks[1], *second)
    assert contains_cell(attacks[2], *third)
    assert any(value == "Alice" for value in attacks[0].values())
    assert any(value == "Bob" for value in attacks[1].values())


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 2)
def test_new_attack_appended_to_history(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, token2 = setup_battle(client)
    _, second, _, bob_cells = _three_attacks(client, game_id, token1, token2)
    assert handover(client, game_id, token2).status_code == 200
    alice_ships = ships(client, game_id, token1)
    occupied = {cell for ship in alice_ships for cell in ship_cells(ship)} | {second}
    unattacked_empty_cell = next(
        (r, c) for r in range(8) for c in range(8) if (r, c) not in occupied
    )
    assert attack(client, game_id, token2, *unattacked_empty_cell).status_code == 200
    assert handover(client, game_id, token1).status_code == 200
    new_cell = bob_cells[2]
    assert attack(client, game_id, token1, *new_cell).status_code == 200
    attacks = state(client, game_id).json()["attacks"]
    assert len(attacks) == 5
    assert contains_cell(attacks[-1], *new_cell)
