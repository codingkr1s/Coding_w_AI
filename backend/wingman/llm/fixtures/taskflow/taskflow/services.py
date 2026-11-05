"""Business rules of TaskFlow."""

from __future__ import annotations

from datetime import date

from taskflow.models import Task, TaskStatus
from taskflow.repositories import TaskRepository

MAX_TITLE_LENGTH = 200


class TaskService:
    """Creates, lists, completes, edits and deletes tasks.

    [wingman: class:TaskService REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7]
    """

    def __init__(self, repository: TaskRepository):
        self.repository = repository

    @staticmethod
    def _clean_title(title: str) -> str:
        title = (title or "").strip()
        if not title:
            raise ValueError("The title must not be empty.")
        if len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"The title must not be longer than {MAX_TITLE_LENGTH} characters.")
        return title

    def _require(self, task_id: int) -> Task:
        task = self.repository.get(task_id)
        if task is None:
            raise LookupError(f"Task {task_id} does not exist.")
        return task

    def create_task(self, title: str, due_date: date | None) -> Task:
        """Create an open task; empty titles are rejected.

        [wingman: REQ-1 REQ-2]
        """
        return self.repository.add(Task(title=self._clean_title(title), due_date=due_date))

    def list_tasks(self, status: TaskStatus | None) -> list[Task]:
        """List tasks, optionally only those with one status.

        [wingman: REQ-3 REQ-5 REQ-9]
        """
        return self.repository.find_by_status(status)

    def complete_task(self, task_id: int) -> Task:
        """Mark a task as done.

        [wingman: REQ-4]
        """
        task = self._require(task_id)
        task.complete()
        return self.repository.save(task)

    def update_task(self, task_id: int, title: str, due_date: date | None) -> Task:
        """Change the title and due date of a task.

        [wingman: REQ-6 REQ-2]
        """
        task = self._require(task_id)
        task.title = self._clean_title(title)
        task.due_date = due_date
        return self.repository.save(task)

    def delete_task(self, task_id: int) -> None:
        """Delete a task.

        [wingman: REQ-7]
        """
        if not self.repository.delete(task_id):
            raise LookupError(f"Task {task_id} does not exist.")
