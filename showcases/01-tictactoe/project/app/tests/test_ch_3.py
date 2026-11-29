import html
import re
import pytest
from tic_tac_toe.main import create_app


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("PORT", "5000")
    app = create_app()
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def play_moves(client, moves):
    for row, col in moves:
        resp = client.post("/move", data={"row": str(row), "col": str(col)})
        assert resp.status_code == 200
    return resp


def get_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def extract_move_count(page_html):
    text = html.unescape(page_html)
    patterns = [
        r'(?i)move[s]?\s*(?:count(?:er)?)?\s*[:=#]?\s*(\d+)',
        r'(?i)(\d+)\s*move[s]?',
        r'(?i)move[s]?\s*count(?:er)?\s*[:=#]?\s*(\d+)',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return int(m.group(1))
    m = re.search(r'(?i)<[^>]*move[^>]*>\s*(\d+)', text)
    if m:
        return int(m.group(1))
    m = re.search(r'(?i)<[^>]*>\s*[^<]*move[^<]*?(\d+)', text)
    if m:
        return int(m.group(1))
    raise AssertionError(f"Could not find move counter in page: {text[:1000]}")


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 1)
def test_move_counter_increments_after_valid_move(client):
    page = get_page(client)
    assert extract_move_count(page) == 0
    play_moves(client, [(1, 1)])
    page = get_page(client)
    assert extract_move_count(page) == 1


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 2)
def test_move_counter_unchanged_after_occupied_cell(client):
    play_moves(client, [(1, 1), (1, 2), (2, 1)])  # 3 moves
    page = get_page(client)
    assert extract_move_count(page) == 3
    resp = client.post("/move", data={"row": "1", "col": "1"})
    assert resp.status_code == 200
    page = resp.get_data(as_text=True)
    assert extract_move_count(page) == 3


@pytest.mark.requirement("REQ-28")
@pytest.mark.criterion("REQ-28", 3)
def test_move_counter_unchanged_after_game_over(client):
    draw_moves = [(1, 1), (1, 2), (1, 3), (2, 2), (2, 1), (3, 1), (2, 3), (3, 3), (3, 2)]
    play_moves(client, draw_moves)
    page = get_page(client)
    assert extract_move_count(page) == 9
    resp = client.post("/move", data={"row": "1", "col": "1"})
    assert resp.status_code == 200
    page = resp.get_data(as_text=True)
    assert extract_move_count(page) == 9


@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 1)
def test_new_game_displays_move_counter_zero(client):
    page = get_page(client)
    assert extract_move_count(page) == 0


@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 2)
def test_move_counter_displays_five_after_five_moves(client):
    moves = [(1, 1), (1, 2), (2, 1), (2, 2), (3, 1)]
    play_moves(client, moves)
    page = get_page(client)
    assert extract_move_count(page) == 5


@pytest.mark.requirement("REQ-29")
@pytest.mark.criterion("REQ-29", 3)
def test_move_counter_has_text_label(client):
    page = get_page(client)
    text = html.unescape(page)
    assert re.search(r'(?i)move', text), "Page should contain a text label identifying the move count"
    assert extract_move_count(page) == 0


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 1)
def test_restart_resets_move_counter_and_status(client):
    play_moves(client, [(1, 1), (1, 2), (2, 1), (2, 2)])  # 4 moves
    page = get_page(client)
    assert extract_move_count(page) == 4
    resp = client.post("/restart")
    assert resp.status_code == 200
    page = resp.get_data(as_text=True)
    assert extract_move_count(page) == 0
    text = html.unescape(page)
    assert "X's turn" in text


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 2)
def test_restart_resets_move_counter_after_finished_game(client):
    draw_moves = [(1, 1), (1, 2), (1, 3), (2, 2), (2, 1), (3, 1), (2, 3), (3, 3), (3, 2)]
    play_moves(client, draw_moves)
    page = get_page(client)
    assert extract_move_count(page) == 9
    resp = client.post("/restart")
    assert resp.status_code == 200
    page = resp.get_data(as_text=True)
    assert extract_move_count(page) == 0


@pytest.mark.requirement("REQ-30")
@pytest.mark.criterion("REQ-30", 3)
def test_unknown_session_cookie_shows_zero_move_counter(client):
    client.set_cookie("session", "bogus-session-value")
    page = get_page(client)
    assert extract_move_count(page) == 0
