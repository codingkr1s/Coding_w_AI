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
           "-o", "junit_logging=all", "--continue-on-collection-errors"]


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


async def _exec(*args: str, timeout: float, env: dict[str, str] | None = None, cwd: str | None = None) -> tuple[int, str, bool]:
    """Run a program (never through a shell). Returns (exit code, combined output, timed out)."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env, cwd=cwd)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out.decode(errors="replace")[-OUTPUT_LIMIT:], False
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -9, "", True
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
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="wingman-run-") as tmp:
        work = Path(tmp) / "app"
        shutil.copytree(app_dir, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", ".env"))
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
    return RawRun(code, junit, out, time.monotonic() - started, timed_out)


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
