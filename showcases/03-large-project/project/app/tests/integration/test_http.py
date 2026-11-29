import pytest
from fastapi.testclient import TestClient
from blockworld_2d.main import create_app

@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("BLOCKWORLD_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BLOCKWORLD_SEED", "12345")
    app = create_app()
    return TestClient(app)

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_serve_index_has_start_screen(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text.lower()
    assert "canvas" in html
    assert "start" in html
    assert "script" in html

@pytest.mark.requirement("REQ-7")
@pytest.mark.criterion("REQ-7", 1)
def test_serve_index_has_rendering_elements(client):
    response = client.get("/")
    html = response.text.lower()
    assert "canvas" in html
    assert "gradient" in html or "sky" in html
    assert "cloud" in html

@pytest.mark.requirement("REQ-12")
@pytest.mark.criterion("REQ-12", 1)
def test_serve_index_has_60fps_loop(client):
    response = client.get("/")
    html = response.text.lower()
    assert "requestanimationframe" in html

@pytest.mark.requirement("REQ-26")
@pytest.mark.criterion("REQ-26", 1)
def test_serve_index_has_torch_glow(client):
    response = client.get("/")
    html = response.text.lower()
    assert "torch" in html
    assert "glow" in html or "light" in html

@pytest.mark.requirement("REQ-27")
@pytest.mark.criterion("REQ-27", 1)
def test_serve_index_has_depth_darkening(client):
    response = client.get("/")
    html = response.text.lower()
    assert "depth" in html
    assert "dark" in html
