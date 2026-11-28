"""Running generated tests in isolation.

Generated code is untrusted. The default runner is a Docker container with no network, no capabilities,
a read-only root filesystem, a non-root user and CPU / memory / process / time limits. The project is copied
to a throw-away directory that is mounted as the only writable path; host files, credentials and the Docker
socket are never mounted.

There is deliberately NO silent fallback. If Docker (or the sandbox image) is missing, the runner reports
"unavailable". The only other runner executes the code directly on the host and is available only when the
operator has set WINGMAN_ALLOW_UNSANDBOXED=1; reports from it are labelled "local-unsandboxed".
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..models.code import TestCaseResult
from .pyast import requirement_markers

TEST_TIMEOUT_S = 120
MEMORY = "512m"
OUTPUT_LIMIT = 20_000
# junit_logging=all: the captured output of each test goes into the report (evidence for a diagnosis, e.g. the text a
# test looked for is printed, but on another line).
# --continue-on-collection-errors: one test module that cannot be imported must not stop every other module; its error
# is reported as a collection error and the rest of the suite still produces evidence.
_PYTEST = ["-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short", "--junitxml=.wingman-junit.xml",
           "-o", "junit_logging=all", "--continue-on-collection-errors", "-p", "_wingman_runner"]

# One test that never returns (an endless loop, a call that blocks forever) must not hide the results of all other
# tests: the run used to be killed after TEST_TIMEOUT_S with no report at all, so nothing could be diagnosed (observed:
# a generated test called a background cleanup loop that sleeps 30 minutes per iteration). The runner plugin below is
# written into the TEMPORARY copy of the application for one run (never into the project). It
#   - stops a test after TEST_CASE_TIMEOUT_S with an exception (POSIX: SIGALRM, i.e. the Docker sandbox), so the test
#     fails with a traceback that shows where it was waiting, and the rest of the suite still runs;
#   - writes a progress log, so that even when the whole run is killed, the finished tests keep their results and the
#     test that was running is known (see cases_from_progress).
TEST_CASE_TIMEOUT_S = 30
TIMEOUT_MARK = "WINGMAN_TEST_TIMEOUT"
RUN_TIMEOUT_MARK = "WINGMAN_RUN_TIMEOUT"
PROGRESS_FILE = ".wingman-progress.jsonl"
_RUNNER_PLUGIN = '''"""Written by Wingman into the temporary copy of the application for one test run; not part of the project."""
import json
import os
import signal
import threading
import time

import pytest

LIMIT = {limit}
PROGRESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "{progress}")


class WingmanTestTimeout(Exception):
    pass


def _log(entry):
    try:
        with open(PROGRESS, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\\n")
    except OSError:
        pass


def pytest_runtest_logstart(nodeid, location):
    _log({{"event": "start", "nodeid": nodeid, "t": time.time()}})


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        _log({{"event": "report", "nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
              "duration": round(report.duration, 3), "longrepr": str(report.longrepr)[-3000:] if report.failed else "",
              "output": (report.capstdout + report.capstderr)[-1500:]}})


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    usable = LIMIT > 0 and hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if usable:
        def expired(signum, frame):
            raise WingmanTestTimeout("{mark}: the test did not finish within %gs (Wingman's per-test time limit) and "
                                     "was stopped where it was waiting" % LIMIT)
        previous = signal.signal(signal.SIGALRM, expired)
        signal.setitimer(signal.ITIMER_REAL, LIMIT)
    try:
        yield
    finally:
        if usable:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
'''


def runner_plugin() -> str:
    return _RUNNER_PLUGIN.format(limit=float(TEST_CASE_TIMEOUT_S), progress=PROGRESS_FILE, mark=TIMEOUT_MARK)


@dataclass
class RunnerStatus:
    runner: str          # "docker" | "local-unsandboxed" | "unavailable"
    available: bool
    detail: str


@dataclass
class RawRun:
    exit_code: int
    junit: str
    output: str
    duration: float
    timed_out: bool = False
    progress: list[dict] | None = None   # the runner plugin's log: started tests and their reports, in order
    started_at: float = 0.0              # wall clock (the progress log uses wall-clock times)


async def _exec(*args: str, timeout: float, env: dict[str, str] | None = None, cwd: str | None = None) -> tuple[int, str, bool]:
    """Run a program (never through a shell). Returns (exit code, combined output, timed out). When the time limit
    stops the program, the output it wrote until then is kept (it is evidence of where it got stuck)."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env, cwd=cwd)
    chunks: list[bytes] = []

    async def pump() -> None:
        while block := await proc.stdout.read(65536):
            chunks.append(block)

    try:
        await asyncio.wait_for(pump(), timeout)
        await proc.wait()
        return proc.returncode or 0, b"".join(chunks).decode(errors="replace")[-OUTPUT_LIMIT:], False
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -9, b"".join(chunks).decode(errors="replace")[-OUTPUT_LIMIT:], True
    except asyncio.CancelledError:   # the job was cancelled: never leave the process running
        if proc.returncode is None:
            proc.kill()
        raise


