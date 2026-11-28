"""Maintenance of user-visible features: the request reaches the page, not only the classes.

Regression for the Tic-Tac-Toe model benchmark (showcases/tictactoe-model-benchmark): "Add a move counter ... Keep the
existing architecture" was classified as a design change (no requirement, no test), and the impact analysis followed
the design classes only, so the page, rendered from a string inside main.py (a module without a design class), was
never part of the code proposal. The counter existed in the backend and was never displayed.

Mocked: model answers (canned TaskFlow fixtures; the Developer revision is replaced to record what it receives).
Real: intent detection, trace-graph impact, UI-surface discovery (AST), guarded writer, pytest, verification.
"""

from __future__ import annotations

import importlib
import sys

import pytest

from wingman.agents.developer import Developer
from wingman.agents.tester import Tester
from wingman.models.code import CodeManifest, GeneratedFile, ModuleOutput, TestFile, TestSuite
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.change_intent import classify
from wingman.tools.codewriter import sha
from wingman.tools.plantuml import PlantUMLRenderer
from wingman.tools.ui_surface import embedded_markup, route_files, ui_surface, user_visible

from test_lifecycle import app_file, project_with_tests
from test_workflow import run

ORIGINAL_REQUEST = """Add a move counter to the existing Tic-Tac-Toe game.

Display the number of valid moves played in the current game.

The counter must start at zero, increase by one after each valid move, remain unchanged after invalid moves, and reset to zero when starting a new game.

Keep the existing architecture and functionality.

Analyze the impact on requirements, UML design, code, and tests before applying the change.

After approval, update the affected artifacts and verify that existing gameplay still works."""

REEVALUATION_REQUEST = """Add a visible move counter to the Tic-Tac-Toe game.

The counter starts at zero, increments after every valid move, does not increment after invalid moves, and resets when starting a new game.

Preserve existing gameplay and ensure that requirements, UML, code, frontend, and tests remain consistent."""

VISIBLE_REQUEST = "Tasks get a priority (low, medium, high), shown next to each task on the page. Keep the existing architecture."

PAGE = '''

def page() -> str:
    """The single page of the app."""
    return """<!DOCTYPE html>
<html><body>
<h1>TaskFlow</h1>
<ul id="tasks"></ul>
<script>
async function load() {
  const res = await fetch('/tasks');
  const tasks = await res.json();
  document.getElementById('tasks').innerHTML = tasks.map(t => `<li>${t.title}</li>`).join('');
}
load();
</script>
</body></html>"""
'''


TEST_REQ_11 = '''from taskflow.models import Priority


def test_priorities_exist():
    """[wingman: REQ-11]"""
    assert [p.value for p in Priority] == ["low", "medium", "high"]
'''


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


# --- 4. a functional change is not treated as design-only -----------------------------------------------------------

@pytest.mark.parametrize("text", [ORIGINAL_REQUEST, REEVALUATION_REQUEST, VISIBLE_REQUEST,
                                  "Show the number of open tasks on the page. Do not change the architecture."])
def test_a_feature_request_with_preservation_words_is_a_requirement_change(text):
    intent = classify(text)
    assert intent.kind == "requirement", intent.reason


@pytest.mark.parametrize("text", ["Make the persistence layer a replaceable repository interface",
                                  "Add a repository interface for persistence",
                                  "Refactor the booking service into smaller classes",
                                  "Add a SQLite database so tasks survive restarts"])
def test_structural_requests_stay_design_changes(text):
    assert classify(text).kind == "design"


def test_keep_track_is_a_feature_not_a_preservation_clause():
    assert classify("Keep track of the score for each player").kind == "requirement"


# --- 2. UI embedded in a Python file is discovered (deterministic) ---------------------------------------------------

