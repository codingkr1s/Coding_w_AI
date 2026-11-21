"""Command-line entry point for the wingman task manager.

Wires the persistence layer (Database -> TaskRepository) into the service
layer (TaskService) and hands the result to the CliController, which owns
argument parsing, output formatting and exit codes.
"""
from __future__ import annotations

import os
import sys

from wingman_task_cli.controllers import CliController
from wingman_task_cli.repositories import Database, TaskRepository
from wingman_task_cli.services import TaskService

DEFAULT_DB_PATH = "~/.wingman/tasks.db"
DB_PATH_ENV_VAR = "WINGMAN_TASKS_DB"


def resolve_db_path() -> str:
    """Return the database path, honouring an optional environment override."""
    raw_path = os.environ.get(DB_PATH_ENV_VAR) or DEFAULT_DB_PATH
    return os.path.expanduser(raw_path)


def build_controller(db_path: str | None = None) -> tuple[CliController, Database]:
    """Build the controller and the database it depends on."""
    database = Database(db_path or resolve_db_path())
    repository = TaskRepository(database)
    service = TaskService(repository)
    controller = CliController(service)
    return controller, database


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return the process exit status."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    controller, database = build_controller()
    try:
        return controller.run(arguments)
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
