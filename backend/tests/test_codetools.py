"""Deterministic P4-P7 tools: guarded writer, AST comparison, sandbox command line, deployment files."""

import pytest

from wingman.models.code import DeploymentSpec
from wingman.models.design import DesignModel
from wingman.tools import deploy, sandbox
from wingman.tools.codewriter import CodeWriter, UnsafePathError, sha
from wingman.tools.drift import apply_code_to_design, compare_design_code, parse_sources
from wingman.tools.pyast import norm_type, parse_module, requirement_markers


@pytest.fixture
def writer(settings):
    from wingman.store import ProjectStore
    return CodeWriter(ProjectStore(settings.workspace).create("Writer", "A project to test the file writer."))


# --- guarded writer ---------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["../escape.py", "a/../../escape.py", "/etc/passwd", "C:/Windows/x.py",
                                  ".wingman/manifest.json", "pkg/.git/config", "..\\escape.py", "a\x00b.py", ""])
def test_unsafe_paths_are_rejected(writer, path):
    with pytest.raises(UnsafePathError):
        writer.resolve(path)
    result = writer.write_many({path: "x = 1\n"}, {})
    assert result.written == [] and path in result.rejected


def test_writes_are_confined_to_the_app_folder(writer):
    result = writer.write_many({"pkg/a.py": "x = 1\n"}, {})
    assert result.written == ["pkg/a.py"]
    assert (writer.project.dir / "app" / "pkg" / "a.py").read_text() == "x = 1\n"
    assert not (writer.project.dir / "pkg").exists()


