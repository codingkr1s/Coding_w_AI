import importlib
import pathlib
from datetime import date
from types import SimpleNamespace

import pytest


def _new_database(repositories, tmp_path):
    try:
        return repositories.Database()
    except TypeError:
        return repositories.Database(str(tmp_path / ".wingman" / "tasks.db"))


def run(controller, argv):
    try:
        return controller.run(argv)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))

    import wingman_task_cli.repositories as repositories
    import wingman_task_cli.services as services
    import wingman_task_cli.controllers as controllers

    importlib.reload(repositories)
    importlib.reload(services)
    importlib.reload(controllers)

    db = _new_database(repositories, tmp_path)
    db.init_schema()
    service = services.TaskService(repositories.TaskRepository(db))
    controller = controllers.CliController(service)

    ns = SimpleNamespace(
        controller=controller,
        service=service,
        db=db,
        home=tmp_path,
        repositories=repositories,
    )
    yield ns
    try:
        db.close()
    except Exception:
        pass


@pytest.mark.requirement("REQ-1")
def test_add_prints_confirmation_with_id_and_exits_zero(cli, capsys):
    code = run(cli.controller, ["add", "Buy milk"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code == 0
    assert "Buy milk" in combined
    assert "1" in combined


@pytest.mark.requirement("REQ-1")
def test_add_with_due_date_appears_in_list(cli, capsys):
    run(cli.controller, ["add", "File taxes", "--due", "2025-04-15"])
    capsys.readouterr()
    code = run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "File taxes" in out
    assert "2025-04-15" in out


@pytest.mark.requirement("REQ-1")
def test_undated_task_listed_after_dated_tasks(cli, capsys):
    run(cli.controller, ["add", "Dated", "--due", "2025-05-01"])
    run(cli.controller, ["add", "Undated"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert out.index("Dated") < out.index("Undated")


@pytest.mark.requirement("REQ-2")
def test_add_empty_title_prints_error_and_nonzero(cli, capsys):
    code = run(cli.controller, ["add", ""])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "Error: task title must not be empty" in combined


@pytest.mark.requirement("REQ-2")
def test_add_whitespace_title_creates_no_task(cli, capsys):
    code = run(cli.controller, ["add", "   "])
    assert code != 0
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "No open tasks" in out


@pytest.mark.requirement("REQ-2")
def test_rejected_add_keeps_task_count(cli, capsys):
    run(cli.controller, ["add", "Existing"])
    capsys.readouterr()
    run(cli.controller, ["add", "   "])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "Existing" in out
    assert "No open tasks" not in out


@pytest.mark.requirement("REQ-3")
def test_add_slash_date_prints_format_error(cli, capsys):
    code = run(cli.controller, ["add", "Task", "--due", "15/04/2025"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "Error: due date must be in YYYY-MM-DD format" in combined


@pytest.mark.requirement("REQ-3")
def test_add_impossible_date_creates_no_task(cli, capsys):
    code = run(cli.controller, ["add", "Task", "--due", "2025-02-30"])
    assert code != 0
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "No open tasks" in out


@pytest.mark.requirement("REQ-3")
def test_add_valid_iso_date_succeeds(cli, capsys):
    code = run(cli.controller, ["add", "Task", "--due", "2025-04-15"])
    assert code == 0
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "2025-04-15" in out


@pytest.mark.requirement("REQ-4")
def test_list_orders_by_due_date_then_undated(cli, capsys):
    run(cli.controller, ["add", "May", "--due", "2025-05-01"])
    run(cli.controller, ["add", "April", "--due", "2025-04-10"])
    run(cli.controller, ["add", "Undated"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert out.index("2025-04-10") < out.index("2025-05-01") < out.index("Undated")


@pytest.mark.requirement("REQ-4")
def test_list_line_shows_id_title_and_due_date(cli, capsys):
    run(cli.controller, ["add", "Buy milk", "--due", "2025-04-15"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if "Buy milk" in ln][0]
    assert "1" in line
    assert "2025-04-15" in line


@pytest.mark.requirement("REQ-4")
def test_list_line_shows_no_due_marker_for_undated_task(cli, capsys):
    run(cli.controller, ["add", "Undated task"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if "Undated task" in ln][0]
    assert "-" in line


@pytest.mark.requirement("REQ-4")
def test_list_empty_prints_no_open_tasks_and_exits_zero(cli, capsys):
    code = run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "No open tasks" in out


@pytest.mark.requirement("REQ-5")
def test_list_marks_past_due_task_overdue(cli, capsys):
    run(cli.controller, ["add", "Old task", "--due", "2000-01-01"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if "Old task" in ln][0]
    assert "overdue" in line.lower()


@pytest.mark.requirement("REQ-5")
def test_list_does_not_mark_task_due_today_overdue(cli, capsys):
    today = date.today().isoformat()
    run(cli.controller, ["add", "Due today", "--due", today])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if "Due today" in ln][0]
    assert "overdue" not in line.lower()


@pytest.mark.requirement("REQ-5")
def test_list_does_not_mark_undated_task_overdue(cli, capsys):
    run(cli.controller, ["add", "No date"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if "No date" in ln][0]
    assert "overdue" not in line.lower()


@pytest.mark.requirement("REQ-6")
def test_done_prints_confirmation_and_exits_zero(cli, capsys):
    run(cli.controller, ["add", "Task"])
    capsys.readouterr()
    code = run(cli.controller, ["done", "1"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code == 0
    assert "1" in combined


@pytest.mark.requirement("REQ-6")
def test_done_removes_task_from_list(cli, capsys):
    run(cli.controller, ["add", "Task"])
    run(cli.controller, ["done", "1"])
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "No open tasks" in out


@pytest.mark.requirement("REQ-6")
def test_done_twice_reports_not_open(cli, capsys):
    run(cli.controller, ["add", "Task"])
    run(cli.controller, ["done", "1"])
    capsys.readouterr()
    code = run(cli.controller, ["done", "1"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "not open" in combined.lower()


@pytest.mark.requirement("REQ-7")
def test_delete_confirmed_removes_task(cli, monkeypatch, capsys):
    run(cli.controller, ["add", "Buy milk"])
    capsys.readouterr()
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    code = run(cli.controller, ["delete", "1"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code == 0
    assert "Deleted" in combined or "deleted" in combined
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "No open tasks" in out


@pytest.mark.requirement("REQ-7")
def test_delete_cancelled_keeps_task_and_exits_zero(cli, monkeypatch, capsys):
    run(cli.controller, ["add", "Buy milk"])
    capsys.readouterr()
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    code = run(cli.controller, ["delete", "1"])
    assert code == 0
    capsys.readouterr()
    run(cli.controller, ["list"])
    out = capsys.readouterr().out
    assert "Buy milk" in out


@pytest.mark.requirement("REQ-7")
def test_delete_prompt_includes_id_and_title(cli, monkeypatch, capsys):
    run(cli.controller, ["add", "Buy milk"])
    capsys.readouterr()
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return "n"

    monkeypatch.setattr("builtins.input", fake_input)
    run(cli.controller, ["delete", "1"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err + "".join(prompts)
    assert "Buy milk" in combined
    assert "1" in combined
    assert "delete" in combined.lower()


@pytest.mark.requirement("REQ-8")
def test_done_unknown_id_prints_error(cli, capsys):
    code = run(cli.controller, ["done", "99"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "Error: no task with ID 99" in combined


@pytest.mark.requirement("REQ-8")
def test_delete_unknown_id_prints_error(cli, capsys):
    code = run(cli.controller, ["delete", "99"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "Error: no task with ID 99" in combined


@pytest.mark.requirement("REQ-8")
def test_done_non_numeric_id_prints_error(cli, capsys):
    code = run(cli.controller, ["done", "abc"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "number" in combined.lower()


@pytest.mark.requirement("REQ-12")
def test_help_lists_all_commands_with_arguments(cli, capsys):
    code = run(cli.controller, ["help"])
    out = capsys.readouterr().out
    assert code == 0
    for command in ("add", "list", "done", "delete"):
        assert command in out
    assert "--due" in out


@pytest.mark.requirement("REQ-12")
def test_unknown_command_prints_error_and_nonzero(cli, capsys):
    code = run(cli.controller, ["frobnicate"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code != 0
    assert "frobnicate" in combined
    assert "help" in combined.lower()
