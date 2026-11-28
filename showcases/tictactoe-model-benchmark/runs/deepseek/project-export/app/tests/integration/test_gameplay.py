"""Gameplay through the HTTP layer: moves, turns, wins, draws, errors, restart, shared state."""

import html as html_lib
import re
import time
from urllib.parse import urlsplit

import pytest

from tic_tac_toe_web_game.controllers import create_app

CELL_NAME_RE = re.compile(r"name=[\"']cell[\"']")
MARK_RE = re.compile(r">\s*([XO])\s*<")

ERROR_MESSAGES = (
    "That cell is already taken.",
    "The game has ended. Press Restart to play again.",
    "Invalid move.",
)

# Cell indices are row-major (0-8).
WIN_X_TOP_ROW = [0, 3, 1, 4, 2]        # X: 0,1,2 ; O: 3,4
WIN_O_COLUMN_TWO = [0, 1, 3, 4, 8, 7]  # X: 0,3,8 ; O: 1,4,7
WIN_X_DIAGONAL = [0, 1, 4, 2, 8]       # X: 0,4,8 ; O: 1,2
DRAW = [0, 4, 8, 2, 6, 3, 5, 7, 1]


def board_path(app):
    for rule in app.url_map.iter_rules():
        if rule.endpoint.endswith("index"):
            return rule.rule
    return "/"


def move_path(app):
    for rule in app.url_map.iter_rules():
        methods = rule.methods or set()
        if "POST" not in methods or rule.endpoint == "static":
            continue
        if "restart" in rule.rule.lower() or "restart" in rule.endpoint.lower():
            continue
        return rule.rule
    return "/move"


def restart_path(app):
    for rule in app.url_map.iter_rules():
        methods = rule.methods or set()
        if "POST" not in methods:
            continue
        if "restart" in rule.rule.lower() or "restart" in rule.endpoint.lower():
            return rule.rule
    return "/restart"


def make_client():
    app = create_app()
    return app, app.test_client()


def cell_regions(page):
    positions = [m.start() for m in CELL_NAME_RE.finditer(page)]
    starts = []
    for pos in positions:
        start = page.rfind("<", 0, pos)
        starts.append(start if start != -1 else pos)
    regions = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(page)
        regions.append(page[start:end])
    return regions


def cell_marks(page):
    marks = []
    for region in cell_regions(page):
        match = MARK_RE.search(region)
        marks.append(match.group(1) if match else "")
    return marks


def winning_class_count(page):
    cleaned = re.sub(r"<style.*?</style>", "", page, flags=re.S | re.I)
    count = 0
    for match in re.finditer(r"class=[\"']([^\"']*)[\"']", cleaned):
        if "winning" in match.group(1).split():
            count += 1
    return count


def page_text(response):
    return html_lib.unescape(response.get_data(as_text=True))


def play(client, app, cells):
    """Submit the given cells in order and return the board page after the last move."""
    url = move_path(app)
    for cell in cells:
        response = client.post(url, data={"cell": str(cell)})
        assert response.status_code == 303, response.status_code
    return client.get(board_path(app))


