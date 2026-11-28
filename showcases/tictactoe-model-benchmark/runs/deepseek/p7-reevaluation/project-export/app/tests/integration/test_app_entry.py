"""Entry point / deployment characteristics: REQ-17."""

import pytest

from tic_tac_toe_web_game.controllers import create_app


def board_path(app):
    for rule in app.url_map.iter_rules():
        if rule.endpoint.endswith("index"):
            return rule.rule
    return "/"


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 1)
def test_entry_point_app_serves_the_board_page():
    from tic_tac_toe_web_game.main import app as entry_app

    client = entry_app.test_client()
    response = client.get(board_path(entry_app))
    assert response.status_code == 200


@pytest.mark.requirement("REQ-17")
@pytest.mark.criterion("REQ-17", 2)
def test_no_database_configuration_required(monkeypatch):
    for name in (
        "DATABASE_URL",
        "SQLALCHEMY_DATABASE_URI",
        "DATABASE_URI",
        "DB_HOST",
        "POSTGRES_URL",
        "MYSQL_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    app = create_app()
    client = app.test_client()
    response = client.get(board_path(app))
    assert response.status_code == 200
