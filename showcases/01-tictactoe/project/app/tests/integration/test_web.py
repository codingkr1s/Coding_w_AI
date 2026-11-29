import pathlib
import re
import time
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from tic_tac_toe.main import create_app


TAKEN_NOTICE = "That square is taken"
WIN_NOTICE = "The game is over. Press Restart to play again."
INVALID_NOTICE = "Invalid move"

DEFAULT_PATHS = {
    "show_game_page": "/",
    "submit_move_page": "/move",
    "restart_page": "/restart",
}


def _square_id(attrs):
    for key in ("value", "data-square", "data-index", "data-position", "data-cell"):
        value = str(attrs.get(key, "")).strip()
        if value.isdigit() and 1 <= int(value) <= 9:
            return int(value)
    for key in ("id", "name", "class", "aria-label"):
        match = re.search(r"[1-9]", str(attrs.get(key, "")))
        if match:
            return int(match.group())
    return None


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.squares = []
        self.restart_buttons = 0
        self.script_tags = 0
        self.external_refs = []
        self.stylesheets = []
        self._text = []
        self._pending = None
        self._buf = []

    @property
    def text(self):
        return " ".join(self._text)

    def handle_starttag(self, tag, attrs):
        a = {k: ("" if v is None else v) for k, v in attrs}
        if tag == "script":
            self.script_tags += 1
            if a.get("src"):
                self.external_refs.append(a["src"])
        elif tag == "link":
            href = a.get("href", "")
            if href:
                self.stylesheets.append(href)
                self.external_refs.append(href)
        elif tag in ("img", "iframe", "source", "video", "audio", "embed"):
            for key in ("src", "href"):
                if a.get(key):
                    self.external_refs.append(a[key])

        if tag == "input" and a.get("name") == "square":
            value = a.get("value", "")
            self.squares.append(
                {"id": _square_id(a), "mark": value if value in ("X", "O") else ""}
            )
        elif tag == "button":
            self._pending = a
            self._buf = []
        elif tag == "input" and a.get("type", "").lower() == "submit":
            label = (a.get("value", "") + " " + a.get("name", "")).lower()
            if "restart" in label:
                self.restart_buttons += 1

    def handle_data(self, data):
        self._text.append(data)
        if self._pending is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag != "button" or self._pending is None:
            return
        a = self._pending
        label = "".join(self._buf).strip()
        if a.get("name") == "square":
            self.squares.append(
                {"id": _square_id(a), "mark": label if label in ("X", "O") else ""}
            )
        elif "restart" in label.lower() or "restart" in (
            a.get("name", "") + a.get("value", "")
        ).lower():
            self.restart_buttons += 1
        self._pending = None
        self._buf = []


def parse_page(html):
    page = _Page()
    page.feed(html)
    page.close()
    return page


def square_mark(page, number):
    for square in page.squares:
        if square["id"] == number:
            return square["mark"]
    return None


def _resolve_paths(app):
    paths = dict(DEFAULT_PATHS)
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        name = getattr(endpoint, "__name__", None)
        if name in paths:
            paths[name] = route.path
    return paths


@pytest.fixture()
def app():
    return create_app()


@pytest.fixture()
def paths(app):
    return _resolve_paths(app)


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def play(client, paths, *squares):
    response = None
    for square in squares:
        response = client.post(
            paths["submit_move_page"], data={"square": str(square)}
        )
        assert response.status_code == 200, response.text
    return response


# --- REQ-1 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_initial_page_has_nine_empty_squares_and_one_restart(client, paths):
    response = client.get(paths["show_game_page"])
    assert response.status_code == 200
    page = parse_page(response.text)
    assert len(page.squares) == 9
    assert all(square["mark"] == "" for square in page.squares)
    assert page.restart_buttons == 1


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_squares_are_labelled_one_to_nine(client, paths):
    response = client.get(paths["show_game_page"])
    page = parse_page(response.text)
    assert {square["id"] for square in page.squares} == set(range(1, 10))


# --- REQ-2 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_new_game_page_shows_x_turn(client, paths):
    response = client.get(paths["show_game_page"])
    assert "X's turn" in parse_page(response.text).text


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_first_submitted_move_is_x(client, paths):
    response = play(client, paths, 5)
    page = parse_page(response.text)
    assert square_mark(page, 5) == "X"


