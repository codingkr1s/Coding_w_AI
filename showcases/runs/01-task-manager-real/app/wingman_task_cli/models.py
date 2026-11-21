"""Domain types for the wingman task CLI.

This module is the lowest layer of the application: it imports nothing from the
other layers. It defines the task entity, its lifecycle status, its priority and
the custom exceptions used to report validation, lookup and database failures.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime


class TaskStatus(enum.Enum):
    """Lifecycle status of a task.

    Completed tasks are retained with the DONE status instead of being deleted
    from the database, so their IDs are never reused.

    [wingman: class:TaskStatus REQ-6 REQ-10]
    """

    OPEN = "OPEN"
    DONE = "DONE"


class Priority(enum.Enum):
    """Task priority with a fixed high-to-low ordering used for same-due-date sorting.

    The default priority for a new task is MEDIUM. The ``rank`` property gives
    the ordering used when two tasks share the same due date: higher priority
    sorts first.

    [wingman: class:Priority REQ-1 REQ-4 REQ-15]
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        """Return the ordering rank (HIGH=3, MEDIUM=2, LOW=1).

        [wingman: REQ-4 REQ-15]
        """
        return _PRIORITY_RANK[self]


#: Fixed high-to-low ordering used for same-due-date sorting.
_PRIORITY_RANK: dict[Priority, int] = {
    Priority.LOW: 1,
    Priority.MEDIUM: 2,
    Priority.HIGH: 3,
}


@dataclass
class Task:
    """A single task row: title, optional due date, priority, status and creation timestamp.

    [wingman: class:Task REQ-1 REQ-4 REQ-5 REQ-6 REQ-10 REQ-15]
    """

    id: int = 0
    title: str = ""
    due_date: date | None = None
    priority: Priority = Priority.MEDIUM
    status: TaskStatus = TaskStatus.OPEN
    created_at: datetime = field(default_factory=datetime.now)

    def is_overdue(self, today: date) -> bool:
        """Return True when the task is open and its due date is strictly before today.

        Tasks without a due date, tasks due exactly today and tasks that are no
        longer open are never overdue.

        [wingman: REQ-5]
        """
        if not self.is_open():
            return False
        if self.due_date is None:
            return False
        return self.due_date < today

    def mark_done(self) -> None:
        """Set the task status to DONE, keeping the row for history.

        [wingman: REQ-6 REQ-10]
        """
        self.status = TaskStatus.DONE

    def is_open(self) -> bool:
        """Return True when the task status is OPEN.

        [wingman: REQ-6 REQ-10]
        """
        return self.status is TaskStatus.OPEN


class ValidationError(Exception):
    """Raised for empty titles, malformed dates, invalid priorities, non-numeric IDs and non-open tasks.

    [wingman: class:ValidationError REQ-2 REQ-3 REQ-6 REQ-8 REQ-15]
    """

    def __init__(self, message: str) -> None:
        """Store the human readable error message on the exception.

        [wingman: REQ-2 REQ-3 REQ-6 REQ-8 REQ-15]
        """
        self.message = message
        super().__init__(message)


class TaskNotFoundError(Exception):
    """Raised when a done or delete command references a task ID that does not exist.

    [wingman: class:TaskNotFoundError REQ-8]
    """

    def __init__(self, message: str) -> None:
        """Store the human readable error message on the exception.

        [wingman: REQ-8]
        """
        self.message = message
        super().__init__(message)


class DatabaseError(Exception):
    """Raised when the database file cannot be opened, read or written.

    Carries the offending database path so the CLI can name it in the error
    message shown to the user.

    [wingman: class:DatabaseError REQ-14]
    """

    def __init__(self, message: str, path: str) -> None:
        """Store the error message and the database path on the exception.

        [wingman: REQ-14]
        """
        self.message = message
        self.path = path
        super().__init__(message)