def test_html_and_javascript_inside_python_strings_are_found():
    route_module = '''
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

def create_app():
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def read_root():
        return """<!DOCTYPE html><html><body><div id="status">Loading...</div>
        <script>document.getElementById('status').innerText = 'Turn: X';</script></body></html>"""

    @app.get("/state")
    def state():
        return {"board": []}
    return app
'''
    plain = '''"""Models. Values like <b> in a docstring are not a page."""
class Game:
    def __init__(self):
        self.board = ["<", ">"]
'''
    sources = {"pkg/main.py": route_module, "pkg/models.py": plain, "pkg/templates/board.html": "<html></html>",
               "tests/test_page.py": route_module, "pkg/static/app.js": "document.querySelector('#x')"}
    assert embedded_markup(route_module) == ["create_app.read_root"]
    assert embedded_markup(plain) is None
    found = {s.path: s.kind for s in ui_surface(sources)}
    assert found == {"pkg/main.py": "embedded", "pkg/templates/board.html": "template", "pkg/static/app.js": "script"}
    assert route_files(sources) == ["pkg/main.py"]


def test_visible_and_invisible_requests_are_told_apart():
    assert user_visible(REEVALUATION_REQUEST) and user_visible(ORIGINAL_REQUEST)
    assert not user_visible("Tasks must not have a due date in the past.")


# --- helpers ---------------------------------------------------------------------------------------------------------

def _add_page(project, orch) -> str:
    """The generated main.py gets a page rendered from a Python string, recorded as generated (not a hand edit)."""
    path = "taskflow/main.py"
    file = app_file(project, path)
    content = file.read_text() + PAGE
    file.write_text(content)
    manifest = project.read("code", CodeManifest)
    for f in manifest.files:
        if f.path == path:
            f.sha256 = sha(content)
    project.amend("code", manifest)
    return content


def _developer(monkeypatch, project, touch_page: bool):
    """Replaces the model: records the files and instruction it receives; adds the priority to the page or not."""
    seen: dict = {}
    models = app_file(project, "taskflow/models.py").read_text()
    page = app_file(project, "taskflow/main.py").read_text()

    async def revise(self, design, requirements, files, instruction, classes, toolbox=None):
        seen.update(files=dict(files), instruction=instruction, classes=list(classes))
        out = [GeneratedFile(path="taskflow/models.py", elements=["class:Priority"], content=models.replace(
            "class TaskStatus(enum.Enum):",
            'class Priority(enum.Enum):\n    """How important a task is. [wingman: class:Priority REQ-11]"""\n\n'
            '    LOW = "low"\n    MEDIUM = "medium"\n    HIGH = "high"\n\n\nclass TaskStatus(enum.Enum):'))]
        if touch_page:
            out.append(GeneratedFile(path="taskflow/main.py", elements=[], content=page.replace(
                "`<li>${t.title}</li>`", "`<li>${t.title} <span class=\"priority\">${t.priority || 'medium'}</span></li>`")))
        return ModuleOutput(files=out, deviations=[])

    async def write_tests_for(self, design, requirements, entry, target_ids, module):
        seen["test_targets"] = list(target_ids)
        return TestSuite(files=[TestFile(path=module, content=TEST_REQ_11)], notes="")

    monkeypatch.setattr(Developer, "revise", revise)
    monkeypatch.setattr(Tester, "write_tests_for", write_tests_for)
    return seen


async def _analysed(orch, project, text):
    plan = orch.create_change(project.id, "auto", text)
    await orch.join(project.id)
    return orch.get_change(project, plan.id)


# --- 1, 3, 5, 6, 7: backend state and a visible UI element -----------------------------------------------------------

