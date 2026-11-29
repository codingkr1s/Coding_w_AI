import pytest


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("PORT", "5000")
    from tic_tac_toe.main import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


ERROR_MESSAGES = [
    "Please choose a cell.",
    "The game is over. Press Restart to play again.",
    "That cell is outside the board.",
    "That cell is already taken.",
]

DRAW_MOVES = [
    (1, 1), (2, 2), (1, 3), (3, 1), (2, 1), (3, 3), (2, 3), (1, 2), (3, 2),
]

X_WIN_MOVES = [(1, 1), (2, 1), (1, 2), (2, 2), (1, 3)]


def label(row, col, content):
    return f"Row {row}, column {col}, {content}"


def move(client, row, col):
    return client.post("/move", data={"row": str(row), "col": str(col)})


def play_sequence(client, moves):
    response = None
    for row, col in moves:
        response = move(client, row, col)
    return response


def html_of(response):
    from html import unescape

    return unescape(response.get_data(as_text=True))


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_root_renders_nine_cells(app):
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 200
    html = html_of(response)
    assert html.count('name="row"') == 9
    assert html.count('name="col"') == 9


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 2)
def test_new_board_has_no_marks(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert html.count(', empty"') == 9


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 1)
def test_first_move_places_x(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert label(1, 1, "X") in html


@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_new_game_status_reads_x_turn(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert "X's turn" in html


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 1)
def test_move_places_mark_in_selected_cell(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert label(1, 1, "X") in html


@pytest.mark.requirement("REQ-3")
@pytest.mark.criterion("REQ-3", 2)
def test_second_move_places_o_and_keeps_x(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(move(client, 2, 2))
    assert label(2, 2, "O") in html
    assert label(1, 1, "X") in html


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 1)
def test_after_x_move_status_is_o_turn(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert "O's turn" in html


@pytest.mark.requirement("REQ-4")
@pytest.mark.criterion("REQ-4", 2)
def test_after_o_move_status_is_x_turn(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(move(client, 2, 2))
    assert "X's turn" in html


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 1)
def test_occupied_cell_leaves_board_and_turn_unchanged(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(move(client, 1, 1))
    assert label(1, 1, "X") in html
    assert label(2, 2, "empty") in html
    assert "O's turn" in html


@pytest.mark.requirement("REQ-5")
@pytest.mark.criterion("REQ-5", 2)
def test_occupied_cell_shows_error_message(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(move(client, 1, 1))
    assert "That cell is already taken." in html


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 1)
def test_horizontal_win_for_x(app):
    client = app.test_client()
    html = html_of(play_sequence(client, X_WIN_MOVES))
    assert "X wins" in html


@pytest.mark.requirement("REQ-6")
@pytest.mark.criterion("REQ-6", 2)
def test_horizontal_win_for_o(app):
    client = app.test_client()
    html = html_of(play_sequence(client, [(1, 1), (3, 1), (1, 2), (3, 2), (2, 2), (3, 3)]))
    assert "O wins" in html


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_vertical_win_for_x(app):
    client = app.test_client()
    html = html_of(play_sequence(client, [(1, 2), (1, 1), (2, 2), (3, 1), (3, 2)]))
    assert "X wins" in html


@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 2)
def test_vertical_win_for_o(app):
    client = app.test_client()
    html = html_of(play_sequence(client, [(1, 2), (1, 1), (2, 2), (2, 1), (3, 3), (3, 1)]))
    assert "O wins" in html


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 1)
def test_diagonal_win_for_x(app):
    client = app.test_client()
    html = html_of(play_sequence(client, [(1, 1), (1, 2), (2, 2), (1, 3), (3, 3)]))
    assert "X wins" in html


@pytest.mark.requirement("REQ-8")
@pytest.mark.criterion("REQ-8", 2)
def test_diagonal_win_for_o(app):
    client = app.test_client()
    html = html_of(play_sequence(client, [(1, 1), (1, 3), (2, 1), (2, 2), (3, 2), (3, 1)]))
    assert "O wins" in html


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 1)
def test_draw_status(app):
    client = app.test_client()
    html = html_of(play_sequence(client, DRAW_MOVES))
    assert "Draw" in html


@pytest.mark.requirement("REQ-9")
@pytest.mark.criterion("REQ-9", 2)
def test_drawn_board_full_and_no_winner(app):
    client = app.test_client()
    html = html_of(play_sequence(client, DRAW_MOVES))
    assert html.count(', empty"') == 0
    assert "wins" not in html
    assert "Draw" in html


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 1)
def test_board_locked_after_win(app):
    client = app.test_client()
    play_sequence(client, X_WIN_MOVES)
    html = html_of(move(client, 2, 3))
    assert label(2, 3, "empty") in html
    assert "X wins" in html


@pytest.mark.requirement("REQ-10")
@pytest.mark.criterion("REQ-10", 2)
def test_board_locked_after_draw(app):
    client = app.test_client()
    play_sequence(client, DRAW_MOVES)
    html = html_of(move(client, 1, 1))
    assert "Draw" in html
    assert "wins" not in html


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 1)
def test_move_after_game_over_shows_error(app):
    client = app.test_client()
    play_sequence(client, X_WIN_MOVES)
    html = html_of(move(client, 2, 3))
    assert "The game is over. Press Restart to play again." in html