async def docker_status(image: str) -> RunnerStatus:
    if shutil.which("docker") is None:
        return RunnerStatus("unavailable", False, "Docker is not installed. Install Docker Desktop to run tests in isolation.")
    code, out, timed_out = await _exec("docker", "version", "--format", "{{.Server.Version}}", timeout=10)
    if timed_out or code != 0:
        return RunnerStatus("unavailable", False, "The Docker daemon is not running. Start Docker Desktop and retry.")
    code, _, _ = await _exec("docker", "image", "inspect", image, timeout=10)
    if code != 0:
        return RunnerStatus("unavailable", False,
                            f"Sandbox image '{image}' is missing. Build it once: docker build -t {image} infra/sandbox")
    return RunnerStatus("docker", True, f"Docker {out.strip()}, image {image}")


async def select_runner(settings: Settings) -> RunnerStatus:
    status = await docker_status(settings.sandbox_image)
    if status.available:
        return status
    if settings.allow_unsandboxed:
        return RunnerStatus("local-unsandboxed", True,
                            "UNSANDBOXED: tests run directly on this machine (WINGMAN_ALLOW_UNSANDBOXED=1). " + status.detail)
    return status


def docker_command(image: str, workdir: str, name: str) -> list[str]:
    """The exact `docker run` used for tests (also asserted in the unit tests)."""
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--read-only", "--tmpfs", "/tmp:rw,size=64m",
        "--memory", MEMORY, "--memory-swap", MEMORY, "--cpus", "1", "--pids-limit", "128",
        "--user", "65534:65534",
        "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
        "-v", f"{workdir}:/work:rw", "-w", "/work",
        image, "python", *_PYTEST,
    ]


async def image_exists(image: str) -> bool:
    if shutil.which("docker") is None:
        return False
    code, _, _ = await _exec("docker", "image", "inspect", image, timeout=10)
    return code == 0


async def probe_image(image: str) -> dict | None:
    """What the image provides: Python version, installed distributions and their import names. Same isolation as a
    test run (no network, no capabilities, non-root)."""
    from .preflight import PROBE_SCRIPT
    code, out, timed_out = await _exec(
        "docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--read-only", "--user", "65534:65534", "--memory", MEMORY, image, "python", "-c", PROBE_SCRIPT, timeout=60)
    if code != 0 or timed_out:
        return None
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


async def probe_local() -> dict | None:
    """The same probe for the unsandboxed runner (the interpreter that would run the tests)."""
    from .preflight import PROBE_SCRIPT
    code, out, _ = await _exec(sys.executable, "-c", PROBE_SCRIPT, timeout=60)
    try:
        return json.loads(out.strip().splitlines()[-1]) if code == 0 else None
    except (ValueError, IndexError):
        return None


async def build_environment(base_image: str, tag: str, requirements: list[str], timeout: float = 900) -> tuple[bool, str]:
    """Build the project test environment FROM the base sandbox image with exactly the validated requirements.
    The build downloads packages from the default index; the tests that run in it still have no network."""
    from .preflight import build_context
    with build_context(base_image, requirements) as context:
        code, out, timed_out = await _exec("docker", "build", "--pull=false", "-t", tag, context, timeout=timeout)
    if timed_out:
        return False, f"The environment build timed out after {int(timeout)}s."
    return code == 0, out[-3000:]


