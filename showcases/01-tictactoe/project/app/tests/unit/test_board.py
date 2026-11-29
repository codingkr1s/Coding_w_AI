import pytest
from tic_tac_toe.models import Board


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_place_mark_on_empty_cell():
    board = Board()
    assert board.place_mark(1, 1, "X") is True
    assert board.cell_at(1, 1) == "X"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_place_mark_on_occupied_cell_is_rejected():
    board = Board()
    board.place_mark(1, 1, "X")
    assert board.place_mark(1, 1, "O") is False
    assert board.cell_at(1, 1) == "X"


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 1)
def test_out_of_bounds_coordinates():
    board = Board()
    assert board.is_within_bounds(4, 1) is False
    assert board.is_within_bounds(0, 1) is False
    assert board.is_within_bounds(1, 4) is False
    assert board.place_mark(4, 1, "X") is False
    assert board.is_empty(4, 1) is False


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_winning_mark_horizontal():
    board = Board()
    for col in (1, 2, 3):
        board.place_mark(1, col, "X")
    assert board.winning_mark() == "X"


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_winning_mark_vertical():
    board = Board()
    for row in (1, 2, 3):
        board.place_mark(row, 2, "O")
    assert board.winning_mark() == "O"


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_winning_mark_diagonal():
    board = Board()
    board.place_mark(1, 1, "X")
    board.place_mark(2, 2, "X")
    board.place_mark(3, 3, "X")
    assert board.winning_mark() == "X"


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_is_full_and_no_winner_on_draw_board():
    board = Board()
    layout = [
        (1, 1, "X"), (1, 2, "O"), (1, 3, "X"),
        (2, 1, "X"), (2, 2, "O"), (2, 3, "X"),
        (3, 1, "O"), (3, 2, "X"), (3, 3, "O"),
    ]
    for row, col, mark in layout:
        board.place_mark(row, col, mark)
    assert board.is_full() is True
    assert board.winning_mark() is None


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_reset_clears_board():
    board = Board()
    board.place_mark(1, 1, "X")
    board.place_mark(2, 2, "O")
    board.reset()
    for row in range(1, 4):
        for col in range(1, 4):
            assert board.cell_at(row, col) is None
            assert board.is_empty(row, col) is True
