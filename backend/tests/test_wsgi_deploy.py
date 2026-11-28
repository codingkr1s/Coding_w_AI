"""P6 deployment of WSGI web applications (Flask), next to ASGI (FastAPI) and CLI.

Observed defect (Tic-Tac-Toe model benchmark, DeepSeek run): the deployment schema only had "asgi" and "cli", so a
generated Flask app was declared ASGI and started with uvicorn; every request failed with
`Flask.__call__() missing 1 required positional argument: 'start_response'`, and Wingman offered no repair.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap

import pytest
from pydantic import ValidationError

from wingman import lifecycle
from wingman.models.code import DeployCheck, DeploymentSpec, DeployReport
from wingman.tools import deploy, deploy_diagnosis, web_runtime

FLASK_MAIN = textwrap.dedent('''\
    from flask import Flask

    app = Flask(__name__)


    @app.get("/health")
    def health():
        return {"status": "ok"}


    @app.get("/")
    def index():
        return "<h1>hello</h1>"
''')
FLASK_FACTORY = textwrap.dedent('''\
    from flask import Flask


    def create_app():
        application = Flask(__name__)
        return application


    app = create_app()
''')
FASTAPI_MAIN = "from fastapi import FastAPI\n\napp = FastAPI()\n"
START_RESPONSE_TRACE = ('no 200 within 40s (HTTPError). Logs: "GET /health HTTP/1.1" 500 Internal Server Error\n'
                        "  File \"/usr/local/lib/python3.12/site-packages/uvicorn/middleware/asgi2.py\", line 14\n"
                        "    instance = self.app(scope)\n"
                        "TypeError: Flask.__call__() missing 1 required positional argument: 'start_response'")


def spec(kind, entry="pkg.main:app", port=8000):
    return DeploymentSpec(entrypoint=entry, kind=kind, port=port if kind != "cli" else 0,
                          health_path="/health" if kind != "cli" else "", env_vars=[], env_defaults=[], data_dir="",
                          smoke_command="")


# --- runtime detection (deterministic, from the code) ----------------------------------------------------------------

def test_flask_is_wsgi_fastapi_is_asgi():
    assert web_runtime.detect("pkg.main:app", {"pkg/main.py": FLASK_MAIN})[0] == "wsgi"
    assert web_runtime.detect("pkg.main:app", {"pkg/main.py": FLASK_FACTORY})[0] == "wsgi"     # app factory
    assert web_runtime.detect("pkg.main:app", {"pkg/main.py": FASTAPI_MAIN})[0] == "asgi"
    kind, evidence = web_runtime.detect("pkg.main:app", {"pkg/main.py": FLASK_MAIN})
    assert "Flask" in evidence and "pkg/main.py" in evidence


def test_a_factory_in_another_module_is_followed():
    # The layout of the benchmark's DeepSeek app: main.py calls create_app() from controllers.py (`-> Flask`).
    sources = {"pkg/main.py": "from pkg.controllers import create_app\n\napp = create_app()\n",
               "pkg/controllers.py": "from flask import Flask\n\n\ndef create_app(controller=None) -> Flask:\n"
                                     "    app = Flask(__name__)\n    return app\n"}
    kind, evidence = web_runtime.detect("pkg.main:app", sources)
    assert kind == "wsgi" and "pkg/controllers.py" in evidence
    fastapi = {"pkg/main.py": "from pkg.web import build\napp = build()\n",
               "pkg/web.py": "from fastapi import FastAPI\n\ndef build():\n    return FastAPI()\n"}
    assert web_runtime.detect("pkg.main:app", fastapi)[0] == "asgi"


def test_undecidable_code_is_reported_not_guessed():
    both = "import flask\nimport fastapi\napp = make()\n"
    assert web_runtime.detect("pkg.main:app", {"pkg/main.py": both}) == (None, web_runtime.detect("pkg.main:app", {"pkg/main.py": both})[1])
    assert "ambiguous" in web_runtime.detect("pkg.main:app", {"pkg/main.py": both})[1]
    assert web_runtime.detect("pkg", {"pkg/__main__.py": "print(1)\n"})[0] is None              # a CLI entry point
    assert web_runtime.detect("pkg.main:app", {"pkg/main.py": "app = object()\n"})[0] is None   # unknown framework
    assert web_runtime.detect("pkg.missing:app", {})[0] is None


def test_an_unsupported_runtime_type_is_rejected_by_the_schema():
    with pytest.raises(ValidationError):
        spec("rsgi")


# --- rendered deployment files ---------------------------------------------------------------------------------------

def test_wsgi_is_served_by_gunicorn_on_all_interfaces_with_one_worker():
    files = deploy.render_files(spec("wsgi"), "pkg", "Demo")
    d = files["Dockerfile"]
    assert "RUN pip install --no-cache-dir -r requirements.txt gunicorn\n" in d
    assert ('CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--access-logfile", "-", '
            '"pkg.main:app"]') in d
    assert "EXPOSE 8000" in d and "HEALTHCHECK" in d and "uvicorn" not in d
    assert '"8000:8000"' in files["docker-compose.yml"]


def test_asgi_and_cli_files_are_unchanged():
    a = deploy.render_files(spec("asgi"), "pkg", "Demo")["Dockerfile"]
    assert "RUN pip install --no-cache-dir -r requirements.txt uvicorn\n" in a
    assert 'CMD ["uvicorn", "pkg.main:app", "--host", "0.0.0.0", "--port", "8000"]' in a and "gunicorn" not in a
    c = deploy.render_files(spec("cli", entry="pkg"), "pkg", "Demo")
    assert "RUN pip install --no-cache-dir -r requirements.txt\n" in c["Dockerfile"]
    assert 'CMD ["python", "-m", "pkg"]' in c["Dockerfile"] and "EXPOSE" not in c["Dockerfile"]
    assert "ports:" not in c["docker-compose.yml"]


def test_the_static_check_compares_the_server_with_the_application_object():
    sources = {"pkg/main.py": FLASK_MAIN, "requirements.txt": "flask\n"}
    files = deploy.render_files(spec("asgi"), "pkg", "Demo")
    by = {c.name: c for c in deploy.static_checks(spec("asgi"), sources, files)}
    assert by[deploy.SERVER_CHECK].status == "failed" and "Flask" in by[deploy.SERVER_CHECK].detail
    by = {c.name: c for c in deploy.static_checks(spec("wsgi"), sources, deploy.render_files(spec("wsgi"), "pkg", "Demo"))}
    assert by[deploy.SERVER_CHECK].status == "passed"
    unknown = {"pkg/main.py": "app = object()\n", "requirements.txt": ""}
    by = {c.name: c for c in deploy.static_checks(spec("asgi"), unknown, files)}
    assert by[deploy.SERVER_CHECK].status == "skipped" and "not determined" in by[deploy.SERVER_CHECK].detail
    cli = {c.name for c in deploy.static_checks(spec("cli", entry="pkg"), {"pkg/__main__.py": "", "requirements.txt": ""},
                                                deploy.render_files(spec("cli", entry="pkg"), "pkg", "Demo"))}
    assert deploy.SERVER_CHECK not in cli


# --- diagnosis and repair (build succeeds, startup fails) --------------------------------------------------------------

def test_a_wsgi_app_under_uvicorn_is_diagnosed_with_a_deterministic_repair():
    files = {"Dockerfile": deploy.render_files(spec("asgi"), "pkg", "Demo")["Dockerfile"]}
    checks = [DeployCheck(name="docker build", status="passed", detail="tag"),
              DeployCheck(name="container starts and answers", status="failed", detail=START_RESPONSE_TRACE)]
    assert deploy_diagnosis.outcome_line(checks) == "Image built. Application startup failed."
    d = deploy_diagnosis.diagnose(spec("asgi"), checks, files, None)
    assert d.cause == "server_mismatch" and d.confidence == "confirmed" and d.stage == "startup"
    assert d.repair is not None and d.repair.spec_kind == "wsgi" and not d.repair.ai_needed
    new = d.repair.files["Dockerfile"]
    assert "requirements.txt gunicorn" in new and '"gunicorn", "--bind", "0.0.0.0:8000"' in new and "uvicorn" not in new
    assert new == deploy.render_files(spec("wsgi"), "pkg", "Demo")["Dockerfile"]     # same as a fresh WSGI render


def test_the_opposite_mismatch_is_repaired_too():
    files = {"Dockerfile": deploy.render_files(spec("wsgi"), "pkg", "Demo")["Dockerfile"]}
    checks = [DeployCheck(name="docker build", status="passed"),
              DeployCheck(name="container starts and answers", status="failed",
                          detail="TypeError: FastAPI.__call__() missing 2 required positional arguments: 'receive' and 'send'")]
    d = deploy_diagnosis.diagnose(spec("wsgi"), checks, files, None)
    assert d.cause == "server_mismatch" and d.repair.spec_kind == "asgi"
    assert d.repair.files["Dockerfile"] == deploy.render_files(spec("asgi"), "pkg", "Demo")["Dockerfile"]


def test_other_startup_failures_keep_their_diagnosis():
    files = {"Dockerfile": deploy.render_files(spec("asgi"), "pkg", "Demo")["Dockerfile"]}
    checks = [DeployCheck(name="docker build", status="passed"),
              DeployCheck(name="container starts and answers", status="failed",
                          detail="ModuleNotFoundError: No module named 'jinja2'")]
    assert deploy_diagnosis.diagnose(spec("asgi"), checks, files, None).cause == "module_missing"


# --- through the orchestrator ------------------------------------------------------------------------------------------

from test_evidence_currency import orch  # noqa: E402,F401  (fixture)
from test_lifecycle import app_file, project_with_tests  # noqa: E402
from test_workflow import run  # noqa: E402


async def _flask_project(orch):
    """The generated TaskFlow project with its entry module replaced by a Flask application (WSGI)."""
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "tests"))
    app_file(project, "taskflow/main.py").write_text(FLASK_MAIN.replace("pkg", "taskflow"))
    return project


async def test_a_plan_that_calls_a_flask_app_asgi_is_corrected_visibly(orch):
    project = await _flask_project(orch)                  # the mock DevOps plan says "asgi" for taskflow.main:app
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    report = project.read("deploy", DeployReport)
    assert report.spec.kind == "wsgi"
    assert "gunicorn" in app_file(project, "Dockerfile").read_text()
    assert {c.name: c.status for c in report.checks}[deploy.SERVER_CHECK] == "passed"
    assert "The plan said ASGI" in project.chat()[-1]["text"]


async def test_an_existing_asgi_deployment_of_a_flask_app_is_repaired_without_ai(orch, monkeypatch):
    project = await _flask_project(orch)
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    # The state of a project deployed before the fix: spec "asgi", Dockerfile with uvicorn.
    report = project.read("deploy", DeployReport)
    report.spec = report.spec.model_copy(update={"kind": "asgi"})
    project.write("deploy", report, agent="test", summary="pre-fix state")
    app_file(project, "Dockerfile").write_text(deploy.render_files(report.spec, "taskflow", "Todo")["Dockerfile"])
    runs = []

    async def fake_checks(spec_, app_dir, image_name, docker_image):
        dockerfile = (app_dir / "Dockerfile").read_text()
        runs.append(dockerfile)
        if "gunicorn" in dockerfile:
            return [DeployCheck(name="docker build", status="passed", detail="tag"),
                    DeployCheck(name="container starts and answers", status="passed", detail="GET /health -> 200")]
        return [DeployCheck(name="docker build", status="passed", detail="tag"),
                DeployCheck(name="container starts and answers", status="failed", detail=START_RESPONSE_TRACE)]

    async def fake_probe(tag, data_dir):
        return ""

    monkeypatch.setattr(lifecycle, "docker_checks", fake_checks)
    monkeypatch.setattr(lifecycle, "probe_image", fake_probe)
    calls = project.meta().cost.calls
    await run(orch, project, lambda: orch.validate_deploy(project.id))
    report = project.read("deploy", DeployReport)
    assert not report.verified and report.outcome == "Image built. Application startup failed."
    assert report.diagnosis["cause"] == "server_mismatch"
    assert {c.name: c.status for c in report.checks}[deploy.SERVER_CHECK] == "failed"
    await run(orch, project, lambda: orch.apply_deploy_repair(project.id, report.diagnosis["repair"]["id"]))
    report = project.read("deploy", DeployReport)
    assert report.verified and report.spec.kind == "wsgi" and len(runs) == 2
    assert report.repair_history[-1]["spec_kind"] == "wsgi"
    assert {c.name: c.status for c in report.checks}[deploy.SERVER_CHECK] == "passed"
    assert project.meta().cost.calls == calls                                        # no AI call anywhere


# --- a real Docker build and start ----------------------------------------------------------------------------------

def _docker_ok() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode == 0


@pytest.mark.skipif(not _docker_ok(), reason="Docker is not available")
async def test_a_flask_app_builds_starts_and_answers_in_docker(tmp_path):
    app = tmp_path / "app"
    (app / "pkg").mkdir(parents=True)
    (app / "pkg" / "__init__.py").write_text("")
    (app / "pkg" / "main.py").write_text(FLASK_MAIN)
    (app / "requirements.txt").write_text("flask\n")
    wrong = spec("asgi")                                      # as the pre-fix schema forced it
    for name, text in deploy.render_files(wrong, "pkg", "wsgi-check").items():
        (app / name).write_text(text)
    checks = await deploy.docker_checks(wrong, app, "wingman-test-wsgi", "wingman-sandbox:1")
    by = {c.name: c for c in checks}
    assert by["docker build"].status == "passed"                                     # build succeeds ...
    assert by["container starts and answers"].status == "failed"                     # ... startup fails
    d = deploy_diagnosis.diagnose(wrong, checks, {"Dockerfile": (app / "Dockerfile").read_text()}, None)
    assert d.cause == "server_mismatch" and d.confidence == "confirmed"
    (app / "Dockerfile").write_text(d.repair.files["Dockerfile"])
    fixed = wrong.model_copy(update={"kind": d.repair.spec_kind})
    checks = await deploy.docker_checks(fixed, app, "wingman-test-wsgi", "wingman-sandbox:1")
    by = {c.name: c for c in checks}
    assert by["container starts and answers"].status == "passed", by["container starts and answers"].detail
    assert by["container starts and answers"].detail == "GET /health -> 200"
