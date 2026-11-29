import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("PORT", "5000")
    from tic_tac_toe.main import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 1)
def test_p95_response_time_under_200ms(app):
    client = app.test_client()
    durations = []
    for _ in range(100):
        start = time.perf_counter()
        response = client.get("/")
        durations.append(time.perf_counter() - start)
        assert response.status_code == 200
    durations.sort()
    p95 = durations[int(0.95 * len(durations)) - 1]
    assert p95 <= 0.2


@pytest.mark.requirement("REQ-23")
@pytest.mark.criterion("REQ-23", 2)
def test_single_move_under_500ms(app):
    client = app.test_client()
    start = time.perf_counter()
    response = client.post("/move", data={"row": "1", "col": "1"})
    elapsed = time.perf_counter() - start
    assert response.status_code == 200
    assert elapsed <= 0.5


@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 1)
def test_models_import_without_flask():
    code = "import sys; import tic_tac_toe.models; assert 'flask' not in sys.modules"
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.requirement("REQ-24")
@pytest.mark.criterion("REQ-24", 2)
def test_models_source_has_no_web_references():
    import ast
    import inspect

    import tic_tac_toe.models as models

    tree = ast.parse(inspect.getsource(models))
    # Ignore docstrings: prose that merely states the module has no framework
    # dependency is not a reference to a request/response/session/routing object.
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
    source = ast.unparse(tree).lower()
    for token in ["flask", "request", "response", "session", "route"]:
        assert token not in source


@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 1)
def test_app_serves_board(app):
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 200


@pytest.mark.requirement("REQ-25")
@pytest.mark.criterion("REQ-25", 2)
def test_no_database_configuration_required(app):
    assert app.config.get("SQLALCHEMY_DATABASE_URI") is None
    assert app.config.get("DATABASE_URL") is None


@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 1)
def test_unit_suite_passes():
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/unit", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.requirement("REQ-21")
@pytest.mark.criterion("REQ-21", 2)
def test_unit_suite_covers_required_cases():
    unit_dir = ROOT / "tests" / "unit"
    text = "".join(path.read_text() for path in unit_dir.glob("test_*.py")).lower()
    for keyword in ["horizontal", "vertical", "diagonal", "draw", "occupied", "over"]:
        assert keyword in text


@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 1)
def test_route_tests_exist():
    integration_dir = ROOT / "tests" / "integration"
    text = "".join(path.read_text() for path in integration_dir.glob("test_*.py"))
    assert "/move" in text
    assert "/restart" in text
    assert 'get("/")' in text


@pytest.mark.requirement("REQ-22")
@pytest.mark.criterion("REQ-22", 2)
def test_route_suite_asserts_occupied_cell_error():
    integration_dir = ROOT / "tests" / "integration"
    text = "".join(path.read_text() for path in integration_dir.glob("test_*.py"))
    assert "That cell is already taken." in text
