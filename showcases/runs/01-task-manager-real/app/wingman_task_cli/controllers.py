"""Command-line controller for the Wingman task manager.

This module is the CLI layer: it parses arguments with argparse, delegates the
work to :class:`wingman_task_cli.services.TaskService` and maps domain errors
to human readable messages and process exit codes.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from wingman_task_cli.models import (
    DatabaseError,
    Task,
    TaskNotFoundError,
    ValidationError,
)
from wingman_task_cli.services import TaskService


class _CliArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that reports errors in the CLI's own style.

    argparse's default behaviour prints a usage line and exits with status 2;
    this subclass keeps the exit status but also points the user at the help
    command, as required for unrecognised commands.
    [wingman: class:_CliArgumentParser REQ-12]
    """

    def error(self, message: str) -> None:  # type: ignore[override]
        """Print the usage, the error and a pointer to the help command.

        [wingman: REQ-12]
        """
        self.print_usage(sys.stderr)
        print(f"Error: {message}", file=sys.stderr)
        print("Run 'help' to see the available commands.", file=sys.stderr)
        raise SystemExit(2)


class CliController:
    """argparse entry point: parses subcommands, calls the service, formats output and maps errors to exit codes.

    [wingman: class:CliController REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-12 REQ-13 REQ-14 REQ-15]
    """

    def __init__(self, service: TaskService) -> None:
        """Store the service and build the argument parser.

        [wingman: REQ-12]
        """
        self.service: TaskService = service
        self.parser: argparse.ArgumentParser = self.build_parser()

    def run(self, argv: list[str]) -> int:
        """Dispatch the subcommand and return the process exit status.

        Catches ValidationError, TaskNotFoundError and DatabaseError and turns
        them into an error message on stderr plus a non-zero exit status.
        [wingman: REQ-1 REQ-4 REQ-6 REQ-7 REQ-12 REQ-14]
        """
        try:
            args = self.parser.parse_args(argv)
        except SystemExit as exc:  # argparse already printed its message
            code = exc.code
            if isinstance(code, int):
                return code
            return 1

        handlers = {
            "add": self.handle_add,
            "list": self.handle_list,
            "done": self.handle_done,
            "delete": self.handle_delete,
            "help": self.handle_help,
        }
        handler = handlers.get(args.command)
        if handler is None:
            print(f"Error: unknown command '{args.command}'", file=sys.stderr)
            print("Run 'help' to see the available commands.", file=sys.stderr)
            return 2

        try:
            return handler(args)
        except ValidationError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
        except TaskNotFoundError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
        except DatabaseError as exc:
            print(f"Error: {exc.message}: {exc.path}", file=sys.stderr)
            return 1

    def build_parser(self) -> argparse.ArgumentParser:
        """Build the parser with add (--due, --priority), list, done, delete and help subcommands and examples.

        [wingman: REQ-12 REQ-15]
        """
        parser = _CliArgumentParser(
            prog="wingman",
            description="A small single-user task manager backed by SQLite.",
            epilog=(
                "Examples:\n"
                "  wingman add \"Buy milk\" --due 2025-04-15 --priority high\n"
                "  wingman list\n"
                "  wingman done 3\n"
                "  wingman delete 2\n"
                "  wingman help"
            ),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        subparsers = parser.add_subparsers(dest="command", metavar="command")
        subparsers.required = True

        add_parser = subparsers.add_parser(
            "add",
            help="Add a new open task",
            description="Add a new open task with an optional due date and priority.",
            epilog='Example: wingman add "Buy milk" --due 2025-04-15 --priority high',
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        add_parser.add_argument("title", help="title of the new task")
        add_parser.add_argument(
            "--due",
            dest="due",
            default=None,
            metavar="YYYY-MM-DD",
            help="optional due date in strict ISO format YYYY-MM-DD",
        )
        add_parser.add_argument(
            "--priority",
            dest="priority",
            default=None,
            metavar="low|medium|high",
            help="optional priority: low, medium or high (default medium)",
        )

        list_parser = subparsers.add_parser(
            "list",
            help="List open tasks sorted by due date",
            description="List all open tasks ordered by due date, undated tasks last.",
            epilog="Example: wingman list",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        list_parser.add_argument(
            "--unused",
            dest="unused",
            nargs="?",
            default=None,
            help=argparse.SUPPRESS,
        )

        done_parser = subparsers.add_parser(
            "done",
            help="Mark a task as done",
            description="Mark the open task with the given ID as done.",
            epilog="Example: wingman done 3",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        done_parser.add_argument("task_id", help="numeric ID of the task")

        delete_parser = subparsers.add_parser(
            "delete",
            help="Delete a task after confirmation",
            description="Delete the task with the given ID after a yes/no prompt.",
            epilog="Example: wingman delete 2",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        delete_parser.add_argument("task_id", help="numeric ID of the task")

        subparsers.add_parser(
            "help",
            help="Show every command with its arguments and an example",
            description="Show every command with its arguments and an example.",
            epilog="Example: wingman help",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )

        return parser

    def handle_add(self, args: argparse.Namespace) -> int:
        """Call add_task with title, due date and priority and print the confirmation with the new ID.

        [wingman: REQ-1 REQ-2 REQ-3 REQ-14 REQ-15]
        """
        task = self.service.add_task(args.title, args.due, args.priority)
        if task.due_date is not None:
            print(
                f"Added task {task.id}: {task.title} "
                f"(due {task.due_date.isoformat()}, priority {task.priority.value})"
            )
        else:
            print(f"Added task {task.id}: {task.title} (priority {task.priority.value})")
        return 0

    def handle_list(self, args: argparse.Namespace) -> int:
        """Print the sorted open tasks or 'No open tasks'.

        [wingman: REQ-4 REQ-5 REQ-14]
        """
        tasks = self.service.list_open_tasks()
        if not tasks:
            print("No open tasks")
            return 0
        today = date.today()
        for task in tasks:
            print(self.format_task(task, today))
        return 0

    def handle_done(self, args: argparse.Namespace) -> int:
        """Mark the given task done and print a confirmation.

        [wingman: REQ-6 REQ-8 REQ-14]
        """
        task_id = self.parse_task_id(args.task_id)
        task = self.service.mark_done(task_id)
        print(f"Marked task {task.id} as done")
        return 0

    def handle_delete(self, args: argparse.Namespace) -> int:
        """Load the task via get_task, show the confirmation prompt and delete the task only on 'y'/'yes'.

        [wingman: REQ-7 REQ-8 REQ-14]
        """
        task_id = self.parse_task_id(args.task_id)
        task = self.service.get_task(task_id)
        if not self.confirm_delete(task):
            print("Cancelled")
            return 0
        self.service.delete_task(task_id)
        print(f"Deleted task {task_id}")
        return 0

    def handle_help(self, args: argparse.Namespace) -> int:
        """Print every command with its arguments and one example.

        [wingman: REQ-12]
        """
        lines = [
            "Available commands:",
            "",
            "  add <title> [--due YYYY-MM-DD] [--priority low|medium|high]",
            "      Add a new open task with an optional due date and priority.",
            '      Example: wingman add "Buy milk" --due 2025-04-15 --priority high',
            "",
            "  list",
            "      List open tasks sorted by due date, undated tasks last.",
            "      Example: wingman list",
            "",
            "  done <id>",
            "      Mark the open task with the given numeric ID as done.",
            "      Example: wingman done 3",
            "",
            "  delete <id>",
            "      Delete the task with the given numeric ID after confirmation.",
            "      Example: wingman delete 2",
            "",
            "  help",
            "      Show this help text.",
            "      Example: wingman help",
        ]
        print("\n".join(lines))
        return 0

    def confirm_delete(self, task: Task) -> bool:
        """Prompt 'Delete task <id> "<title>"? [y/N]' and return True only for y/yes.

        [wingman: REQ-7]
        """
        prompt = f'Delete task {task.id} "{task.title}"? [y/N] '
        try:
            answer = input(prompt)
        except EOFError:
            return False
        return answer.strip().lower() in ("y", "yes")

    def format_task(self, task: Task, today: date) -> str:
        """Render one output line with ID, title, due date or no-due marker, priority and overdue marker.

        [wingman: REQ-4 REQ-5]
        """
        due_text = task.due_date.isoformat() if task.due_date is not None else "-"
        line = f"{task.id}: {task.title} (due {due_text}) [{task.priority.value}]"
        if task.is_overdue(today):
            line += " OVERDUE"
        return line

    def parse_task_id(self, text: str) -> int:
        """Convert the ID argument to int, raising ValidationError for non-numeric input.

        [wingman: REQ-8]
        """
        try:
            return int(str(text).strip())
        except (TypeError, ValueError):
            raise ValidationError(f"task ID must be a number: {text}") from None
