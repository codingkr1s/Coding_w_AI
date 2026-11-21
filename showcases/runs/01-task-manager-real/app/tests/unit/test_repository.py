import importlib
import pathlib
import sqlite3
from types import SimpleNamespace

import pytest

from wingman_task_cli.models import DatabaseError, TaskStatus


def _new_database(repositories, tmp_path):
    try:
        return repositories.Database()
    except TypeError:
        return repositories.Database(str(tmp_path / ".wingman" / "tasks.db"))


@pytest.fixture
def modules(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))

    import wingman_task_cli.repositories as repositories
    import wingman_task_cli.services as services

    importlib.reload(repositories)
    importlib.reload(services)

    return SimpleNamespace(
        repositories=repositories, services=services, home=tmp_path
    )


@pytest.fixture
def stack(modules):
    db = _new_database(modules.repositories, modules.home)
    db.init_schema()
    repo = modules.repositories.TaskRepository(db)
    service = modules.services.TaskService(repo)
    ns = SimpleNamespace(
        modules=modules,
        repositories=modules.repositories,
        services=modules.services,
        db=db,
        repo=repo,
        service=service,
        home=modules.home,
    )
    yield ns
    try:
        db.close()
    except Exception:
        pass


@pytest.mark.requirement("REQ-9")
def test_database_file_is_created_under_home(stack):
    assert (stack.home / ".wingman" / "tasks.db").exists()


@pytest.mark.requirement("REQ-9")
def test_connect_creates_database_file_on_first_run(modules):
    db = _new_database(modules.repositories, modules.home)
    db.connect()
    assert (modules.home / ".wingman" / "tasks.db").exists()
    db.close()


@pytest.mark.requirement("REQ-9")
def test_inserted_task_is_written_to_fixed_path_file(stack):
    stack.service.add_task("Buy milk", None)
    db_path = stack.home / ".wingman" / "tasks.db"
    assert db_path.exists()
    assert b"Buy milk" in db_path.read_bytes()


@pytest.mark.requirement("REQ-4")
def test_find_open_orders_by_due_date_with_undated_last(stack):
    stack.service.add_task("May", "2025-05-01")
    stack.service.add_task("April", "2025-04-10")
    stack.service.add_task("Undated", None)
    titles = [t.title for t in stack.repo.find_open()]
    assert titles == ["April", "May", "Undated"]


@pytest.mark.requirement("REQ-10")
def test_update_persists_done_status(stack):
    task = stack.service.add_task("Task", None)
    task.mark_done()
    stack.repo.update(task)
    stored = stack.repo.find_by_id(task.id)
    assert stored is not None
    assert stored.status == TaskStatus.DONE


@pytest.mark.requirement("REQ-7")
def test_delete_removes_row(stack):
    task = stack.service.add_task("Task", None)
    stack.repo.delete(task.id)
    assert stack.repo.find_by_id(task.id) is None


@pytest.mark.requirement("REQ-8")
def test_find_by_id_returns_none_for_unknown_id(stack):
    assert stack.repo.find_by_id(99) is None


@pytest.mark.requirement("REQ-14")
def test_database_error_when_connection_cannot_be_opened(stack, monkeypatch):
    def boom(*args, **kwargs):
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr(sqlite3, "connect", boom)

    with pytest.raises(DatabaseError) as excinfo:
        db = _new_database(stack.repositories, stack.home)
        db.connect()

    assert excinfo.value.path


@pytest.mark.requirement("REQ-14")
def test_corrupted_database_raises_database_error(stack):
    stack.db.close()
    db_path = stack.home / ".wingman" / "tasks.db"
    db_path.write_bytes(b"this is definitely not a sqlite database")

    with pytest.raises(DatabaseError):
        db2 = _new_database(stack.repositories, stack.home)
        repo2 = stack.repositories.TaskRepository(db2)
        repo2.find_open()
