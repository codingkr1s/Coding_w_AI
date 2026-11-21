'''Business rules for the Wingman task CLI.'''

from __future__ import annotations

import re
from datetime import date, datetime

from wingman_task_cli.models import (
    Priority,
    Task,
    TaskNotFoundError,
    TaskStatus,
    ValidationError,
)
from wingman_task_cli.repositories import TaskRepository


class TaskService:
    '''Business rules for task creation, listing, completion and deletion.

    [wingman: class:TaskService REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-10 REQ-11 REQ-14 REQ-15]
    '''

    def __init__(self, repository: TaskRepository) -> None:
        '''Create a service backed by the given repository.

        [wingman: REQ-1 REQ-14]
        '''
        self._repository = repository

    def add_task(
        self,
        title: str,
        due_date_text: str | None,
        priority_text: str | None = None,
    ) -> Task:
        '''Validate input and persist a new open task with the given priority.

        [wingman: REQ-1 REQ-2 REQ-3 REQ-9 REQ-14 REQ-15]
        '''
        validated_title = self.validate_title(title)
        due_date = self.parse_due_date(due_date_text) if due_date_text is not None else None
        priority = self.parse_priority(priority_text)
        task = Task(
            id=0,
            title=validated_title,
            due_date=due_date,
            priority=priority,
            status=TaskStatus.OPEN,
            created_at=datetime.now(),
        )
        return self._repository.insert(task)

    def list_open_tasks(self) -> list[Task]:
        '''Return open tasks ordered by due date, undated last, then priority high to low.

        [wingman: REQ-4 REQ-5 REQ-10 REQ-11 REQ-14 REQ-15]
        '''
        tasks = self._repository.find_open()
        return sorted(
            tasks,
            key=lambda task: (
                task.due_date is None,
                task.due_date or date.max,
                -task.priority.rank,
            ),
        )

    def mark_done(self, task_id: int) -> Task:
        '''Mark an existing open task as done.

        [wingman: REQ-6 REQ-8 REQ-10 REQ-14]
        '''
        task = self._repository.find_by_id(task_id)
        if task is None:
            raise TaskNotFoundError(f'no task with ID {task_id}')

        if not task.is_open():
            raise ValidationError(f'task {task_id} is not open')
        task.mark_done()
        return self._repository.update(task)

    def delete_task(self, task_id: int) -> None:
        '''Permanently remove the task with the given ID.

        [wingman: REQ-7 REQ-8 REQ-14]
        '''
        task = self._repository.find_by_id(task_id)
        if task is None:
            raise TaskNotFoundError(f'no task with ID {task_id}')
        self._repository.delete(task_id)

    def get_task(self, task_id: int) -> Task:
        '''Load a task by ID, raising when it does not exist.

        [wingman: REQ-7 REQ-8 REQ-14]
        '''
        task = self._repository.find_by_id(task_id)
        if task is None:
            raise TaskNotFoundError(f'no task with ID {task_id}')
        return task

    def validate_title(self, title: str) -> str:
        '''Strip the title and reject empty or whitespace-only values.

        [wingman: REQ-2]
        '''
        if not isinstance(title, str) or not title.strip():
            raise ValidationError('task title must not be empty')
        return title.strip()

    def parse_due_date(self, text: str) -> date:
        '''Parse a strict YYYY-MM-DD date or raise ValidationError.

        [wingman: REQ-3]
        '''
        if not isinstance(text, str) or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text) is None:
            raise ValidationError('due date must be in YYYY-MM-DD format')
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ValidationError('due date must be in YYYY-MM-DD format') from exc

    def parse_priority(self, text: str | None) -> Priority:
        '''Map low/medium/high (case-insensitive) to Priority, defaulting to MEDIUM.

        [wingman: REQ-15 REQ-1]
        '''
        if text is None:
            return Priority.MEDIUM
        try:
            return Priority(str(text).strip().lower())
        except ValueError:
            raise ValidationError('priority must be one of low, medium, high') from None
