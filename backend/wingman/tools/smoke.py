"""Does the generated application start? One short start in the test sandbox (deterministic, no AI).

Structural checks (classes, methods, signatures) cannot see that an entry point constructs a class with the wrong
arguments; the application then crashes on every start. This check starts it once, the way a user would:

    cli   python -m <package> --help        (exit 0 expected; a Python traceback means the program crashed)
    asgi  python -c "import <module>; <module>.<app>"   (importing and resolving the configured application object)

Supported application types are exactly these two. Anything else is reported as `not_checked`, never as a pass.

Where it runs: the Docker sandbox (no network, no capabilities, read-only root, non-root user, memory/CPU/pid limits,
a time limit), on a temporary copy of the application. The unsandboxed local runner is used only when the developer
explicitly allowed it for tests (WINGMAN_ALLOW_UNSANDBOXED=1), with the same reduced environment as the tests. Without
a runner the result is `not_checked` with the reason; an unavailable sandbox is never reported as an application bug.

Outcome categories:
    application   the program raised in its own code (e.g. TypeError when wiring a constructor): blocks approval
    dependency    an import of a third-party package failed (declare it / prepare the environment): not a code bug
    timeout       the program did not finish in time (it may wait for input): inconclusive
    sandbox       Docker could not start the container: environment
    unsupported   no CLI entry module and no ASGI target: not checked
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

from ..models.code import SmokeCheck
from . import sandbox

SMOKE_TIMEOUT_S = 30
_TRACE = re.compile(r"Traceback \(most recent call last\):")
_LAST_EXC = re.compile(r"^(?P<type>[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt)):?\s*(?P<msg>.*)$", re.M)
_NO_MODULE = re.compile(r"No module named '([^']+)'")
_APP_FRAME = re.compile(r'File "(?:/work/|[^"]*[\\/]app[\\/])?(?P<file>[^"<>]+\.py)", line (?P<line>\d+)')


def target_of(entrypoint: str, files: list[str]) -> tuple[str, list[str]]:
    """(kind, argv after the interpreter) for the recorded entry point, or ("unsupported", [])."""
    if ":" in entrypoint:
        module, _, attr = entrypoint.partition(":")
        if re.fullmatch(r"[A-Za-z_][\w.]*", module) and re.fullmatch(r"[A-Za-z_]\w*", attr):
            code = f'import importlib; m = importlib.import_module("{module}"); getattr(m, "{attr}")'   # names validated above
            return "asgi", ["-c", code]
        return "unsupported", []
    package = entrypoint.strip()
    if package and re.fullmatch(r"[A-Za-z_][\w.]*", package) and f"{package.replace('.', '/')}/__main__.py" in files:
        return "cli", ["-m", package, "--help"]
    return "unsupported", []


def display_command(kind: str, argv: list[str]) -> str:
    """The exact command that runs, as valid shell-quoted text for the record (it is never executed through a shell)."""
    return "" if kind == "unsupported" else shlex.join(["python", *argv])


def docker_smoke_command(image: str, workdir: str, name: str, argv: list[str]) -> list[str]:
    """The exact `docker run` used for the start check: the test sandbox's isolation (asserted in the unit tests)."""
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--read-only", "--tmpfs", "/tmp:rw,size=64m",
        "--memory", sandbox.MEMORY, "--memory-swap", sandbox.MEMORY, "--cpus", "1", "--pids-limit", "128",
        "--user", "65534:65534",
        "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
        "-v", f"{workdir}:/work:rw", "-w", "/work",
        image, "python", *argv,
    ]


def classify(exit_code: int, output: str, timed_out: bool, local_roots: set[str]) -> tuple[str, str, str]:
    """(status, category, detail) from what the start produced."""
    if timed_out:
        return "inconclusive", "timeout", f"The program did not finish within {SMOKE_TIMEOUT_S}s (it may wait for input)."
    if exit_code == 125:
        return "environment", "sandbox", "Docker could not start the sandbox container (exit 125)."
    if exit_code == 0:
        return "passed", "", "Started and exited normally."
    if not _TRACE.search(output):
        tail = output.strip().splitlines()[-1:] or [""]
        return "inconclusive", "exit", f"Exited with code {exit_code} without a Python traceback: {tail[0][:200]}"
    found = list(_LAST_EXC.finditer(output))
    exc_type, message = (found[-1].group("type"), found[-1].group("msg").strip()) if found else ("Error", "")
    frames = [m.group("file").replace("\\", "/") for m in _APP_FRAME.finditer(output)]
    own = [f for f in frames if f.split("/")[0] in local_roots]
    where = f" (raised in {own[-1]})" if own else ""
    missing = _NO_MODULE.search(output)
    if exc_type.split(".")[-1] in ("ModuleNotFoundError", "ImportError") and missing:
        root = missing.group(1).split(".")[0]
        if root not in local_roots:
            return "environment", "dependency", (f"{exc_type}: {message}. The package is not available in the test "
                                                 "environment; declare it in requirements.txt and prepare the environment.")
    return "failed", "application", f"The application crashed while starting: {exc_type}: {message}{where}"[:600]


async def run(settings, app_dir: Path, entrypoint: str, files: list[str], local_roots: set[str], code_version: int,
              image: str | None = None) -> SmokeCheck:
    kind, argv = target_of(entrypoint, files)
    command = display_command(kind, argv)
    if kind == "unsupported":
        return SmokeCheck(status="not_checked", kind=kind, category="unsupported", code_version=code_version,
                          checked_at=time.time(), detail="No CLI entry module (<package>/__main__.py) and no ASGI target "
                          "recorded, so there is no supported way to start the application.")
    status = await sandbox.select_runner(settings)
    if not status.available:
        return SmokeCheck(status="not_checked", kind=kind, command=command, category="sandbox", runner=status.runner,
                          code_version=code_version, checked_at=time.time(),
                          detail=f"Not started: no sandbox is available. {status.detail}")
    with tempfile.TemporaryDirectory(prefix="wingman-smoke-") as tmp:
        work = Path(tmp) / "app"
        shutil.copytree(app_dir, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", ".env",
                                                                     "tests"))
        if status.runner == "docker":
            name = f"wingman-smoke-{uuid.uuid4().hex[:10]}"
            sandbox._open_permissions(work)
            code, out, timed_out = await sandbox._exec(
                *docker_smoke_command(image or settings.sandbox_image, str(work), name, argv), timeout=SMOKE_TIMEOUT_S)
            if timed_out:
                await sandbox._exec("docker", "kill", name, timeout=10)
        else:   # explicitly allowed for tests: the same reduced environment as the unsandboxed test runner
            env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")}
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            code, out, timed_out = await sandbox._exec(sys.executable, *argv, timeout=SMOKE_TIMEOUT_S, env=env,
                                                       cwd=str(work))
    result, category, detail = classify(code, out, timed_out, local_roots)
    return SmokeCheck(status=result, kind=kind, command=command, category=category, detail=detail,  # type: ignore[arg-type]
                      runner=status.runner, code_version=code_version, checked_at=time.time())
