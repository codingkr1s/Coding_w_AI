import importlib
import pathlib
import time
from datetime import date
from types import SimpleNamespace

import pytest

from wingman_task_cli.models import TaskNotFoundError, TaskStatus, ValidationError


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
    import wingman_task_cli.controllers as controllers

    importlib.reload(repositories)
    importlib.reload(services)
    importlib.reload(controllers)

    return SimpleNamespace(
        repositories=repositories,
        services=services,
        controllers=controllers,
        home=tmp_path,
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


@pytest.mark.requirement("REQ-1")
def test_add_task_creates_open_task_with_id(stack):
    task = stack.service.add_task("Buy milk", None)
    assert isinstance(task.id, int)
    assert task.title == "Buy milk"
    assert task.due_date is None
    assert task.status == TaskStatus.OPEN


@pytest.mark.requirement("REQ-1")
def test_add_task_with_due_date_is_listed(stack):
    task = stack.service.add_task("File taxes", "2025-04-15")
    assert task.due_date == date(2025, 4, 15)
    titles = [t.title for t in stack.service.list_open_tasks()]
    assert "File taxes" in titles


@pytest.mark.requirement("REQ-1")
def test_add_task_without_due_date_is_listed_last(stack):
    stack.service.add_task("Dated", "2025-05-01")
    stack.service.add_task("Undated", None)
    titles = [t.title for t in stack.service.list_open_tasks()]
    assert titles == ["Dated", "Undated"]


@pytest.mark.requirement("REQ-2")
def test_add_task_rejects_empty_title(stack):
    with pytest.raises(ValidationError) as excinfo:
        stack.service.add_task("", None)
    assert "must not be empty" in excinfo.value.message


@pytest.mark.requirement("REQ-2")
def test_add_task_rejects_whitespace_title_without_creating_task(stack):
    with pytest.raises(ValidationError):
        stack.service.add_task("   ", None)
    assert stack.service.list_open_tasks() == []


@pytest.mark.requirement("REQ-2")
def test_rejected_add_does_not_change_task_count(stack):
    stack.service.add_task("Existing", None)
    before = len(stack.service.list_open_tasks())
    with pytest.raises(ValidationError):
        stack.service.add_task("   ", None)
    assert len(stack.service.list_open_tasks()) == before


@pytest.mark.requirement("REQ-3")
def test_parse_due_date_rejects_slash_format(stack):
    with pytest.raises(ValidationError) as excinfo:
        stack.service.parse_due_date("15/04/2025")
    assert "YYYY-MM-DD" in excinfo.value.message


@pytest.mark.requirement("REQ-3")
def test_parse_due_date_rejects_impossible_date(stack):
    with pytest.raises(ValidationError):
        stack.service.parse_due_date("2025-02-30")


@pytest.mark.requirement("REQ-3")
def test_parse_due_date_accepts_iso_date(stack):
    assert stack.service.parse_due_date("2025-04-15") == date(2025, 4, 15)


@pytest.mark.requirement("REQ-3")
def test_add_task_with_invalid_due_date_creates_nothing(stack):
    with pytest.raises(ValidationError):
        stack.service.add_task("Bad date", "2025-02-30")
    assert stack.service.list_open_tasks() == []


@pytest.mark.requirement("REQ-4")
def test_list_open_tasks_sorted_by_due_date_with_undated_last(stack):
    stack.service.add_task("May", "2025-05-01")
    stack.service.add_task("April", "2025-04-10")
    stack.service.add_task("Undated", None)
    titles = [t.title for t in stack.service.list_open_tasks()]
    assert titles == ["April", "May", "Undated"]


@pytest.mark.requirement("REQ-4")
def test_list_open_tasks_empty(stack):
    assert stack.service.list_open_tasks() == []


@pytest.mark.requirement("REQ-6")
def test_mark_done_removes_task_from_open_list(stack):
    task = stack.service.add_task("Task", None)
    done = stack.service.mark_done(task.id)
    assert done.status == TaskStatus.DONE
    assert all(t.id != task.id for t in stack.service.list_open_tasks())


@pytest.mark.requirement("REQ-6")
def test_mark_done_twice_raises_validation_error(stack):
    task = stack.service.add_task("Task", None)
    stack.service.mark_done(task.id)
    with pytest.raises(ValidationError) as excinfo:
        stack.service.mark_done(task.id)
    assert "not open" in excinfo.value.message


@pytest.mark.requirement("REQ-8")
def test_mark_done_unknown_id_raises_task_not_found(stack):
    with pytest.raises(TaskNotFoundError) as excinfo:
        stack.service.mark_done(99)
    assert "no task with ID 99" in excinfo.value.message


@pytest.mark.requirement("REQ-8")
def test_get_task_unknown_id_raises_task_not_found(stack):
    with pytest.raises(TaskNotFoundError) as excinfo:
        stack.service.get_task(99)
    assert "no task with ID 99" in excinfo.value.message


@pytest.mark.requirement("REQ-7")
def test_delete_task_removes_task(stack):
    task = stack.service.add_task("Task", None)
    stack.service.delete_task(task.id)
    with pytest.raises(TaskNotFoundError):
        stack.service.get_task(task.id)


@pytest.mark.requirement("REQ-8")
def test_delete_task_unknown_id_raises_task_not_found(stack):
    with pytest.raises(TaskNotFoundError) as excinfo:
        stack.service.delete_task(99)
    assert "no task with ID 99" in excinfo.value.message


@pytest.mark.requirement("REQ-10")
def test_completed_task_is_retained_with_done_status(stack):
    task = stack.service.add_task("Task", None)
    stack.service.mark_done(task.id)
    stored = stack.repo.find_by_id(task.id)
    assert stored is not None
    assert stored.status == TaskStatus.DONE


@pytest.mark.requirement("REQ-10")
def test_completed_task_is_hidden_from_open_list(stack):
    task = stack.service.add_task("Task", None)
    stack.service.mark_done(task.id)
    assert stack.service.list_open_tasks() == []


@pytest.mark.requirement("REQ-10")
def test_new_task_id_is_greater_than_completed_task_id(stack):
    first = stack.service.add_task("First", None)
    stack.service.mark_done(first.id)
    second = stack.service.add_task("Second", None)
    assert second.id > first.id


@pytest.mark.requirement("REQ-9")
def test_tasks_persist_across_restart(stack):
    stack.service.add_task("Buy milk", None)
    stack.db.close()

    db2 = _new_database(stack.repositories, stack.home)
    db2.init_schema()
    service2 = stack.services.TaskService(stack.repositories.TaskRepository(db2))
    titles = [t.title for t in service2.list_open_tasks()]
    assert "Buy milk" in titles
    db2.close()


@pytest.mark.requirement("REQ-11")
def test_list_with_1000_tasks_completes_within_one_second(stack):
    for i in range(1000):
        stack.service.add_task(f"Task {i}", None)

    start = time.perf_counter()
    tasks = stack.service.list_open_tasks()
    elapsed = time.perf_counter() - start

    assert len(tasks) == 1000
    assert elapsed < 1.0


@pytest.mark.requirement("REQ-11")
def test_add_with_1000_tasks_completes_within_one_second(stack):
    for i in range(1000):
        stack.service.add_task(f"Task {i}", None)

    start = time.perf_counter()
    stack.service.add_task("Another task", None)
    elapsed = time.perf_counter() - start

    assert elapsed < 1.0
