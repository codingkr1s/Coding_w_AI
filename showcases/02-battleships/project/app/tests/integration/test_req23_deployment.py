import pytest

from _api import make_client, new_game, state


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 1)
def test_frontend_is_served(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = client.get("/")
    assert response.status_code == 200
    assert response.text.strip()


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 2)
def test_schema_is_created_automatically(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh.sqlite"
    assert not db_path.exists()
    client = make_client(tmp_path, monkeypatch, filename="fresh.sqlite")
    game_id, _, _ = new_game(client)
    assert state(client, game_id).status_code == 200
    assert db_path.exists()