# --- REQ-3 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_move_for_square_five_shows_x_in_square_five(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 200
    assert square_mark(parse_page(response.text), 5) == "X"


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_accepted_move_is_stored_in_the_session(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 200
    follow_up = client.get(paths["show_game_page"])
    assert follow_up.status_code == 200
    assert square_mark(parse_page(follow_up.text), 5) == "X"


# --- REQ-4 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_status_reads_o_turn_after_x_moves(client, paths):
    response = play(client, paths, 5)
    assert "O's turn" in parse_page(response.text).text


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_status_reads_x_turn_after_o_moves(client, paths):
    response = play(client, paths, 5, 1)
    page = parse_page(response.text)
    assert square_mark(page, 1) == "O"
    assert "X's turn" in page.text


# --- REQ-5 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_occupied_square_returns_400_and_keeps_board(client, paths):
    play(client, paths, 5)
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 400
    assert square_mark(parse_page(response.text), 5) == "X"


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_occupied_square_shows_inline_notice(client, paths):
    play(client, paths, 5)
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 400
    assert TAKEN_NOTICE in parse_page(response.text).text


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 3)
def test_rejected_occupied_move_keeps_player_to_move(client, paths):
    play(client, paths, 5)
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 400
    assert "O's turn" in parse_page(response.text).text


# --- REQ-6 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_move_after_win_returns_400_and_keeps_board(client, paths):
    play(client, paths, 1, 4, 2, 5, 3)
    response = client.post(paths["submit_move_page"], data={"square": "9"})
    assert response.status_code == 400
    page = parse_page(response.text)
    assert square_mark(page, 9) == ""
    assert square_mark(page, 1) == "X"


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_move_after_end_shows_over_notice(client, paths):
    play(client, paths, 1, 4, 2, 5, 3)
    response = client.post(paths["submit_move_page"], data={"square": "9"})
    assert response.status_code == 400
    assert WIN_NOTICE in parse_page(response.text).text


# --- REQ-7 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_square_zero_returns_400_and_keeps_board(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "0"})
    assert response.status_code == 400
    page = parse_page(response.text)
    assert all(square["mark"] == "" for square in page.squares)


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_missing_square_returns_400_with_invalid_notice(client, paths):
    response = client.post(paths["submit_move_page"], data={})
    assert response.status_code == 400
    assert INVALID_NOTICE in parse_page(response.text).text


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 3)
def test_non_numeric_square_returns_400_and_keeps_board(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "abc"})
    assert response.status_code == 400
    page = parse_page(response.text)
    assert all(square["mark"] == "" for square in page.squares)


# --- REQ-8 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_row_win_reports_x_wins(client, paths):
    response = play(client, paths, 1, 4, 2, 5, 3)
    assert "X wins" in parse_page(response.text).text


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_diagonal_win_reports_o_wins(client, paths):
    response = play(client, paths, 1, 3, 2, 5, 4, 7)
    assert "O wins" in parse_page(response.text).text


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 3)
def test_no_further_move_accepted_after_win(client, paths):
    play(client, paths, 1, 4, 2, 5, 3)
    response = client.post(paths["submit_move_page"], data={"square": "6"})
    assert response.status_code == 400
    assert square_mark(parse_page(response.text), 6) == ""


# --- REQ-9 -----------------------------------------------------------------


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_full_board_without_winner_reports_draw(client, paths):
    response = play(client, paths, 1, 2, 3, 5, 4, 7, 9, 6, 8)
    assert "Draw" in parse_page(response.text).text


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_move_after_draw_returns_400_and_keeps_board(client, paths):
    play(client, paths, 1, 2, 3, 5, 4, 7, 9, 6, 8)
    response = client.post(paths["submit_move_page"], data={"square": "1"})
    assert response.status_code == 400
    page = parse_page(response.text)
    assert square_mark(page, 1) == "X"
    assert square_mark(page, 8) == "X"


