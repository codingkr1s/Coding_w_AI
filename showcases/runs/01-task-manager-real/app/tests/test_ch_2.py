import pytest
from pathlib import Path

from wingman_task_cli.models import Priority, ValidationError
from wingman_task_cli.repositories import Database, TaskRepository
from wingman_task_cli.services import TaskService
from wingman_task_cli.controllers import CliController
import wingman_task_cli.repositories as repositories_module


# ---------------------------------------------------------------------------
# Helpers: isolate the fixed ~/.wingman/tasks.db path into tmp_path
# ---------------------------------------------------------------------------

def _patch_home(monkeypatch, tmp_path):
    """Redirect the fixed database location into the test's tmp_path."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    # Patch any module-level path constants that were computed at import time.
    for name in dir(repositories_module):
        try:
            value = getattr(repositories_module, name)
        except Exception:
            continue
        if isinstance(value, str) and "tasks.db" in value:
            monkeypatch.setattr(repositories_module, name, str(tmp_path / "tasks.db"))
        elif isinstance(value, Path) and "tasks.db" in str(value):
            monkeypatch.setattr(repositories_module, name, tmp_path / "tasks.db")


def _make_database(tmp_path):
    db_path = str(tmp_path / "tasks.db")
    attempts = (
        lambda: Database(db_path),
        lambda: Database(path=db_path),
        lambda: Database(),
    )
    last_error = None
    for factory in attempts:
        try:
            return factory()
        except TypeError as exc:  # signature mismatch, try next form
            last_error = exc
            continue
    raise RuntimeError(f"could not construct Database: {last_error}")


def _make_repository(db):
    attempts = (
        lambda: TaskRepository(db),
        lambda: TaskRepository(database=db),
    )
    last_error = None
    for factory in attempts:
        try:
            return factory()
        except TypeError as exc:
            last_error = exc
            continue
    raise RuntimeError(f"could not construct TaskRepository: {last_error}")


def _make_service(repo):
    attempts = (
        lambda: TaskService(repo),
        lambda: TaskService(repository=repo),
    )
    last_error = None
    for factory in attempts:
        try:
            return factory()
        except TypeError as exc:
            last_error = exc
            continue
    raise RuntimeError(f"could not construct TaskService: {last_error}")


def _make_controller(service):
    attempts = (
        lambda: CliController(service),
        lambda: CliController(service=service),
    )
    last_error = None
    for factory in attempts:
        try:
            return factory()
        except TypeError as exc:
            last_error = exc
            continue
    raise RuntimeError(f"could not construct CliController: {last_error}")


@pytest.fixture
def stack(tmp_path, monkeypatch):
    _patch_home(monkeypatch, tmp_path)
    db = _make_database(tmp_path)
    try:
        db.init_schema()
    except Exception:
        pass
    repo = _make_repository(db)
    service = _make_service(repo)
    controller = _make_controller(service)
    yield service, controller
    try:
        db.close()
    except Exception:
        pass


def _error_message(exc):
    return getattr(exc, "message", str(exc))


# ---------------------------------------------------------------------------
# REQ-15: parse_priority unit behaviour
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-15")
@pytest.mark.parametrize(
    "text,expected",
    [
        ("low", Priority.LOW),
        ("medium", Priority.MEDIUM),
        ("high", Priority.HIGH),
    ],
)
def test_parse_priority_accepts_valid_values(stack, text, expected):
    service, _ = stack
    assert service.parse_priority(text) == expected


@pytest.mark.requirement("REQ-15")
@pytest.mark.parametrize(
    "text,expected",
    [
        ("LOW", Priority.LOW),
        ("Low", Priority.LOW),
        ("MEDIUM", Priority.MEDIUM),
        ("MeDiUm", Priority.MEDIUM),
        ("HIGH", Priority.HIGH),
        ("High", Priority.HIGH),
    ],
)
def test_parse_priority_is_case_insensitive(stack, text, expected):
    service, _ = stack
    assert service.parse_priority(text) == expected


@pytest.mark.requirement("REQ-15")
def test_parse_priority_none_defaults_to_medium(stack):
    service, _ = stack
    assert service.parse_priority(None) == Priority.MEDIUM


@pytest.mark.requirement("REQ-15")
@pytest.mark.parametrize("text", ["urgent", "critical", "highest", "1", "", "  "])
def test_parse_priority_rejects_invalid_values(stack, text):
    service, _ = stack
    with pytest.raises(ValidationError) as exc_info:
        service.parse_priority(text)
    assert "priority must be one of low, medium, high" in _error_message(exc_info.value)


# ---------------------------------------------------------------------------
# REQ-15: add_task stores the requested priority
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-15")
def test_add_task_with_high_priority_is_stored_and_listed(stack):
    service, _ = stack
    task = service.add_task("Buy milk", None, "high")
    assert task.priority == Priority.HIGH

    open_tasks = service.list_open_tasks()
    matching = [t for t in open_tasks if t.id == task.id]
    assert len(matching) == 1
    assert matching[0].priority == Priority.HIGH


@pytest.mark.requirement("REQ-15")
def test_add_task_without_priority_defaults_to_medium(stack):
    service, _ = stack
    task = service.add_task("Buy milk", None, None)
    assert task.priority == Priority.MEDIUM

    open_tasks = service.list_open_tasks()
    matching = [t for t in open_tasks if t.id == task.id]
    assert len(matching) == 1
    assert matching[0].priority == Priority.MEDIUM


@pytest.mark.requirement("REQ-15")
def test_add_task_with_invalid_priority_raises_and_stores_nothing(stack):
    service, _ = stack
    with pytest.raises(ValidationError) as exc_info:
        service.add_task("Buy milk", None, "urgent")
    assert "priority must be one of low, medium, high" in _error_message(exc_info.value)
    assert service.list_open_tasks() == []


@pytest.mark.requirement("REQ-15")
def test_add_task_priority_is_persisted_and_readable_by_id(stack):
    service, _ = stack
    task = service.add_task("Buy milk", None, "low")
    fetched = service.get_task(task.id)
    assert fetched.priority == Priority.LOW


# ---------------------------------------------------------------------------
# REQ-15: CLI behaviour
# ---------------------------------------------------------------------------

@pytest.mark.requirement("REQ-15")
def test_cli_add_invalid_priority_prints_error_and_exits_nonzero(stack, capsys):
    service, controller = stack
    exit_code = controller.run(["add", "Buy milk", "--priority", "urgent"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err

    assert exit_code != 0
    assert "Error: priority must be one of low, medium, high" in combined
    assert service.list_open_tasks() == []


@pytest.mark.requirement("REQ-15")
def test_cli_add_high_priority_stores_high_and_lists_task(stack, capsys):
    service, controller = stack
    exit_code = controller.run(["add", "Buy milk", "--priority", "high"])
    assert exit_code == 0

    open_tasks = service.list_open_tasks()
    assert len(open_tasks) == 1
    assert open_tasks[0].priority == Priority.HIGH

    capsys.readouterr()  # discard add confirmation
    list_code = controller.run(["list"])
    assert list_code == 0
    output = capsys.readouterr().out
    assert "Buy milk" in output
    assert "high" in output.lower()


@pytest.mark.requirement("REQ-15")
def test_cli_add_without_priority_stores_medium(stack, capsys):
    service, controller = stack
    exit_code = controller.run(["add", "Buy milk"])
    assert exit_code == 0

    open_tasks = service.list_open_tasks()
    assert len(open_tasks) == 1
    assert open_tasks[0].priority == Priority.MEDIUM


@pytest.mark.requirement("REQ-15")
def test_cli_add_priority_is_case_insensitive(stack, capsys):
    service, controller = stack
    exit_code = controller.run(["add", "Buy milk", "--priority", "HIGH"])
    assert exit_code == 0

    open_tasks = service.list_open_tasks()
    assert len(open_tasks) == 1
    assert open_tasks[0].priority == Priority.HIGH


@pytest.mark.requirement("REQ-15")
def test_cli_add_invalid_priority_does_not_create_task(stack, capsys):
    service, controller = stack
    controller.run(["add", "Buy milk", "--priority", "urgent"])
    capsys.readouterr()

    list_code = controller.run(["list"])
    assert list_code == 0
    output = capsys.readouterr().out
    assert "Buy milk" not in output
    assert service.list_open_tasks() == []
