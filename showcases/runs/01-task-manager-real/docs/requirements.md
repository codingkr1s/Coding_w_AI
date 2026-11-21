# Requirements: Task Manager

A single-user command-line task manager written in Python with no web interface. The user adds tasks with an optional due date and priority (low, medium, high; default medium), lists open tasks, marks tasks done, and deletes tasks from the terminal. Tasks persist between runs in a SQLite database file in the user's home directory, and invalid input (empty titles, malformed dates, invalid priorities, unknown task IDs) is rejected with clear messages and non-zero exit status.

## User roles

- **User**: The single person who owns the tasks and runs the CLI commands on their own machine; no authentication or multi-user separation exists.

## Functional requirements

### REQ-1 Add a task (must)

The system shall create a new open task from a title supplied on the command line, with an optional due date and an optional priority of low, medium or high.

Acceptance criteria:

- Given an empty task store, when the user runs the add command with title "Buy milk", then the system prints a confirmation containing the new task's numeric ID and exits with status 0.
- Given an existing task store, when the user runs the add command with title "File taxes" and due date "2025-04-15", then the task is stored with that due date and appears in the open task list.
- Given the user runs the add command with title "Call plumber" and no due date, then the task is stored with no due date and is listed after all dated tasks.
- Given the user runs the add command with title "Call plumber" and no priority, when the command executes, then the task is stored with priority medium.

_Source: description, developer request_
### REQ-2 Reject empty task title (must)

The system shall reject an add request whose title is empty or contains only whitespace, without creating a task.

Acceptance criteria:

- Given the user runs the add command with an empty title, when the command executes, then the system prints "Error: task title must not be empty" and exits with a non-zero status.
- Given the user runs the add command with a title of only spaces, when the command executes, then no task is created and the open task list is unchanged.
- Given a rejected add request, when the user lists open tasks afterwards, then the task count equals the count before the rejected request.

_Source: description_
### REQ-3 Validate due date format (must)

The system shall accept due dates only in strict ISO format YYYY-MM-DD and reject any other value with a clear error message.

Acceptance criteria:

- Given the user runs the add command with due date "15/04/2025", when the command executes, then the system prints "Error: due date must be in YYYY-MM-DD format" and exits with a non-zero status.
- Given the user runs the add command with due date "2025-02-30", when the command executes, then the system rejects it as an invalid date and no task is created.
- Given the user runs the add command with due date "2025-04-15", when the command executes, then the task is created with due date 2025-04-15.

_Source: Q2_
### REQ-4 List open tasks sorted (must)

The system shall list all open tasks sorted by due date ascending, with tasks that have no due date listed last, and within the same due date sorted by priority high to low.

Acceptance criteria:

- Given open tasks with due dates 2025-05-01, 2025-04-10 and no due date, when the user runs the list command, then the output order is 2025-04-10, 2025-05-01, then the undated task.
- Given each listed task, when the list output is printed, then every line shows the task's numeric ID, title and due date (or a no-due-date marker).
- Given no open tasks exist, when the user runs the list command, then the system prints "No open tasks" and exits with status 0.
- Given two open tasks with the same due date 2025-04-10, one with priority high and one with priority low, when the user runs the list command, then the high-priority task is listed before the low-priority task.

_Source: Q4, developer request_
### REQ-5 Flag overdue tasks (should)

The system shall mark tasks whose due date is earlier than the current local date as overdue in the list output.

Acceptance criteria:

- Given an open task with due date 2025-01-01 and today is 2025-04-01, when the user runs the list command, then that task's line contains an overdue marker.
- Given an open task with due date equal to today's date, when the user runs the list command, then that task is not marked overdue.
- Given an open task with no due date, when the user runs the list command, then that task is not marked overdue.

_Source: Q4_
### REQ-6 Mark task done (must)

The system shall mark the open task with the given numeric ID as done and remove it from the open task list.

Acceptance criteria:

- Given an open task with ID 3, when the user runs the done command with ID 3, then the system prints a confirmation and exits with status 0.
- Given task ID 3 was just marked done, when the user runs the list command, then ID 3 does not appear in the output.
- Given a task already marked done, when the user runs the done command with its ID again, then the system prints an error stating the task is not open and exits with a non-zero status.

_Source: description, Q6_
### REQ-7 Delete task with confirmation (must)

The system shall delete the task with the given numeric ID only after the user confirms an interactive yes/no prompt.

Acceptance criteria:

- Given an open task with ID 2, when the user runs the delete command with ID 2 and answers "y" to the prompt, then the task is removed and a confirmation message is printed.
- Given an open task with ID 2, when the user runs the delete command with ID 2 and answers "n" to the prompt, then the task still appears in the open task list and the command exits with status 0.
- Given the delete prompt is shown, when it is displayed, then it includes the task's ID and title so the user knows what is being deleted.

_Source: description, Q5_
### REQ-8 Unknown task ID error (must)

The system shall print a clear error and exit with a non-zero status when the done or delete command references a task ID that does not exist.

