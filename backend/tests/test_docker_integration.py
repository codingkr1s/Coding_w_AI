"""Real containers. Skipped automatically unless Docker is running and the sandbox image exists
(`docker build -t wingman-sandbox:1 infra/sandbox`). These tests execute harmless probe programs inside the sandbox
and build/start the TaskFlow sample; every container/image they create is uniquely named and removed afterwards.
"""

import asyncio
import shutil
import subprocess

import pytest

from wingman.config import load_settings
from wingman.llm.mock_provider import BUNDLE
from wingman.models.code import DeploymentSpec
from wingman.tools import deploy, sandbox

pytestmark = pytest.mark.docker


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        status = asyncio.run(sandbox.docker_status(load_settings().sandbox_image))
    except Exception:
        return False
    return status.available


pytestmark = [pytest.mark.docker, pytest.mark.skipif(not _docker_ready(), reason="Docker daemon or sandbox image not available")]

PROBES = '''
import os, socket, subprocess, pathlib, urllib.request
import pytest

def test_non_root():
    assert os.getuid() == 65534

def test_root_filesystem_is_read_only():
    with pytest.raises(OSError):
        open("/probe.txt", "w")

def test_no_network():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 80), timeout=3)
    assert os.listdir("/sys/class/net") == ["lo"]

def test_capabilities_dropped_and_no_new_privileges():
    status = dict(l.split(":\t") for l in open("/proc/self/status").read().splitlines() if ":\t" in l)
    assert int(status["CapEff"], 16) == 0 and int(status["CapBnd"], 16) == 0 and status["NoNewPrivs"].strip() == "1"

def test_nothing_from_the_host_is_visible():
    assert not os.path.exists("/var/run/docker.sock") and not os.path.exists("/work/.env")
    assert not any(k.endswith("_API_KEY") for k in os.environ)

def test_memory_limit_and_pid_limit():
    assert pathlib.Path("/sys/fs/cgroup/memory.max").read_text().strip() == str(512 * 1024 * 1024)
    procs = []
    try:
        with pytest.raises(OSError):
            for _ in range(300):
                procs.append(subprocess.Popen(["sleep", "3"]))
    finally:
        for p in procs:
            p.kill()
    assert len(procs) <= 128

def test_failures_and_output_are_reported():
    print("stdout-marker")
    assert 1 + 1 == 3, "deliberate"
'''


@pytest.fixture
def project_dir(tmp_path):
    app = tmp_path / "app"
    (app / "tests").mkdir(parents=True)
    (app / "tests" / "__init__.py").write_text("")
    (app / ".env").write_text("GEMINI_API_KEY=must-not-reach-the-container\n")
    return app


async def _run(app, source):
    settings = load_settings()
    status = await sandbox.select_runner(settings)
    assert status.runner == "docker"          # never the unsandboxed runner here
    (app / "tests" / "test_probe.py").write_text(source)
    raw = await sandbox.run_tests(status, settings, app)
    return raw, sandbox.parse_junit(raw.junit, {"tests/test_probe.py": source})


async def test_isolation_probes_pass_inside_the_sandbox(project_dir):
    raw, cases = await _run(project_dir, PROBES)
    outcomes = {c.name: c.outcome for c in cases}
    assert outcomes.pop("test_failures_and_output_are_reported") == "failed"     # a failing test is reported as failed
    assert outcomes and all(o == "passed" for o in outcomes.values()), outcomes
    assert "stdout-marker" in raw.output or any("stdout-marker" in c.traceback for c in cases)
    assert raw.exit_code == 1


async def test_infinite_loop_is_killed_by_the_timeout(project_dir, monkeypatch):
    monkeypatch.setattr(sandbox, "TEST_TIMEOUT_S", 6)
    raw, cases = await _run(project_dir, "import time\ndef test_forever():\n    while True:\n        time.sleep(0.1)\n")
    assert raw.timed_out and cases == [] and raw.duration < 40
    leftovers = subprocess.run(["docker", "ps", "-a", "--filter", "name=wingman-test-", "--format", "{{.Names}}"],
                               capture_output=True, text=True).stdout.split()
    assert leftovers == []


async def test_memory_hog_is_killed(project_dir):
    raw, cases = await _run(project_dir, "def test_hog():\n    d = bytearray(800 * 1024 * 1024)\n    for i in range(0, len(d), 4096):\n        d[i] = 1\n")
    assert raw.exit_code == 137 and cases == []
    assert "memory" in sandbox.explain_exit(raw.exit_code, raw.timed_out)


async def test_deployment_of_the_sample_app_builds_starts_and_answers(tmp_path):
    spec = DeploymentSpec(entrypoint="taskflow.main:app", kind="asgi", port=8000, health_path="/health",
                          env_vars=["TASKFLOW_DB"], env_defaults=["TASKFLOW_DB=/data/taskflow.db"], data_dir="/data",
                          smoke_command="")
    app = tmp_path / "app"
    shutil.copytree(BUNDLE, app, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    for name, text in deploy.render_files(spec, "taskflow", "wingman pytest sample").items():
        (app / name).write_text(text, encoding="utf-8", newline="\n")
    tag = "wingman-wingman-pytest-sample:check"
    try:
        checks = await deploy.docker_checks(spec, app, "wingman pytest sample", load_settings().sandbox_image)
    finally:
        subprocess.run(["docker", "rmi", "-f", tag], capture_output=True)
    assert [(c.name, c.status) for c in checks] == [("docker build", "passed"), ("container starts and answers", "passed")]
    left = subprocess.run(["docker", "ps", "-a", "--filter", "name=wingman-smoke-", "--format", "{{.Names}}"],
                          capture_output=True, text=True).stdout.split()
    assert left == []