async def run_tests(status: RunnerStatus, settings: Settings, app_dir: Path, timeout: float | None = None,
                    extra_args: tuple[str, ...] = (), image: str | None = None) -> RawRun:
    """Copy the application to a temporary directory and run pytest there."""
    timeout = TEST_TIMEOUT_S if timeout is None else timeout  # read at call time (tests patch the module constant)
    started, wall = time.monotonic(), time.time()
    with tempfile.TemporaryDirectory(prefix="wingman-run-") as tmp:
        work = Path(tmp) / "app"
        shutil.copytree(app_dir, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", ".env"))
        (work / "_wingman_runner.py").write_text(runner_plugin(), encoding="utf-8")
        if status.runner == "docker":
            name = f"wingman-test-{uuid.uuid4().hex[:10]}"
            # The container user (65534) must be able to write the junit file into the mounted copy.
            _open_permissions(work)
            try:
                code, out, timed_out = await _exec(*docker_command(image or settings.sandbox_image, str(work), name),
                                                   *extra_args, timeout=timeout)
            except asyncio.CancelledError:   # killing the docker CLI does not stop the container: stop it explicitly
                await asyncio.shield(_exec("docker", "kill", name, timeout=10))
                raise
            if timed_out:
                await _exec("docker", "kill", name, timeout=10)
        elif status.runner == "local-unsandboxed":
            env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")}
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            code, out, timed_out = await _exec(sys.executable, *_PYTEST, *extra_args, timeout=timeout, env=env, cwd=str(work))
        else:
            raise RuntimeError(status.detail)
        junit_path = work / ".wingman-junit.xml"
        junit = junit_path.read_text(encoding="utf-8") if junit_path.exists() else ""
        progress = _read_progress(work / PROGRESS_FILE)
    return RawRun(code, junit, out, time.monotonic() - started, timed_out, progress, wall)


def _read_progress(path: Path) -> list[dict]:
    entries = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:   # the last line may be cut off when the run was killed
                continue
    return entries


def _requirements_of(nodeid: str, markers: dict[str, dict[str, list[str]]]) -> tuple[str, list[str]]:
    file, _, rest = nodeid.partition("::")
    key = "::".join(part.split("[")[0] for part in rest.split("::"))
    return file, markers.get(file, {}).get(key, [])


def cases_from_progress(raw: RawRun, sources: dict[str, str]) -> list[TestCaseResult]:
    """When the whole run was killed (no junit report), the runner plugin's progress log still says which tests
    finished (with their outcome) and which test was running when the run was stopped. Tests that never started have
    no result: they are not reported at all, never as passed."""
    if not raw.progress:
        return []
    markers = {path: requirement_markers(text) for path, text in sources.items() if path.startswith("tests/")}
    order, reports, starts = [], {}, {}
    for e in raw.progress:
        nodeid = e.get("nodeid", "")
        if e.get("event") == "start":
            starts[nodeid] = e.get("t", 0.0)
            if nodeid not in order:
                order.append(nodeid)
        elif e.get("event") == "report":
            reports.setdefault(nodeid, []).append(e)
    killed_at = raw.started_at + raw.duration
    cases = []
    for nodeid in order:
        file, rids = _requirements_of(nodeid, markers)
        name = nodeid.rsplit("::", 1)[-1]
        done = reports.get(nodeid, [])
        failed = next((r for r in done if r["outcome"] == "failed"), None)
        call = next((r for r in done if r["when"] == "call"), None)
        if failed is not None:
            outcome = "error" if failed["when"] != "call" else "failed"
            cases.append(TestCaseResult(id=nodeid, name=name, outcome=outcome, duration=failed.get("duration", 0.0),
                                        message=failed["longrepr"].strip().splitlines()[-1][:600] if failed["longrepr"].strip() else "",
                                        traceback=failed["longrepr"], requirement_ids=rids, file=file, output=failed.get("output", "")))
        elif call is not None or any(r["outcome"] == "skipped" for r in done):
            skipped = any(r["outcome"] == "skipped" for r in done)
            cases.append(TestCaseResult(id=nodeid, name=name, outcome="skipped" if skipped else "passed",
                                        duration=(call or done[0]).get("duration", 0.0), requirement_ids=rids, file=file))
        else:   # started, never reported: this test was running when the run was killed
            ran = max(0.0, killed_at - starts.get(nodeid, killed_at))
            message = (f"{RUN_TIMEOUT_MARK}: the test was still running after {ran:.0f}s when the whole test run reached "
                       f"its time limit ({int(raw.duration)}s) and was killed")
            cases.append(TestCaseResult(id=nodeid, name=name, outcome="error", duration=round(ran, 2), message=message,
                                        traceback=message + "\n" + raw.output[-2000:], requirement_ids=rids, file=file,
                                        output=raw.output[-2000:]))
    return cases


def explain_exit(code: int, timed_out: bool) -> str:
    """Why a test run produced no report, in words."""
    if timed_out:
        return f"Timed out after {TEST_TIMEOUT_S}s and was killed."
    if code in (137, -9):
        return f"The test process was killed (exit {code}); most likely it exceeded the {MEMORY} memory limit."
    if code == 125:
        return "Docker could not start the sandbox container (exit 125). Check that Docker Desktop is healthy."
    return ""


def _open_permissions(path: Path) -> None:
    if os.name == "nt":
        return
    for p in [path, *path.rglob("*")]:
        p.chmod(0o777 if p.is_dir() else 0o666)


def parse_junit(xml_text: str, sources: dict[str, str]) -> list[TestCaseResult]:
    """JUnit XML -> test results, each linked to its requirements through the `requirement` markers."""
    if not xml_text.strip():
        return []
    markers = {path: requirement_markers(text) for path, text in sources.items() if path.startswith("tests/")}
    cases = []
    for node in ET.fromstring(xml_text).iter("testcase"):
        classname, name = node.get("classname", ""), node.get("name", "")
        parts = classname.split(".")
        file, chain = "", []
        for i in range(len(parts), 0, -1):
            candidate = "/".join(parts[:i]) + ".py"
            if candidate in markers:
                file, chain = candidate, parts[i:]
                break
        key = "::".join([*chain, name.split("[")[0]])
        outcome, message, trace, output = "passed", "", "", ""
        for child in node:
            if child.tag in ("failure", "error", "skipped"):
                outcome = "failed" if child.tag == "failure" else child.tag
                message = (child.get("message") or "")[:600]
                trace = (child.text or "")[-3000:]
            elif child.tag in ("system-out", "system-err") and child.text:
                output += child.text[-1500:]
        cases.append(TestCaseResult(
            id=f"{file or classname}::{'::'.join([*chain, name])}", name=name, outcome=outcome,
            duration=float(node.get("time") or 0), message=message, traceback=trace,
            requirement_ids=markers.get(file, {}).get(key, []), file=file, output=output[-2000:]))
    return cases