Acceptance criteria:

- Given no task with ID 99 exists, when the user runs the done command with ID 99, then the system prints "Error: no task with ID 99" and exits with a non-zero status.
- Given no task with ID 99 exists, when the user runs the delete command with ID 99, then the system prints "Error: no task with ID 99" and exits with a non-zero status.
- Given the user runs the done command with a non-numeric argument "abc", when the command executes, then the system prints an error stating the ID must be a number and exits with a non-zero status.

_Source: Q7_
### REQ-9 Persist tasks in SQLite (must)

The system shall store all tasks in a SQLite database file at a fixed path in the user's home directory so that tasks survive program restarts.

Acceptance criteria:

- Given the user adds task "Buy milk" and the program exits, when the user starts the program again and lists open tasks, then "Buy milk" is present.
- Given the database file does not exist on first run, when the user runs any command, then the system creates the database file and its schema automatically without error.
- Given the database file exists, when the user runs the add command, then the new task is written to that same fixed-path file and no other location is used.

_Source: description, Q1, Q8_
### REQ-10 Retain completed tasks (should)

The system shall keep completed tasks in the database with a done flag rather than deleting them.

Acceptance criteria:

- Given an open task is marked done, when the database is inspected, then the task row still exists with its done flag set to true.
- Given a completed task exists, when the user runs the list command, then only open tasks are shown and the completed task is omitted.
- Given a completed task exists, when the user adds a new task, then the new task receives an ID greater than the completed task's ID.

_Source: Q6, Q5_
### REQ-15 Task priority values (must)

The system shall accept only the priority values low, medium and high for a task and reject any other value with a clear error message.

Acceptance criteria:

- Given the user runs the add command with priority "urgent", when the command executes, then the system prints "Error: priority must be one of low, medium, high" and exits with a non-zero status.
- Given the user runs the add command with priority "high", when the command executes, then the task is stored with priority high and appears in the open task list.
- Given the user runs the add command with no priority, when the command executes, then the task is stored with priority medium.

_Source: developer request_

## Non-functional requirements

### REQ-11 Command response time (should)

The system shall complete any single command (add, list, done, delete) within 1 second when the database contains up to 1,000 tasks.

Acceptance criteria:

- Given a database seeded with 1,000 tasks, when the user runs the list command, then the command completes and prints output within 1 second.
- Given a database seeded with 1,000 tasks, when the user runs the add command, then the command completes within 1 second.

_Source: assumption_
### REQ-12 Command help output (should)

The system shall provide a help command that lists every supported command with its arguments and an example.

Acceptance criteria:

- Given the user runs the help command, when it executes, then the output lists add, list, done and delete, each with its arguments and one example.
- Given the user runs the program with an unrecognised command, when it executes, then the system prints an error naming the unknown command, points to the help command, and exits with a non-zero status.

_Source: assumption_
### REQ-13 Standard-library-only deployment (should)

The system shall run on Python 3.9 or later using only the Python standard library, with no third-party dependencies to install.

Acceptance criteria:

- Given a clean Python 3.9 environment with no packages installed, when the user runs the program, then all commands work without an install step.
- Given the project source tree, when dependencies are inspected, then no third-party package is declared or imported.

_Source: assumption_
### REQ-14 Database error handling (could)

The system shall print a clear error and exit with a non-zero status when the database file cannot be opened or written.

Acceptance criteria:

- Given the database path is not writable, when the user runs the add command, then the system prints an error naming the database path and exits with a non-zero status.
- Given a database file with corrupted content, when the user runs the list command, then the system prints an error stating the database could not be read and exits with a non-zero status.

_Source: assumption_

## Assumptions

- The database file is stored at a fixed path ~/.wingman/tasks.db; no environment variable or --db flag overrides it (Q8).
- Task IDs are integers assigned by the database, are never reused, and are shown in the list output (Q3).
- "Overdue" means the due date is strictly before the current local date; tasks due today are not overdue (Q4).
- The delete confirmation prompt accepts "y"/"yes" as confirmation and treats any other answer, including empty input, as cancellation.
- The tool is single-user with no authentication, accounts, or concurrency control.
- The program is invoked as a single CLI entry point with subcommands (add, list, done, delete, help).
- Completed tasks are hidden from the list command and there is no command to view them in this version (Q5, Q6).
- Python 3.9+ with only the standard library (sqlite3, argparse, datetime) is the target runtime.
- Task priority is one of low, medium, high with default medium; among tasks with the same due date (including tasks with no due date), higher priority is listed first.

## Out of scope

- Web or graphical interface
- Multiple users, accounts, or authentication
- Editing an existing task's title or due date
- Viewing, restoring, or un-deleting completed tasks
- Recurring tasks, tags, or categories
- Search, filter, or sort options beyond the default due-date and priority ordering
- Reminders, notifications, or calendar integration
- Data export, import, or sync between machines
- Configurable database location via flag or environment variable
- Undo of delete or done operations