@pytest.mark.requirement("REQ-11")
@pytest.mark.criterion("REQ-11", 2)
def test_move_after_game_over_leaves_state_unchanged(app):
    client = app.test_client()
    play_sequence(client, X_WIN_MOVES)
    html = html_of(move(client, 2, 3))
    assert label(1, 1, "X") in html
    assert label(1, 2, "X") in html
    assert label(1, 3, "X") in html
    assert "X wins" in html


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_restart_clears_board_in_progress(app):
    client = app.test_client()
    move(client, 1, 1)
    move(client, 2, 2)
    html = html_of(client.post("/restart"))
    assert html.count(', empty"') == 9
    assert "X's turn" in html


@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 2)
def test_restart_after_win_clears_board_and_errors(app):
    client = app.test_client()
    play_sequence(client, X_WIN_MOVES)
    html = html_of(client.post("/restart"))
    assert html.count(', empty"') == 9
    assert "X's turn" in html
    for message in ERROR_MESSAGES:
        assert message not in html


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 1)
def test_status_shows_x_turn_on_new_game(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert "X's turn" in html


@pytest.mark.requirement("REQ-13")
@pytest.mark.criterion("REQ-13", 2)
def test_status_shows_o_turn_after_x_move(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert "O's turn" in html


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 1)
def test_status_shows_x_wins(app):
    client = app.test_client()
    html = html_of(play_sequence(client, X_WIN_MOVES))
    assert "X wins" in html


@pytest.mark.requirement("REQ-14")
@pytest.mark.criterion("REQ-14", 2)
def test_status_shows_draw(app):
    client = app.test_client()
    html = html_of(play_sequence(client, DRAW_MOVES))
    assert "Draw" in html


@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 1)
def test_sessions_are_independent(app):
    client_a = app.test_client()
    client_b = app.test_client()
    move(client_a, 1, 1)
    html_b = html_of(client_b.get("/"))
    assert label(1, 1, "empty") in html_b


@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 2)
def test_finished_game_in_one_session_does_not_affect_other(app):
    client_a = app.test_client()
    client_b = app.test_client()
    play_sequence(client_a, X_WIN_MOVES)
    html_b = html_of(client_b.get("/"))
    assert html_b.count(', empty"') == 9
    assert "X's turn" in html_b


@pytest.mark.requirement("REQ-15")
@pytest.mark.criterion("REQ-15", 3)
def test_same_cookie_shares_game(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(client.get("/"))
    assert label(1, 1, "X") in html


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 1)
def test_client_supplied_mark_is_ignored(app):
    client = app.test_client()
    response = client.post("/move", data={"row": "1", "col": "1", "mark": "O"})
    html = html_of(response)
    assert label(1, 1, "X") in html
    assert "O's turn" in html


@pytest.mark.requirement("REQ-16")
@pytest.mark.criterion("REQ-16", 2)
def test_missing_cell_field_shows_error(app):
    client = app.test_client()
    html = html_of(client.post("/move", data={}))
    assert "Please choose a cell." in html
    assert html.count(', empty"') == 9
    assert "X's turn" in html


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 1)
def test_move_updates_board_without_javascript(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert label(1, 1, "X") in html
    assert "O's turn" in html


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 2)
def test_move_response_is_full_html_page(app):
    client = app.test_client()
    response = move(client, 1, 1)
    assert response.status_code == 200
    assert response.content_type.startswith("text/html")
    html = html_of(response)
    assert "<html" in html.lower()
    assert "<form" in html.lower()


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 1)
def test_unknown_session_cookie_starts_new_game(app):
    client = app.test_client()
    response = client.get("/", headers={"Cookie": "session=unknown-garbage-value"})
    assert response.status_code == 200
    html = html_of(response)
    assert html.count(', empty"') == 9
    assert "X's turn" in html


@pytest.mark.requirement("REQ-18")
@pytest.mark.criterion("REQ-18", 2)
def test_unknown_session_cookie_shows_no_error(app):
    client = app.test_client()
    html = html_of(client.get("/", headers={"Cookie": "session=unknown-garbage-value"}))
    for message in ERROR_MESSAGES:
        assert message not in html


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 1)
def test_cells_and_restart_are_focusable_controls(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert html.count("<button") >= 9
    assert "/restart" in html


@pytest.mark.requirement("REQ-19")
@pytest.mark.criterion("REQ-19", 2)
def test_cells_are_submittable_buttons(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert html.count("<button") >= 9


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 1)
def test_empty_cells_have_position_labels(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert label(1, 1, "empty") in html
    assert label(3, 3, "empty") in html


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 2)
def test_occupied_cell_label_includes_mark(app):
    client = app.test_client()
    html = html_of(move(client, 1, 1))
    assert label(1, 1, "X") in html


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 3)
def test_status_line_is_live_region(app):
    client = app.test_client()
    html = html_of(client.get("/"))
    assert "aria-live" in html


@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 1)
def test_reload_preserves_in_progress_game(app):
    client = app.test_client()
    move(client, 1, 1)
    html = html_of(client.get("/"))
    assert label(1, 1, "X") in html
    assert "O's turn" in html


@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 2)
def test_reload_preserves_finished_game(app):
    client = app.test_client()
    play_sequence(client, X_WIN_MOVES)
    html = html_of(client.get("/"))
    assert label(1, 1, "X") in html
    assert label(1, 2, "X") in html
    assert label(1, 3, "X") in html
    assert "X wins" in html


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 1)
def test_out_of_range_move_leaves_board_unchanged(app):
    client = app.test_client()
    html = html_of(move(client, 4, 1))
    assert html.count(', empty"') == 9
    assert "X's turn" in html


@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 2)
def test_out_of_range_move_shows_error(app):
    client = app.test_client()
    html = html_of(move(client, 4, 1))
    assert "That cell is outside the board." in html
