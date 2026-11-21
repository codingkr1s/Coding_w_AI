# wingman-task-cli

A single-user command-line task manager written in Python. Tasks are added from
the terminal with an optional due date, listed in due-date order, marked done,
and deleted after an interactive confirmation. Everything is stored in a SQLite
database file in your home directory, so tasks survive between runs.

Invalid input (empty titles, malformed dates, unknown task IDs) is rejected with
a clear message and a non-zero exit status.

## Features

- **Add** a task with a title and an optional due date (`YYYY-MM-DD`).
- **List** open tasks sorted by due date ascending, undated tasks last, with
  overdue tasks flagged.
- **Done** marks an open task as completed; completed tasks are retained in the
  database rather than deleted.
- **Delete** removes a task after an interactive `y/N` confirmation.
- **Help** lists every command with its arguments and an example.
- Standard library only — no third-party packages to install.

## Requirements

- Python 3.9 or later (developed against Python 3.12).

## Install

No dependencies are required. From the project root:

```bash
python -m pip install -r requirements.txt   # optional, installs nothing
```

## Run

From the project root:

```bash
python -m wingman_task_cli add "Buy milk" --due 2025-01-31
python -m wingman_task_cli list
python -m wingman_task_cli done 1
python -m wingman_task_cli delete 2
python -m wingman_task_cli help
```

Use `python -m wingman_task_cli <command> --help` for the arguments of a single
command.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `WINGMAN_TASKS_DB` | `~/.wingman/tasks.db` | Path of the SQLite database file. The parent directory is created automatically. |

## Exit codes

- `0` — the command succeeded.
- non-zero — invalid input, an unknown task ID, a declined deletion, or a
database error. A clear message is printed to standard error.

## Tests

```bash
python -m pytest
```