# --- REQ-10 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_restart_clears_board_in_progress(client, paths):
    play(client, paths, 1, 2, 3)
    response = client.post(paths["restart_page"])
    assert response.status_code == 200
    page = parse_page(response.text)
    assert len(page.squares) == 9
    assert all(square["mark"] == "" for square in page.squares)


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_restart_after_finished_game_shows_x_turn(client, paths):
    play(client, paths, 1, 4, 2, 5, 3)
    response = client.post(paths["restart_page"])
    assert response.status_code == 200
    assert "X's turn" in parse_page(response.text).text


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 3)
def test_first_move_after_restart_is_x(client, paths):
    play(client, paths, 1, 4, 2, 5, 3)
    client.post(paths["restart_page"])
    response = client.post(paths["submit_move_page"], data={"square": "9"})
    assert response.status_code == 200
    assert square_mark(parse_page(response.text), 9) == "X"


# --- REQ-11 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_board_is_kept_across_requests_with_same_cookie(client, paths):
    play(client, paths, 5)
    response = client.get(paths["show_game_page"])
    assert response.status_code == 200
    assert square_mark(parse_page(response.text), 5) == "X"


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 2)
def test_no_database_or_persistent_store_is_configured():
    root = pathlib.Path(__file__).resolve().parents[2] / "tic_tac_toe"
    source = "\n".join(path.read_text() for path in root.rglob("*.py")).lower()
    for token in ("sqlite3", "sqlalchemy", "psycopg", "pymongo", "redis"):
        assert token not in source


# --- REQ-12 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_request_without_cookie_gets_fresh_game(client, paths):
    response = client.get(paths["show_game_page"])
    assert response.status_code == 200
    page = parse_page(response.text)
    assert all(square["mark"] == "" for square in page.squares)
    assert "X's turn" in page.text


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 2)
def test_tampered_cookie_gets_fresh_game(client, paths):
    client.get(paths["show_game_page"])
    names = [cookie.name for cookie in client.cookies.jar]
    assert names, "the application should set a session cookie"
    client.cookies.set(names[0], "tampered-value-not-a-real-session")
    response = client.get(paths["show_game_page"])
    assert response.status_code == 200
    page = parse_page(response.text)
    assert all(square["mark"] == "" for square in page.squares)
    assert "X's turn" in page.text


# --- REQ-13 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_plain_form_post_updates_board_and_turn(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 200
    page = parse_page(response.text)
    assert square_mark(page, 5) == "X"
    assert "O's turn" in page.text


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_page_requires_no_script_tag(client, paths):
    response = client.get(paths["show_game_page"])
    page = parse_page(response.text)
    assert page.script_tags == 0


# --- REQ-14 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 1)
def test_styling_is_served_by_the_application(client, paths):
    response = client.get(paths["show_game_page"])
    page = parse_page(response.text)
    inline_style = "<style" in response.text.lower()
    local_stylesheets = [
        href
        for href in page.stylesheets
        if not href.startswith(("http://", "https://", "//"))
    ]
    assert inline_style or local_stylesheets
    for href in local_stylesheets:
        assert client.get(href).status_code == 200


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_page_has_no_external_references(client, paths):
    response = client.get(paths["show_game_page"])
    page = parse_page(response.text)
    external = [
        ref
        for ref in page.external_refs
        if ref.startswith(("http://", "https://", "//"))
    ]
    assert external == []


# --- REQ-16 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 1)
def test_at_most_three_classes_in_source():
    root = pathlib.Path(__file__).resolve().parents[2] / "tic_tac_toe"
    count = 0
    for path in root.rglob("*.py"):
        count += len(re.findall(r"^\s*class\s+\w+", path.read_text(), re.MULTILINE))
    assert count <= 3


# --- REQ-18 ----------------------------------------------------------------


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_move_responses_are_fast(client, paths):
    durations = []
    for _ in range(100):
        client.post(paths["restart_page"])
        started = time.perf_counter()
        response = client.post(paths["submit_move_page"], data={"square": "1"})
        durations.append(time.perf_counter() - started)
        assert response.status_code == 200
    fast = sum(1 for duration in durations if duration < 0.5)
    assert fast >= 95


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 2)
def test_move_response_is_a_complete_page(client, paths):
    response = client.post(paths["submit_move_page"], data={"square": "5"})
    assert response.status_code == 200
    body = response.text.lower()
    assert "<html" in body
    assert "</html>" in body