def test_symlinks_cannot_redirect_a_write(writer, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = writer.root / "link"
    writer.root.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this system")
    assert writer.write_many({"link/evil.py": "x"}, {}).rejected
    assert not (outside / "evil.py").exists()


def test_edited_files_conflict_instead_of_being_overwritten(writer):
    writer.write_many({"a.py": "v1\n"}, {})
    recorded = {"a.py": sha("v1\n")}
    (writer.root / "a.py").write_text("hand edit\n")
    result = writer.write_many({"a.py": "v2\n"}, recorded)
    assert result.conflicts == ["a.py"] and (writer.root / "a.py").read_text() == "hand edit\n"
    assert "-hand edit" in writer.preview("a.py", "v2\n")  # the developer sees what would be lost
    assert writer.write_many({"a.py": "v2\n"}, recorded, overwrite=True).written == ["a.py"]
    assert (writer.root / "a.py").read_text() == "v2\n"


def test_unknown_existing_files_are_treated_as_user_files(writer):
    (writer.root).mkdir(parents=True, exist_ok=True)
    (writer.root / "mine.py").write_text("mine\n")
    assert writer.write_many({"mine.py": "generated\n"}, {}).conflicts == ["mine.py"]


def test_oversized_files_are_rejected(writer):
    assert writer.write_many({"big.py": "x" * 500_000}, {}).rejected["big.py"] == "file too large"


# --- AST ----------------------------------------------------------------------------------------------

SOURCE = '''
import enum
class Color(enum.Enum):
    RED = 1
    BLUE = 2
class Base: ...
class Cart(Base):
    items: list[str]
    def __init__(self, owner: str):
        self.owner: str = owner
    def add(self, item: "str", qty: int = 1) -> None: ...
    async def total(self) -> float: ...
'''


def test_parse_module_extracts_classes_methods_and_enums():
    module = parse_module("cart.py", SOURCE)
    cart = module.classes["Cart"]
    assert cart.bases == ["Base"] and cart.attrs["owner"] == "str" and cart.attrs["items"] == "list[str]"
    assert [p.name for p in cart.methods["add"].params] == ["item", "qty"] and cart.methods["total"].is_async
    assert module.classes["Color"].is_enum and module.classes["Color"].enum_values == ["RED", "BLUE"]


def test_syntax_errors_are_reported_not_raised():
    assert "line" in parse_module("bad.py", "def (:").error


def test_type_normalisation():
    assert norm_type("Optional[int]") == "int|None"
    assert norm_type("int | None") == "int|None"
    assert norm_type("'str'") == "str"


def requirement_markers_cover_functions_classes_and_module_marks():
    markers = requirement_markers('''
import pytest
pytestmark = pytest.mark.requirement("REQ-9")
@pytest.mark.requirement("REQ-1", "REQ-2")
def test_a(): ...
class TestGroup:
    @pytest.mark.requirement("REQ-3")
    def test_b(self): ...
def helper(): ...
''')
    assert markers == {"test_a": ["REQ-1", "REQ-2", "REQ-9"], "TestGroup::test_b": ["REQ-3", "REQ-9"]}


# --- design <-> code comparison ---------------------------------------------------------------------------

def fixture_sources():
    from wingman.llm.mock_provider import BUNDLE
    return {p.relative_to(BUNDLE).as_posix(): p.read_text(encoding="utf-8") for p in (BUNDLE / "taskflow").glob("*.py")}


def test_reference_project_conforms_to_its_design(design):
    items = compare_design_code(design, parse_sources(fixture_sources()))
    assert not [i for i in items if i.severity == "error"], items


def test_each_kind_of_structural_difference_is_detected(design):
    sources = fixture_sources()
    sources["taskflow/services.py"] = (sources["taskflow/services.py"]
                                       .replace("def delete_task(self, task_id: int)", "def delete_task(self, id: int)")
                                       .replace("def complete_task", "def finish_task"))
    sources["taskflow/models.py"] = sources["taskflow/models.py"].replace('DONE = "done"', 'DONE = "done"\n    ARCHIVED = "a"')
    sources["taskflow/extra.py"] = "class Helper:\n    def run(self): ...\n"
    items = {(i.kind, i.element) for i in compare_design_code(design, parse_sources(sources))}
    assert ("signature_changed", "TaskService.delete_task") in items
    assert ("missing_method", "TaskService.complete_task") in items
    assert ("extra_method", "TaskService.finish_task") in items
    assert ("enum_changed", "class:TaskStatus") in items
    assert ("extra_class", "class:Helper") in items
    del sources["taskflow/repositories.py"]
    assert ("missing_class", "class:TaskRepository") in {(i.kind, i.element) for i in compare_design_code(design, parse_sources(sources))}


def test_known_extras_are_baseline_not_drift(design):
    sources = fixture_sources()
    extras = {i.element for i in compare_design_code(design, parse_sources(sources)) if i.kind.startswith("extra_")}
    assert extras  # TaskIn / TaskOut / _out helpers etc.
    again = compare_design_code(design, parse_sources(sources), extras)
    assert all(i.severity == "info" for i in again if i.kind.startswith("extra_"))


def test_code_to_design_adds_classes_methods_and_updates_signatures(design):
    sources = fixture_sources()
    sources["taskflow/services.py"] = sources["taskflow/services.py"].replace(
        "def delete_task(self, task_id: int) -> None:", "def delete_task(self, task_id: int, force: bool = False) -> None:")
    sources["taskflow/notifier.py"] = "class EmailNotifier:\n    def send(self, to: str, body: str) -> bool: ...\n"
    new, changes = apply_code_to_design(design, parse_sources(sources))
    names = {c.name: c for c in new.classes}
    assert "EmailNotifier" in names and names["EmailNotifier"].requirement_ids == []
    delete = next(m for m in names["TaskService"].methods if m.name == "delete_task")
    assert [p.name for p in delete.parameters] == ["task_id", "force"]
    assert len(changes) >= 2
    assert DesignModel.model_validate(new.model_dump())          # still a valid design model
    assert design.model_dump() != new.model_dump()               # and the original was not mutated in place
    assert "EmailNotifier" not in {c.name for c in design.classes}


def test_unrequested_design_removals_are_flagged(design):
    from wingman.tools.docs import unrequested_removals
    new = design.model_copy(deep=True)
    new.classes = [c for c in new.classes if c.name not in ("TaskRepository", "TaskStatus")]
    flagged = unrequested_removals(design, new, "Please remove the repository layer")
    assert "class:TaskStatus" in flagged and "class:TaskRepository" not in flagged   # named in the request


# --- sandbox and deployment -------------------------------------------------------------------------------------

def test_docker_test_command_is_locked_down():
    cmd = sandbox.docker_command("img:1", "/tmp/work", "n")
    joined = " ".join(cmd)
    for flag in ("--network none", "--cap-drop ALL", "no-new-privileges", "--read-only", "--memory 512m",
                 "--pids-limit 128", "--user 65534:65534"):
        assert flag in joined
    assert "docker.sock" not in joined and "--privileged" not in joined
    assert cmd.count("-v") == 1 and cmd[cmd.index("-v") + 1] == "/tmp/work:/work:rw"   # the only mount


async def test_unavailable_docker_is_reported_never_faked(settings, monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    status = await sandbox.select_runner(settings)
    assert status.runner == "unavailable" and not status.available and "Docker" in status.detail
    settings.allow_unsandboxed = True
    assert (await sandbox.select_runner(settings)).runner == "local-unsandboxed"


def test_junit_results_are_linked_to_requirements():
    xml = ('<testsuites><testsuite><testcase classname="tests.unit.test_a" name="test_x[1]" time="0.1">'
           '<failure message="boom">trace</failure></testcase></testsuite></testsuites>')
    sources = {"tests/unit/test_a.py": 'import pytest\n@pytest.mark.requirement("REQ-7")\ndef test_x(): ...\n'}
    case = sandbox.parse_junit(xml, sources)[0]
    assert case.outcome == "failed" and case.requirement_ids == ["REQ-7"] and case.file == "tests/unit/test_a.py"


def test_deployment_files_for_services_and_cli():
    spec = DeploymentSpec(entrypoint="app.main:app", kind="asgi", port=8000, health_path="/health", env_vars=["DB"],
                          env_defaults=["DB=/data/x.db"], data_dir="/data", smoke_command="")
    files = deploy.render_files(spec, "app", "My App")
    assert "uvicorn" in files["Dockerfile"] and "USER app" in files["Dockerfile"] and "ENV DB=/data/x.db" in files["Dockerfile"]
    assert "8000:8000" in files["docker-compose.yml"] and "app-data:/data" in files["docker-compose.yml"]
    assert files[".env.example"] == "DB=/data/x.db\n"
    cli = DeploymentSpec(entrypoint="tool", kind="cli", port=0, health_path="", env_vars=[], env_defaults=[],
                         data_dir="", smoke_command="list")
    cli_files = deploy.render_files(cli, "tool", "Tool")
    assert 'CMD ["python", "-m", "tool"]' in cli_files["Dockerfile"] and "ports" not in cli_files["docker-compose.yml"]
    checks = deploy.static_checks(spec, {"requirements.txt": "x", "app/main.py": "app = 1\nprint('/health')"}, files)
    assert all(c.status == "passed" for c in checks if c.name != deploy.SERVER_CHECK)
    # `app = 1` is no known web framework: the server check says so instead of guessing (tests/test_wsgi_deploy.py)
    server = next(c for c in checks if c.name == deploy.SERVER_CHECK)
    assert server.status == "skipped" and "not determined" in server.detail
    bad = deploy.static_checks(spec, {"app/main.py": "x = 1"}, files)
    assert {c.name for c in bad if c.status == "failed"} >= {"entrypoint module exists", "requirements.txt present"}


def test_typing_aliases_are_not_signature_drift():
    assert norm_type("List[Dict[str, int]] | None") == norm_type("list[dict[str, int]] | None")
    assert norm_type("Optional[List[str]]") == norm_type("list[str] | None")


def test_imports_the_sandbox_cannot_satisfy_are_reported():
    from wingman.tools.codegen import unavailable_imports
    sources = {"app/models.py": "import json\nimport sqlalchemy\nfrom fastapi import FastAPI\nfrom app.x import y\n",
               "app/b.py": "import numpy.linalg\nfrom . import sibling\n"}
    assert unavailable_imports(sources, "app") == {"sqlalchemy": ["app/models.py"], "numpy": ["app/b.py"]}


def test_sanitize_path_does_not_turn_traversal_into_a_valid_path():
    from wingman.tools.codegen import sanitize_path
    assert sanitize_path("../evil.py", "pkg") is None          # lstrip("./") used to turn this into "evil.py"
    assert sanitize_path("a/../../evil.py", "pkg") is None
    assert sanitize_path("./pkg/a.py", "pkg") == "pkg/a.py"
    assert sanitize_path(".github/ci.yml", "pkg") == ".github/ci.yml"   # dotfiles keep their dot
    assert sanitize_path("/abs.py", "pkg") is None and sanitize_path("C:/x.py", "pkg") is None


def test_check_containers_are_removed_together_with_their_anonymous_volumes():
    cmd = deploy.cleanup_command("wingman-smoke-abc")
    assert cmd[:3] == ["docker", "rm", "-f"] and "-v" in cmd and cmd[-1] == "wingman-smoke-abc"   # leaked a volume per run before


def test_killed_test_runs_are_explained():
    assert "memory" in sandbox.explain_exit(137, False) and "Timed out" in sandbox.explain_exit(-9, True)
    assert "Docker could not start" in sandbox.explain_exit(125, False) and sandbox.explain_exit(1, False) == ""


def test_plantuml_is_only_published_on_localhost():
    from wingman.config import REPO_ROOT
    compose = (REPO_ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    assert '"127.0.0.1:18080:8080"' in compose


def test_a_cli_tool_has_no_health_route_check_instead_of_a_fake_pass():
    cli = DeploymentSpec(entrypoint="tool", kind="cli", port=0, health_path="", env_vars=[], env_defaults=[],
                         data_dir="", smoke_command="list")
    files = deploy.render_files(cli, "tool", "Tool")
    checks = {c.name: c for c in deploy.static_checks(cli, {"requirements.txt": "x", "tool/__main__.py": "print(1)"}, files)}
    assert checks["health route exists in the code"].status == "skipped"
    assert "not applicable" in checks["health route exists in the code"].detail
