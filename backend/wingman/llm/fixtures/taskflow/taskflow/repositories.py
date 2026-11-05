"""SQLite persistence for tasks."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime

from taskflow.models import Task, TaskStatus


class TaskRepository:
    """Stores tasks in a SQLite file.

    [wingman: class:TaskRepository REQ-1 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8]
    """

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
            "due_date TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        return conn

    @staticmethod
    def _to_task(row: tuple) -> Task:
        return Task(id=row[0], title=row[1], due_date=date.fromisoformat(row[2]) if row[2] else None,
                    status=TaskStatus(row[3]), created_at=datetime.fromisoformat(row[4]))

    def add(self, task: Task) -> Task:
        """Insert a new task and return it with its id.

        [wingman: REQ-1 REQ-8]
        """
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO tasks (title, due_date, status, created_at) VALUES (?, ?, ?, ?)",
                (task.title, task.due_date.isoformat() if task.due_date else None, task.status.value,
                 task.created_at.isoformat()))
            task.id = cursor.lastrowid
        return task

    def get(self, task_id: int) -> Task | None:
        """Return the task with this id, or None.

        [wingman: REQ-4 REQ-6]
        """
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT id, title, due_date, status, created_at FROM tasks WHERE id = ?",
                               (task_id,)).fetchone()
        return self._to_task(row) if row else None

    def find_by_status(self, status: TaskStatus | None) -> list[Task]:
        """Tasks with the given status (all tasks when status is None), soonest due date first.

        [wingman: REQ-3 REQ-5]
        """
        query = "SELECT id, title, due_date, status, created_at FROM tasks"
        params: tuple = ()
        if status is not None:
            query += " WHERE status = ?"
            params = (status.value,)
        query += " ORDER BY due_date IS NULL, due_date, id"
        with closing(self._connect()) as conn:
            return [self._to_task(row) for row in conn.execute(query, params).fetchall()]

    def save(self, task: Task) -> Task:
        """Persist the changes of an existing task.

        [wingman: REQ-4 REQ-6 REQ-8]
        """
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE tasks SET title = ?, due_date = ?, status = ? WHERE id = ?",
                         (task.title, task.due_date.isoformat() if task.due_date else None, task.status.value, task.id))
        return task

    def delete(self, task_id: int) -> bool:
        """Delete a task; False if it did not exist.

        [wingman: REQ-7]
        """
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,)).rowcount > 0
