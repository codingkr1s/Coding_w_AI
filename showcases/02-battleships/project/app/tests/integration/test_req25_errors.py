import pytest

from _api import attack, make_client, setup_battle


@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_invalid_attack_returns_json_message(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    game_id, token1, _ = setup_battle(client)
    response = attack(client, game_id, token1, 8, 8)
    assert response.status_code in (400, 403)
    body = response.json()
    assert isinstance(body, dict)
    assert isinstance(body.get("message"), str)
    assert body["message"]


@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 2)
def test_unexpected_error_is_generic(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, raise_server_exceptions=False)
    from battleships_hot_seat.services import GameService

    def boom(self, game_id):
        raise RuntimeError("secret internal detail in /srv/app/services.py")

    monkeypatch.setattr(GameService, "get_public_state", boom)
    response = client.get("/api/games/anything")
    assert response.status_code == 500
    assert "Traceback" not in response.text
    assert ".py" not in response.text
