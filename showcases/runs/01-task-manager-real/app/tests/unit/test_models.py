from datetime import date, datetime

import pytest

from wingman_task_cli.models import Task, TaskStatus


def make_task(**overrides):
    kwargs = dict(
        id=1,
        title="Task",
        due_date=None,
        status=TaskStatus.OPEN,
        created_at=datetime(2025, 1, 1, 9, 0, 0),
    )
    kwargs.update(overrides)
    return Task(**kwargs)


@pytest.mark.requirement("REQ-6")
@pytest.mark.requirement("REQ-10")
def test_task_status_has_open_and_done():
    assert TaskStatus.OPEN is not TaskStatus.DONE
    assert {TaskStatus.OPEN, TaskStatus.DONE} == set(TaskStatus)


@pytest.mark.requirement("REQ-5")
def test_is_overdue_true_when_due_date_is_before_today():
    task = make_task(due_date=date(2025, 1, 1))
    assert task.is_overdue(date(2025, 4, 1)) is True


@pytest.mark.requirement("REQ-5")
def test_is_overdue_false_when_due_date_is_today():
    task = make_task(due_date=date(2025, 4, 1))
    assert task.is_overdue(date(2025, 4, 1)) is False


@pytest.mark.requirement("REQ-5")
def test_is_overdue_false_when_no_due_date():
    task = make_task(due_date=None)
    assert task.is_overdue(date(2025, 4, 1)) is False


@pytest.mark.requirement("REQ-5")
def test_is_overdue_false_when_task_is_done():
    task = make_task(due_date=date(2025, 1, 1), status=TaskStatus.DONE)
    assert task.is_overdue(date(2025, 4, 1)) is False


@pytest.mark.requirement("REQ-6")
@pytest.mark.requirement("REQ-10")
def test_mark_done_sets_status_and_is_open_false():
    task = make_task()
    assert task.is_open() is True
    task.mark_done()
    assert task.status == TaskStatus.DONE
    assert task.is_open() is False
