import pytest

from _api import make_client, new_game, post


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 1)
def test_tokens_are_long_and_unpredictable(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = post(client, "/api/games", {"player1_name": "Alice", "player2_name": "Bob"})
    assert response.status_code in (200, 201)
    data = response.json()
    game_id = data["game_id"]
    tokens = [player["token"] for player in data["players"]]
    assert len(tokens) == 2
    for token in tokens:
        assert len(token) >= 32
        assert token != game_id
        assert token not in ("Alice", "Bob")
    assert tokens[0] != tokens[1]


@pytest.mark.requirement("REQ-20")
@pytest.mark.criterion("REQ-20", 2)
def test_generated_tokens_are_unique(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    tokens = set()
    for _ in range(500):
        _, token1, token2 = new_game(client)
        tokens.add(token1)
        tokens.add(token2)
    assert len(tokens) == 1000