async def test_a_visible_feature_reaches_the_page_embedded_in_python_and_is_verified(orch, monkeypatch):
    project = await project_with_tests(orch)
    _add_page(project, orch)
    seen = _developer(monkeypatch, project, touch_page=True)

    plan = await _analysed(orch, project, VISIBLE_REQUEST)
    assert plan.kind == "requirement"                                   # not design-only
    assert plan.requirements_diff["added"] == ["REQ-11"]                # a requirement is proposed
    assert plan.tests_to_write == ["REQ-11"]                            # and a test for it
    assert plan.user_visible and plan.ui_files == ["taskflow/main.py"]
    files = {i.id: i for i in plan.impact if i.type == "file"}
    assert "embedded in Python" in files["file:taskflow/main.py"].reason   # frontend part of the impact
    assert "taskflow/models.py" in plan.affected_files                  # backend part of the impact
    assert "taskflow/controllers.py" in plan.affected_files             # the data the page reads
    assert "TaskController" in plan.affected_classes
    assert project.meta().versions == plan.base_versions | {k: v for k, v in project.meta().versions.items()
                                                             if k not in plan.base_versions}   # nothing written yet

    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert "taskflow/main.py" in seen["files"] and "taskflow/controllers.py" in seen["files"]   # full context
    assert "The user must SEE this change" in seen["instruction"] and "REQ-11:" in seen["instruction"]
    assert {c.path for c in plan.code_changes} == {"taskflow/models.py", "taskflow/main.py"}
    assert not any("does not change the user interface" in r for r in plan.risks)

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    v = plan.verification
    assert v.ui_check == "updated" and v.ui_files_changed == ["taskflow/main.py"]
    assert any(s.actor == "tool:ui" and s.action == "The user interface was updated" for s in plan.steps)
    assert v.tests_ran and not [t for t in v.failing_tests if t not in v.preexisting_failures]   # existing behaviour kept
    assert plan.tests_written and seen["test_targets"] == ["REQ-11"]     # the Tester wrote the REQ-11 test

    # observable behaviour: the generated page shows the new element; the unrelated parts are byte-identical
    root = str(project.dir / "app")
    sys.path.insert(0, root)
    try:
        for name in [m for m in sys.modules if m == "taskflow" or m.startswith("taskflow.")]:
            del sys.modules[name]
        monkeypatch.setenv("TASKFLOW_DB", str(project.dir / "ui-test.db"))
        main = importlib.import_module("taskflow.main")
        assert 'class="priority"' in main.page() and "<h1>TaskFlow</h1>" in main.page()
    finally:
        sys.path.remove(root)
        for name in [m for m in sys.modules if m == "taskflow" or m.startswith("taskflow.")]:
            del sys.modules[name]


async def test_a_backend_only_diff_for_a_visible_feature_is_flagged_and_fails_verification(orch, monkeypatch):
    project = await project_with_tests(orch)
    _add_page(project, orch)
    _developer(monkeypatch, project, touch_page=False)
    plan = await _analysed(orch, project, VISIBLE_REQUEST)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    assert any("does not change the user interface" in r for r in plan.risks)      # visible before approving the diff
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    assert plan.verification.ui_check == "unchanged"
    assert plan.status == "verification_failed"                                    # never silently "completed"
    assert "user interface was not changed" in plan.steps[-1].detail


async def test_a_visible_feature_without_any_page_says_the_impact_may_be_incomplete(orch, monkeypatch):
    project = await project_with_tests(orch)                                       # TaskFlow has no page: API only
    plan = await _analysed(orch, project, VISIBLE_REQUEST)
    assert plan.user_visible and plan.ui_files == []
    assert any("found no file that renders the user interface" in r for r in plan.risks)
    assert any(s.actor == "tool:ui" and s.status == "warning" for s in plan.steps)


# --- 8. existing maintenance workflows still work -------------------------------------------------------------------

async def test_a_rule_change_without_a_visible_part_does_not_pull_in_the_page(orch):
    project = await project_with_tests(orch)
    _add_page(project, orch)
    plan = await _analysed(orch, project, "Tasks get a priority (low, medium, high).")
    assert plan.kind == "requirement" and not plan.user_visible and plan.ui_files == []
    assert "taskflow/main.py" not in plan.affected_files
    assert not any(s.actor == "tool:ui" for s in plan.steps)


async def test_a_text_edit_is_still_an_edit(orch):
    project = await project_with_tests(orch)
    plan = await _analysed(orch, project, 'Add a comment saying "entry point" at the top of taskflow/main.py')
    assert plan.kind == "edit" and plan.ui_files == []
