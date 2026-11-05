"""Domain types of TaskFlow."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime


class TaskStatus(enum.Enum):
    """Lifecycle state of a task.

    [wingman: class:TaskStatus REQ-3 REQ-4 REQ-5]
    """

    OPEN = "open"
    DONE = "done"


@dataclass
class Task:
    """A thing the user wants to get done.

    [wingman: class:Task REQ-1 REQ-4]
    """

    title: str
    due_date: date | None = None
    status: TaskStatus = TaskStatus.OPEN
    created_at: datetime = field(default_factory=datetime.now)
    id: int | None = None

    def complete(self) -> None:
        """Mark the task as done.

        [wingman: REQ-4]
        """
        self.status = TaskStatus.DONE
