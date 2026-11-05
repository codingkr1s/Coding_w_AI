from datetime import date

import pytest

from taskflow.models import TaskStatus
from taskflow.repositories import TaskRepository
from taskflow.services import TaskService


@pytest.fixture
def service(tmp_path):
    return TaskService(TaskRepository(str(tmp_path / "tasks.db")))


@pytest.mark.requirement("REQ-1")
def test_create_task_stores_an_open_task(service):
    task = service.create_task("Write report", date(2026, 12, 1))
    assert task.id is not None
    assert task.status is TaskStatus.OPEN
    assert [t.title for t in service.list_tasks(None)] == ["Write report"]


@pytest.mark.requirement("REQ-2")
@pytest.mark.parametrize("title", ["", "   ", None])
def test_empty_titles_are_rejected(service, title):
    with pytest.raises(ValueError):
        service.create_task(title, None)
    assert service.list_tasks(None) == []


@pytest.mark.requirement("REQ-3")
def test_list_open_tasks_excludes_done_tasks(service):
    open_task = service.create_task("open", None)
    done_task = service.create_task("done", None)
    service.complete_task(done_task.id)
    assert [t.id for t in service.list_tasks(TaskStatus.OPEN)] == [open_task.id]


@pytest.mark.requirement("REQ-4")
def test_complete_task_marks_it_done(service):
    task = service.create_task("finish", None)
    assert service.complete_task(task.id).status is TaskStatus.DONE
    assert service.list_tasks(TaskStatus.DONE)[0].id == task.id


@pytest.mark.requirement("REQ-4")
def test_completing_an_unknown_task_fails(service):
    with pytest.raises(LookupError):
        service.complete_task(999)


@pytest.mark.requirement("REQ-5")
def test_filter_by_status(service):
    a = service.create_task("a", None)
    service.create_task("b", None)
    service.complete_task(a.id)
    assert {t.title for t in service.list_tasks(TaskStatus.DONE)} == {"a"}
    assert {t.title for t in service.list_tasks(TaskStatus.OPEN)} == {"b"}
    assert len(service.list_tasks(None)) == 2


@pytest.mark.requirement("REQ-6", "REQ-2")
def test_update_task_changes_title_and_rejects_empty_titles(service):
    task = service.create_task("old", None)
    updated = service.update_task(task.id, "new", date(2027, 1, 1))
    assert (updated.title, updated.due_date) == ("new", date(2027, 1, 1))
    with pytest.raises(ValueError):
        service.update_task(task.id, " ", None)


@pytest.mark.requirement("REQ-7")
def test_delete_task_removes_it(service):
    task = service.create_task("gone", None)
    service.delete_task(task.id)
    assert service.list_tasks(None) == []
    with pytest.raises(LookupError):
        service.delete_task(task.id)


@pytest.mark.requirement("REQ-8")
def test_tasks_survive_a_restart(tmp_path):
    path = str(tmp_path / "persist.db")
    TaskService(TaskRepository(path)).create_task("keep me", None)
    assert [t.title for t in TaskService(TaskRepository(path)).list_tasks(None)] == ["keep me"]
