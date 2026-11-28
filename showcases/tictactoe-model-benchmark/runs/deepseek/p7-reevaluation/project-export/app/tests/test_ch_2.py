"""Tests for REQ-20: the visible move counter.

These tests exercise the application both through its HTTP boundary (Flask test
client) and through the public GameService interface.
"""

import re

import pytest

from tic_tac_toe_web_game.controllers import BoardController, create_app
from tic_tac_toe_web_game.services import GameService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_app():
    """Build a fresh Flask app with its own GameService (isolated state)."""
    app = create_app(BoardController(GameService()))
    app.config["TESTING"] = True
    return app


def _rule_for(app, keyword, method):
    for rule in app.url_map.iter_rules():
        methods = rule.methods or set()
        endpoint = (rule.endpoint or "").lower()
        if method in methods and (keyword in rule.rule.lower() or keyword in endpoint):
            return rule.rule
    return None


def index_path(app):
    for rule in app.url_map.iter_rules():
        if "GET" in (rule.methods or set()) and (
            rule.rule == "/" or "index" in (rule.endpoint or "").lower()
        ):
            return rule.rule
    return "/"


def move_path(app):
    return _rule_for(app, "move", "POST") or "/move"


def restart_path(app):
    return _rule_for(app, "restart", "POST") or "/restart"


def counter_value(html):
    match = re.search(r"Moves:\s*(\d+)", html)
    assert match is not None, "move counter was not rendered on the page"
    return int(match.group(1))


def assert_counter(html, expected):
    assert counter_value(html) == expected


WINNING_SEQUENCE = ["0", "3", "1", "4", "2"]  # X wins on move 5


# ---------------------------------------------------------------------------
# REQ-20 criterion 1: new game shows "Moves: 0"
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 1)
def test_new_game_page_shows_moves_zero():
    app = make_app()
    client = app.test_client()

    response = client.get(index_path(app))

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 0)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 1)
def test_service_new_game_move_count_is_zero():
    service = GameService()

    assert service.get_game().move_count == 0


# ---------------------------------------------------------------------------
# REQ-20 criterion 2: accepted move increments the counter
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 2)
def test_accepted_move_increments_counter_from_two_to_three():
    app = make_app()
    client = app.test_client()
    url = move_path(app)

    client.post(url, data={"cell": "0"}, follow_redirects=True)
    client.post(url, data={"cell": "1"}, follow_redirects=True)
    page = client.get(index_path(app)).get_data(as_text=True)
    assert_counter(page, 2)

    response = client.post(url, data={"cell": "2"}, follow_redirects=True)

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 3)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 2)
def test_service_accepted_moves_increment_move_count():
    service = GameService()

    assert service.place_mark("0") is None
    assert service.get_game().move_count == 1
    assert service.place_mark("1") is None
    assert service.get_game().move_count == 2


# ---------------------------------------------------------------------------
# REQ-20 criterion 3: rejected moves leave the counter unchanged
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_rejected_invalid_move_keeps_counter():
    app = make_app()
    client = app.test_client()
    url = move_path(app)

    client.post(url, data={"cell": "0"}, follow_redirects=True)
    client.post(url, data={"cell": "1"}, follow_redirects=True)

    response = client.post(url, data={"cell": "not-a-cell"}, follow_redirects=True)

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 2)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_rejected_occupied_move_keeps_counter():
    app = make_app()
    client = app.test_client()
    url = move_path(app)

    client.post(url, data={"cell": "0"}, follow_redirects=True)
    client.post(url, data={"cell": "1"}, follow_redirects=True)

    response = client.post(url, data={"cell": "0"}, follow_redirects=True)

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 2)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_rejected_move_after_game_over_keeps_counter():
    app = make_app()
    client = app.test_client()
    url = move_path(app)

    for cell in WINNING_SEQUENCE:
        client.post(url, data={"cell": cell}, follow_redirects=True)
    page = client.get(index_path(app)).get_data(as_text=True)
    assert_counter(page, 5)

    response = client.post(url, data={"cell": "5"}, follow_redirects=True)

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 5)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_service_rejected_moves_do_not_change_move_count():
    service = GameService()
    service.place_mark("0")
    service.place_mark("1")

    assert service.place_mark("0") is not None  # occupied
    assert service.get_game().move_count == 2
    assert service.place_mark("bogus") is not None  # malformed
    assert service.get_game().move_count == 2

    finished = GameService()
    for cell in WINNING_SEQUENCE:
        finished.place_mark(cell)
    assert finished.get_game().move_count == 5
    assert finished.place_mark("5") is not None  # game over
    assert finished.get_game().move_count == 5


# ---------------------------------------------------------------------------
# REQ-20 criterion 4: restart resets the counter to zero
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 4)
def test_restart_resets_counter_to_zero():
    app = make_app()
    client = app.test_client()
    url = move_path(app)

    for cell in WINNING_SEQUENCE:
        client.post(url, data={"cell": cell}, follow_redirects=True)
    page = client.get(index_path(app)).get_data(as_text=True)
    assert_counter(page, 5)

    response = client.post(restart_path(app), follow_redirects=True)

    assert response.status_code == 200
    assert_counter(response.get_data(as_text=True), 0)


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 4)
def test_service_restart_resets_move_count():
    service = GameService()
    for cell in WINNING_SEQUENCE:
        service.place_mark(cell)
    assert service.get_game().move_count == 5

    service.restart()

    assert service.get_game().move_count == 0