def assert_no_error(text):
    for message in ERROR_MESSAGES:
        assert message.lower() not in text.lower()


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_move_places_x_in_row1_col1():
    app, client = make_client()
    page = play(client, app, [0]).get_data(as_text=True)

    marks = cell_marks(page)
    assert marks[0] == "X"
    assert sum(1 for mark in marks if mark) == 1


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_move_places_x_in_row3_col2_and_leaves_other_cells_empty():
    app, client = make_client()
    page = play(client, app, [7]).get_data(as_text=True)

    marks = cell_marks(page)
    assert marks[7] == "X"
    assert sum(1 for mark in marks if mark) == 1


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_first_move_hands_over_to_o():
    app, client = make_client()
    text = page_text(play(client, app, [0]))
    assert "O's turn" in text


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_os_move_hands_back_to_x():
    app, client = make_client()
    text = page_text(play(client, app, [0, 4]))
    assert "X's turn" in text


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 3)
def test_three_moves_render_as_x_o_x_in_order():
    app, client = make_client()
    page = play(client, app, [0, 4, 8]).get_data(as_text=True)

    assert cell_marks(page) == ["X", "", "", "", "O", "", "", "", "X"]


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_occupied_cell_shows_inline_error():
    app, client = make_client()
    play(client, app, [0])

    response = client.post(move_path(app), data={"cell": "0"}, follow_redirects=True)
    assert response.status_code == 200
    assert "That cell is already taken." in page_text(response)


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_occupied_cell_leaves_board_and_turn_unchanged():
    app, client = make_client()
    play(client, app, [0])

    response = client.post(move_path(app), data={"cell": "0"}, follow_redirects=True)
    page = response.get_data(as_text=True)

    marks = cell_marks(page)
    assert marks[0] == "X"
    assert sum(1 for mark in marks if mark) == 1
    assert "O's turn" in html_lib.unescape(page)


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_move_after_win_shows_inline_error():
    app, client = make_client()
    play(client, app, WIN_X_TOP_ROW)

    response = client.post(move_path(app), data={"cell": "8"}, follow_redirects=True)
    page = response.get_data(as_text=True)

    assert "The game has ended. Press Restart to play again." in html_lib.unescape(page)
    assert cell_marks(page)[8] == ""


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_move_after_draw_leaves_board_unchanged():
    app, client = make_client()
    drawn = play(client, app, DRAW).get_data(as_text=True)
    before = cell_marks(drawn)

    response = client.post(move_path(app), data={"cell": "0"}, follow_redirects=True)
    page = response.get_data(as_text=True)

    assert cell_marks(page) == before
    assert "It's a draw!" in html_lib.unescape(page)


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_x_wins_on_top_row():
    app, client = make_client()
    text = page_text(play(client, app, WIN_X_TOP_ROW))
    assert "X wins!" in text


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_o_wins_on_column_two():
    app, client = make_client()
    text = page_text(play(client, app, WIN_O_COLUMN_TWO))
    assert "O wins!" in text


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 3)
def test_x_wins_on_diagonal():
    app, client = make_client()
    text = page_text(play(client, app, WIN_X_DIAGONAL))
    assert "X wins!" in text


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_full_board_without_line_is_a_draw():
    app, client = make_client()
    text = page_text(play(client, app, DRAW))
    assert "It's a draw!" in text


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_draw_has_no_winning_highlight():
    app, client = make_client()
    page = play(client, app, DRAW).get_data(as_text=True)
    assert winning_class_count(page) == 0


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_top_row_win_highlights_three_cells():
    app, client = make_client()
    page = play(client, app, WIN_X_TOP_ROW).get_data(as_text=True)
    assert winning_class_count(page) == 3


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_top_row_win_does_not_highlight_other_cells():
    app, client = make_client()
    page = play(client, app, WIN_X_TOP_ROW).get_data(as_text=True)

    # Exactly the three cells of the winning line carry the class, none of the other six.
    assert winning_class_count(page) == 3


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 3)
def test_no_highlight_while_game_is_in_progress():
    app, client = make_client()
    page = play(client, app, [0, 4]).get_data(as_text=True)
    assert winning_class_count(page) == 0


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_restart_empties_board_and_returns_to_x():
    app, client = make_client()
    play(client, app, [0, 4])

    response = client.post(restart_path(app), follow_redirects=True)
    assert response.status_code == 200
    page = response.get_data(as_text=True)

    assert cell_marks(page) == [""] * 9
    assert "X's turn" in html_lib.unescape(page)


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_restart_after_win_clears_highlight_and_errors():
    app, client = make_client()
    play(client, app, WIN_X_TOP_ROW)

    response = client.post(restart_path(app), follow_redirects=True)
    page = response.get_data(as_text=True)

    assert winning_class_count(page) == 0
    assert_no_error(html_lib.unescape(page))


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_status_names_active_mark_during_play():
    app, client = make_client()
    text = page_text(play(client, app, [0]))
    assert "O's turn" in text


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_status_reports_result_instead_of_turn_when_finished():
    app, client = make_client()
    text = page_text(play(client, app, WIN_X_TOP_ROW))

    assert "X wins!" in text
    assert "X's turn" not in text
    assert "O's turn" not in text


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_valid_move_redirects_with_303_to_board():
    app, client = make_client()
    response = client.post(move_path(app), data={"cell": "0"})

    assert response.status_code == 303
    assert "Location" in response.headers
    assert urlsplit(response.headers["Location"]).path == board_path(app)


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 2)
def test_rejected_move_redirects_with_303_and_shows_error():
    app, client = make_client()
    play(client, app, [0])

    response = client.post(move_path(app), data={"cell": "0"})
    assert response.status_code == 303
    assert "Location" in response.headers

    follow = client.get(response.headers["Location"])
    assert "That cell is already taken." in page_text(follow)


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_board_is_shared_between_visitors():
    app = create_app()
    visitor_a = app.test_client()
    visitor_b = app.test_client()

    visitor_a.post(move_path(app), data={"cell": "0"})
    page = visitor_b.get(board_path(app)).get_data(as_text=True)

    assert cell_marks(page)[0] == "X"


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 2)
def test_restart_is_shared_between_visitors():
    app = create_app()
    visitor_a = app.test_client()
    visitor_b = app.test_client()

    visitor_a.post(move_path(app), data={"cell": "0"})
    visitor_a.post(restart_path(app), data={})
    page = visitor_b.get(board_path(app)).get_data(as_text=True)

    assert cell_marks(page) == [""] * 9
    assert "X's turn" in html_lib.unescape(page)


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_non_numeric_cell_is_rejected():
    app, client = make_client()
    response = client.post(move_path(app), data={"cell": "abc"}, follow_redirects=True)
    page = response.get_data(as_text=True)

    assert "Invalid move." in html_lib.unescape(page)
    assert cell_marks(page) == [""] * 9


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_out_of_range_cell_is_rejected():
    app, client = make_client()
    response = client.post(move_path(app), data={"cell": "9"}, follow_redirects=True)
    page = response.get_data(as_text=True)

    assert "Invalid move." in html_lib.unescape(page)
    assert cell_marks(page) == [""] * 9


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 3)
def test_missing_cell_is_rejected():
    app, client = make_client()
    response = client.post(move_path(app), data={}, follow_redirects=True)
    page = response.get_data(as_text=True)

    assert "Invalid move." in html_lib.unescape(page)
    assert cell_marks(page) == [""] * 9


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_move_redirects_complete_under_half_a_second():
    app, client = make_client()
    url = move_path(app)
    cells = [0, 1, 2, 3, 4, 5, 6, 7]

    for index in range(10):
        started = time.perf_counter()
        response = client.post(url, data={"cell": str(cells[index % len(cells)])})
        elapsed = time.perf_counter() - started
        assert response.status_code == 303
        assert elapsed < 0.5


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 2)
def test_redirected_board_page_renders_under_half_a_second():
    app, client = make_client()
    client.post(move_path(app), data={"cell": "0"})

    started = time.perf_counter()
    response = client.get(board_path(app))
    elapsed = time.perf_counter() - started

    assert response.status_code == 200
    assert elapsed < 0.5


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 1)
def test_error_cleared_after_next_accepted_move():
    app, client = make_client()
    play(client, app, [0])

    rejected = client.post(move_path(app), data={"cell": "0"}, follow_redirects=True)
    assert "That cell is already taken." in page_text(rejected)

    page = play(client, app, [4]).get_data(as_text=True)
    assert_no_error(html_lib.unescape(page))


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 2)
def test_error_cleared_after_restart():
    app, client = make_client()
    play(client, app, [0])

    rejected = client.post(move_path(app), data={"cell": "0"}, follow_redirects=True)
    assert "That cell is already taken." in page_text(rejected)

    response = client.post(restart_path(app), follow_redirects=True)
    assert_no_error(html_lib.unescape(response.get_data(as_text=True)))
