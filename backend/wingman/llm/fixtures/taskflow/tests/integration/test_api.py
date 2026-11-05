import pytest
from fastapi.testclient import TestClient

from taskflow.main import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(str(tmp_path / "api.db")))


@pytest.mark.requirement("REQ-1")
def test_post_task_returns_201_and_the_task(client):
    response = client.post("/tasks", json={"title": "Buy milk", "due_date": "2026-12-24"})
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Buy milk" and body["status"] == "open" and body["id"]


@pytest.mark.requirement("REQ-2")
def test_post_task_with_empty_title_returns_422(client):
    assert client.post("/tasks", json={"title": "  "}).status_code == 422
    assert client.get("/tasks").json() == []


@pytest.mark.requirement("REQ-3", "REQ-5")
def test_listing_and_filtering_over_http(client):
    first = client.post("/tasks", json={"title": "one"}).json()
    client.post("/tasks", json={"title": "two"})
    client.post(f"/tasks/{first['id']}/complete")
    assert [t["title"] for t in client.get("/tasks", params={"status": "open"}).json()] == ["two"]
    assert [t["title"] for t in client.get("/tasks", params={"status": "done"}).json()] == ["one"]
    assert client.get("/tasks", params={"status": "bogus"}).status_code == 422


@pytest.mark.requirement("REQ-4")
def test_complete_unknown_task_returns_404(client):
    assert client.post("/tasks/42/complete").status_code == 404


@pytest.mark.requirement("REQ-6")
def test_patch_changes_the_task(client):
    task = client.post("/tasks", json={"title": "draft"}).json()
    response = client.patch(f"/tasks/{task['id']}", json={"title": "final"})
    assert response.status_code == 200 and response.json()["title"] == "final"


@pytest.mark.requirement("REQ-7")
def test_delete_returns_204_then_404(client):
    task = client.post("/tasks", json={"title": "temp"}).json()
    assert client.delete(f"/tasks/{task['id']}").status_code == 204
    assert client.delete(f"/tasks/{task['id']}").status_code == 404


@pytest.mark.requirement("REQ-10")
def test_health_endpoint(client):
    assert client.get("/health").json() == {"status": "ok"}
