"""HTTP-facing layer: translates between API payloads and the service."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import HTTPException
from pydantic import BaseModel

from taskflow.models import Task, TaskStatus
from taskflow.services import TaskService


class TaskIn(BaseModel):
    title: str
    due_date: date | None = None


class TaskOut(BaseModel):
    id: int
    title: str
    due_date: date | None
    status: str
    created_at: datetime


def _out(task: Task) -> TaskOut:
    return TaskOut(id=task.id, title=task.title, due_date=task.due_date, status=task.status.value,
                   created_at=task.created_at)


class TaskController:
    """Maps service results and errors to API responses.

    [wingman: class:TaskController REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7]
    """

    def __init__(self, service: TaskService):
        self.service = service

    def post_task(self, payload: TaskIn) -> TaskOut:
        """Create a task.

        [wingman: REQ-1 REQ-2]
        """
        try:
            return _out(self.service.create_task(payload.title, payload.due_date))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    def get_tasks(self, status: str = "") -> list[TaskOut]:
        """List tasks, optionally filtered by status ("open" or "done").

        [wingman: REQ-3 REQ-5]
        """
        try:
            wanted = TaskStatus(status) if status else None
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"Unknown status '{status}'.") from e
        return [_out(t) for t in self.service.list_tasks(wanted)]

    def complete(self, task_id: int) -> TaskOut:
        """Mark a task as done.

        [wingman: REQ-4]
        """
        try:
            return _out(self.service.complete_task(task_id))
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    def patch_task(self, task_id: int, payload: TaskIn) -> TaskOut:
        """Edit title and due date.

        [wingman: REQ-6]
        """
        try:
            return _out(self.service.update_task(task_id, payload.title, payload.due_date))
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    def delete_task(self, task_id: int) -> None:
        """Delete a task.

        [wingman: REQ-7]
        """
        try:
            self.service.delete_task(task_id)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
