"""SQLite persistence layer for the Wingman task CLI.

This module owns the connection to the fixed database file
(``~/.wingman/tasks.db``) and the SQL mapping between the ``tasks`` table
and :class:`wingman_task_cli.models.Task` instances.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime

from wingman_task_cli.models import DatabaseError, Priority, Task, TaskStatus

#: Fixed database location required by REQ-9 (no flag or env override).
DEFAULT_DB_PATH: str = os.path.join(os.path.expanduser("~"), ".wingman", "tasks.db")

#: Column list used by every SELECT so that row order matches row_to_task.
_COLUMNS: str = "id, title, due_date, priority, status, created_at"

#: SQL expression ordering priorities high to low for same-due-date sorting.
_PRIORITY_ORDER: str = (
    "CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END"
)


class Database:
    """Owns the sqlite3 connection to the fixed database file and creates the schema on first use.

    [wingman: class:Database REQ-9 REQ-14]
    """

    def __init__(self, path: str | None = None) -> None:
        """Store the database path and start with no open connection.

        [wingman: REQ-9]
        """
        self._path: str = path if path is not None else DEFAULT_DB_PATH
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """Open (creating if needed) the database file, raising DatabaseError when it cannot be opened.

        [wingman: REQ-9 REQ-14]
        """
        if self._connection is not None:
            return self._connection

        directory = os.path.dirname(self._path)
        try:
            if directory:
                os.makedirs(directory, exist_ok=True)
            connection = sqlite3.connect(self._path)
        except (sqlite3.Error, OSError) as exc:
            raise DatabaseError(
                f"cannot open database: {exc}", self._path
            ) from exc

        self._connection = connection
        try:
            self.init_schema()
        except DatabaseError:
            self._connection = None
            try:
                connection.close()
            except sqlite3.Error:
                pass
            raise
        return connection

    def init_schema(self) -> None:
        """Create the tasks table (priority defaulting to 'medium') and due-date index when they do not exist.

        [wingman: REQ-9]
        """
        connection = self.connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_date TEXT,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_due_date ON tasks (due_date)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks (status)"
            )
            connection.commit()
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"cannot initialise database schema: {exc}", self._path
            ) from exc

    def close(self) -> None:
        """Close the connection if it is open.

        [wingman: REQ-9]
        """
        if self._connection is None:
            return
        connection = self._connection
        self._connection = None
        try:
            connection.close()
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"cannot close database: {exc}", self._path
            ) from exc


class TaskRepository:
    """SQL mapping for tasks: insert, lookup, open-task query, update and delete.

    Every operation wraps sqlite3.Error in a DatabaseError carrying the database path.

    [wingman: class:TaskRepository REQ-1 REQ-4 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-14 REQ-15]
    """

    def __init__(self, database: Database) -> None:
        """Keep the database handle used for every statement.

        [wingman: REQ-9]
        """
        self._database: Database = database

    def insert(self, task: Task) -> Task:
        """Insert a task including its priority and return it with the database-assigned ID.

        [wingman: REQ-1 REQ-9 REQ-10 REQ-14 REQ-15]
        """
        connection = self._database.connect()
        try:
            cursor = connection.execute(
                "INSERT INTO tasks (title, due_date, priority, status, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    task.title,
                    task.due_date.isoformat() if task.due_date is not None else None,
                    task.priority.value,
                    task.status.name,
                    task.created_at.isoformat(),
                ),
            )
            connection.commit()
            new_id = cursor.lastrowid
        except sqlite3.Error as exc:
            self._rollback(connection)
            raise DatabaseError(
                f"cannot write database: {exc}", self._database._path
            ) from exc

        task.id = int(new_id)
        return task

    def find_by_id(self, task_id: int) -> Task | None:
        """Return the task with the given ID or None.

        [wingman: REQ-6 REQ-7 REQ-8 REQ-14]
        """
        connection = self._database.connect()
        try:
            cursor = connection.execute(
                f"SELECT {_COLUMNS} FROM tasks WHERE id = ?", (task_id,)
            )
            row = cursor.fetchone()
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"database could not be read: {exc}", self._database._path
            ) from exc

        if row is None:
            return None
        return self.row_to_task(tuple(row))

    def find_open(self) -> list[Task]:
        """Select OPEN tasks ordered by due date ascending with NULL due dates last, then priority high to low.

        [wingman: REQ-4 REQ-10 REQ-11 REQ-14 REQ-15]
        """
        connection = self._database.connect()
        try:
            cursor = connection.execute(
                f"SELECT {_COLUMNS} FROM tasks WHERE status = ? "
                "ORDER BY (due_date IS NULL) ASC, due_date ASC, "
                f"{_PRIORITY_ORDER} ASC, id ASC",
                (TaskStatus.OPEN.name,),
            )
            rows = cursor.fetchall()
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"database could not be read: {exc}", self._database._path
            ) from exc

        return [self.row_to_task(tuple(row)) for row in rows]

    def update(self, task: Task) -> Task:
        """Write the task's current status, priority and fields back to its row.

        [wingman: REQ-6 REQ-10 REQ-14 REQ-15]
        """
        connection = self._database.connect()
        try:
            cursor = connection.execute(
                "UPDATE tasks SET title = ?, due_date = ?, priority = ?, status = ?, created_at = ? "
                "WHERE id = ?",
                (
                    task.title,
                    task.due_date.isoformat() if task.due_date is not None else None,
                    task.priority.value,
                    task.status.name,
                    task.created_at.isoformat(),
                    task.id,
                ),
            )
            connection.commit()
            updated_rows = cursor.rowcount
        except sqlite3.Error as exc:
            self._rollback(connection)
            raise DatabaseError(
                f"cannot write database: {exc}", self._database._path
            ) from exc

        if updated_rows == 0:
            raise DatabaseError(
                f"cannot write database: no task row with ID {task.id}",
                self._database._path,
            )
        return task

    def delete(self, task_id: int) -> None:
        """Delete the row with the given ID.

        [wingman: REQ-7 REQ-14]
        """
        connection = self._database.connect()
        try:
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            connection.commit()
        except sqlite3.Error as exc:
            self._rollback(connection)
            raise DatabaseError(
                f"cannot write database: {exc}", self._database._path
            ) from exc

    def row_to_task(self, row: tuple) -> Task:
        """Map a SQLite row (including priority) to a Task instance.

        [wingman: REQ-9 REQ-15]
        """
        try:
            task_id, title, due_date_text, priority_text, status_text, created_at_text = row
        except (TypeError, ValueError) as exc:
            raise DatabaseError(
                f"database could not be read: unexpected row shape {row!r}",
                self._database._path,
            ) from exc

        due_date: date | None = None
        if due_date_text is not None:
            try:
                due_date = date.fromisoformat(str(due_date_text))
            except ValueError as exc:
                raise DatabaseError(
                    f"database could not be read: invalid due date {due_date_text!r}",
                    self._database._path,
                ) from exc

        try:
            priority = Priority(str(priority_text).lower())
        except ValueError as exc:
            raise DatabaseError(
                f"database could not be read: unknown priority {priority_text!r}",
                self._database._path,
            ) from exc

        try:
            status = TaskStatus[str(status_text)]
        except KeyError:
            try:
                status = TaskStatus(status_text)
            except ValueError as exc:
                raise DatabaseError(
                    f"database could not be read: unknown status {status_text!r}",
                    self._database._path,
                ) from exc

        try:
            created_at = datetime.fromisoformat(str(created_at_text))
        except ValueError as exc:
            raise DatabaseError(
                f"database could not be read: invalid created_at {created_at_text!r}",
                self._database._path,
            ) from exc

        return Task(
            id=int(task_id),
            title=str(title),
            due_date=due_date,
            priority=priority,
            status=status,
            created_at=created_at,
        )

    def _rollback(self, connection: sqlite3.Connection) -> None:
        """Roll back the current transaction, ignoring secondary failures.

        [wingman: REQ-14]
        """
        try:
            connection.rollback()
        except sqlite3.Error:
            pass
