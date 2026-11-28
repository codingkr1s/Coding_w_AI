"""P6: deployment files rendered from a DeploymentSpec, static checks, and an optional real build-and-run check."""

from __future__ import annotations

import asyncio
import re
import socket
import time
import urllib.request
import uuid
from pathlib import Path

from ..models.code import DeployCheck, DeploymentSpec
from .pyast import parse_module
from .sandbox import _exec, docker_status

PYTHON_IMAGE = "python:3.12-slim"
BUILD_TIMEOUT_S = 600
START_TIMEOUT_S = 40


WEB_KINDS = ("asgi", "wsgi")
# The server installed next to requirements.txt, per web interface.
SERVER_PACKAGE = {"asgi": "uvicorn", "wsgi": "gunicorn"}


def server_command(spec: DeploymentSpec) -> str:
    """The container CMD (exec form) for the spec's interface.

    WSGI runs under gunicorn with ONE worker process (and a few threads): generated apps often keep their state in
    memory (one shared game, a session dictionary), which several worker processes would split. uvicorn runs one
    process by default."""
    if spec.kind == "asgi":
        return f'["uvicorn", "{spec.entrypoint}", "--host", "0.0.0.0", "--port", "{spec.port}"]'
    if spec.kind == "wsgi":
        return (f'["gunicorn", "--bind", "0.0.0.0:{spec.port}", "--workers", "1", "--threads", "4", '
                f'"--access-logfile", "-", "{spec.entrypoint}"]')
    return f'["python", "-m", "{spec.entrypoint}"]'


def render_files(spec: DeploymentSpec, package: str, project_name: str) -> dict[str, str]:
    service = re.sub(r"[^a-z0-9-]+", "-", project_name.lower()).strip("-") or "app"
    web = spec.kind in WEB_KINDS
    if web:
        cmd = server_command(spec)
        expose = f"EXPOSE {spec.port}\n"
        health = (f"HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "
                  f"\"import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:{spec.port}"
                  f"{spec.health_path or '/'}').status == 200 else 1)\"\n")
    else:
        cmd = server_command(spec)
        expose, health = "", ""
    data = f"VOLUME [\"{spec.data_dir}\"]\n" if spec.data_dir else ""
    if spec.kind == "cli" and spec.data_dir:
        # A CLI usually opens its files relative to the working directory: run it in the writable data volume (as the
        # non-root user), with the code importable from /srv/app. Otherwise SQLite cannot create its file in /srv/app.
        data += f"ENV PYTHONPATH=/srv/app\nWORKDIR {spec.data_dir}\n"
    dockerfile = (
        f"FROM {PYTHON_IMAGE}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n"
        "WORKDIR /srv/app\n"
        "COPY requirements.txt ./\n"
        f"RUN pip install --no-cache-dir -r requirements.txt{' ' + SERVER_PACKAGE[spec.kind] if web else ''}\n"
        "COPY . .\n"
        + "".join(f"ENV {pair}\n" for pair in spec.env_defaults if "=" in pair and " " not in pair.split("=")[0])
        + "RUN useradd --system --uid 10001 app"
        + (f" && mkdir -p {spec.data_dir} && chown app {spec.data_dir}" if spec.data_dir else "") + "\n"
        f"{data}USER app\n{expose}{health}CMD {cmd}\n"
    )
    defaults = dict(pair.split("=", 1) for pair in spec.env_defaults if "=" in pair)
    env_lines = "".join(f"{name}={defaults.get(name, '')}\n" for name in spec.env_vars) or "# This application needs no environment variables.\n"
    compose = (
        "services:\n"
        f"  {service}:\n"
        "    build: .\n"
        + (f"    ports:\n      - \"{spec.port}:{spec.port}\"\n" if web else "")
        + "    env_file:\n      - path: .env\n        required: false\n"
        + (f"    volumes:\n      - app-data:{spec.data_dir}\n" if spec.data_dir else "")
        + "    restart: unless-stopped\n"
        + (f"volumes:\n  app-data:\n" if spec.data_dir else "")
    )
    run_sh = ("#!/usr/bin/env sh\nset -e\ncd \"$(dirname \"$0\")\"\n"
              "[ -f .env ] || cp .env.example .env\ndocker compose up --build\n")
    run_ps1 = ("$ErrorActionPreference = 'Stop'\nSet-Location $PSScriptRoot\n"
               "if (-not (Test-Path .env)) { Copy-Item .env.example .env }\ndocker compose up --build\n")
    return {
        "Dockerfile": dockerfile, "docker-compose.yml": compose, ".env.example": env_lines,
        ".dockerignore": "__pycache__/\n.pytest_cache/\n.env\ntests/\n*.db\n", "run.sh": run_sh, "run.ps1": run_ps1,
    }


def static_checks(spec: DeploymentSpec, sources: dict[str, str], files: dict[str, str]) -> list[DeployCheck]:
    checks = []
    module_path = spec.entrypoint.split(":")[0].replace(".", "/")
    candidates = [f"{module_path}.py", f"{module_path}/__main__.py"]
    found = next((c for c in candidates if c in sources), None)
    if found is None:
        checks.append(DeployCheck(name="entrypoint module exists", status="failed",
                                  detail=f"none of {candidates} exists in the generated code"))
    else:
        module = parse_module(found, sources[found])
        attr = spec.entrypoint.split(":")[1] if ":" in spec.entrypoint else None
        defined = attr is None or attr in module.functions or attr in module.classes or re.search(
            rf"^{re.escape(attr)}\s*(:[^=]+)?=", sources[found], re.M) is not None
        checks.append(DeployCheck(name="entrypoint module exists", status="passed" if defined else "failed",
                                  detail=found if defined else f"{found} does not define '{attr}'"))
    checks.append(DeployCheck(name="requirements.txt present", status="passed" if "requirements.txt" in sources else "failed",
                              detail="" if "requirements.txt" in sources else "the Dockerfile copies requirements.txt"))
    if spec.kind not in WEB_KINDS:
        # A command-line tool has no HTTP health route; its evidence is the smoke command run in the container.
        checks.append(DeployCheck(name="health route exists in the code", status="skipped",
                                  detail="not applicable to a command-line tool (the container smoke command is the check)"))
    else:
        health_ok = bool(spec.health_path) and any(spec.health_path in t for t in sources.values())
        checks.append(DeployCheck(name="health route exists in the code", status="passed" if health_ok else "failed",
                                  detail=spec.health_path or "no health path declared"))
        checks.append(server_check(spec, sources))
    docker = files["Dockerfile"]
    checks.append(DeployCheck(name="Dockerfile is non-root and has a CMD",
                              status="passed" if "USER app" in docker and "\nCMD " in docker else "failed"))
    return checks


SERVER_CHECK = "server matches the application"


def server_check(spec: DeploymentSpec, sources: dict[str, str]) -> DeployCheck:
    """Does the configured server (uvicorn for ASGI, gunicorn for WSGI) fit the application object? Static, from the
    code (tools/web_runtime). Undecidable code is reported as skipped with the reason, never guessed."""
    from .web_runtime import detect
    detected, evidence = detect(spec.entrypoint, sources)
    if detected is None:
        return DeployCheck(name=SERVER_CHECK, status="skipped", detail=f"not determined: {evidence}")
    if detected == spec.kind:
        return DeployCheck(name=SERVER_CHECK, status="passed",
                           detail=f"{evidence}; served with {SERVER_PACKAGE[detected]}")
    return DeployCheck(name=SERVER_CHECK, status="failed",
                       detail=f"configured as {spec.kind.upper()} ({SERVER_PACKAGE[spec.kind]}), but {evidence}")


def image_tag(image_name: str) -> str:
    return f"wingman-{re.sub(r'[^a-z0-9]+', '-', image_name.lower()).strip('-')}:check"


async def probe_image(tag: str, data_dir: str) -> str:
    """Runtime facts of the built image (user, working directory, ownership/writability). No network, removed after."""
    from .deploy_diagnosis import PROBE_SCRIPT
    code, out, _ = await _exec("docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "-e",
                               f"WINGMAN_DATA={data_dir}", "--entrypoint", "sh", tag, "-c", PROBE_SCRIPT, timeout=60)
    return out if code == 0 else ""


async def docker_checks(spec: DeploymentSpec, app_dir: Path, image_name: str, docker_image: str) -> list[DeployCheck]:
    """Build the image and start it; the application must answer (service) or exit 0 (CLI)."""
    status = await docker_status(docker_image)
    if status.runner != "docker":
        # The sandbox image is only needed for tests; builds need just the daemon.
        daemon_ok = "daemon" not in status.detail and "not installed" not in status.detail
        if not daemon_ok:
            return [DeployCheck(name="docker build", status="unavailable", detail=status.detail),
                    DeployCheck(name="container starts and answers", status="unavailable", detail=status.detail)]
    tag = image_tag(image_name)
    code, out, timed_out = await _exec("docker", "build", "-t", tag, str(app_dir), timeout=BUILD_TIMEOUT_S)
    if code != 0:
        detail = "build timed out" if timed_out else out[-1500:]
        return [DeployCheck(name="docker build", status="failed", detail=detail),
                DeployCheck(name="container starts and answers", status="skipped", detail="the image did not build")]
    checks = [DeployCheck(name="docker build", status="passed", detail=tag)]
    name = f"wingman-smoke-{uuid.uuid4().hex[:8]}"
    limits = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "512m", "--cpus", "1",
              "--pids-limit", "256", "--name", name]
    if spec.kind == "cli":
        return checks + await _cli_checks(spec, tag, limits)
    port = _free_port()
    code, out, _ = await _exec("docker", "run", "-d", *limits, "-p", f"127.0.0.1:{port}:{spec.port}", tag, timeout=60)
    if code != 0:
        return checks + [DeployCheck(name="container starts and answers", status="failed", detail=out[-800:])]
    try:
        url = f"http://127.0.0.1:{port}{spec.health_path or '/'}"
        deadline = time.monotonic() + START_TIMEOUT_S
        last = "no answer"
        while time.monotonic() < deadline:
            try:
                status_code = await asyncio.to_thread(lambda: urllib.request.urlopen(url, timeout=2).status)
                if status_code == 200:
                    return checks + [DeployCheck(name="container starts and answers", status="passed",
                                                 detail=f"GET {spec.health_path or '/'} -> 200")]
                last = f"HTTP {status_code}"
            except Exception as e:  # not up yet
                last = type(e).__name__
            await asyncio.sleep(1)
        logs = (await _exec("docker", "logs", "--tail", "30", name, timeout=10))[1]
        return checks + [DeployCheck(name="container starts and answers", status="failed",
                                     detail=f"no 200 within {START_TIMEOUT_S}s ({last}). Logs: {logs[-800:]}")]
    finally:
        await _exec(*cleanup_command(name), timeout=20)


async def _cli_checks(spec: DeploymentSpec, tag: str, limits: list[str]) -> list[DeployCheck]:
    """A command-line tool has no HTTP endpoint: its evidence is process behaviour in fresh containers.

    1. the smoke command exits 0 (with a temporary volume at the data directory, as in production);
    2. what it wrote to the data directory is still there in a SECOND container (persistence across invocations);
    3. an invalid argument is rejected with a non-zero exit and without a Python traceback.
    The temporary volume and containers are Wingman's own and are always removed; user volumes are never touched."""
    limits = [a for i, a in enumerate(limits) if a != "--name" and (i == 0 or limits[i - 1] != "--name")]
    volume = f"wingman-smoke-{uuid.uuid4().hex[:8]}"
    mount = ["-v", f"{volume}:{spec.data_dir}"] if spec.data_dir else []
    checks: list[DeployCheck] = []
    try:
        code, out, timed_out = await _exec("docker", "run", "--rm", *limits, "--network", "none", *mount, tag,
                                           "python", "-m", spec.entrypoint, *spec.smoke_command.split(), timeout=60)
        smoke_ok = code == 0
        checks.append(DeployCheck(name="container starts and answers", status="passed" if smoke_ok else "failed",
                                  detail=("timed out after 60 s" if timed_out else f"exit {code}: {out[-1500:]}") if not smoke_ok
                                  else f"`{spec.smoke_command}` exit 0: {out.strip()[-200:]}"))
        if spec.data_dir:
            if not smoke_ok:
                checks.append(DeployCheck(name="data persists across container runs", status="skipped",
                                          detail="the smoke command failed"))
            else:
                code, listing, _ = await _exec("docker", "run", "--rm", *limits, "--network", "none", *mount,
                                               "--entrypoint", "sh", tag, "-c", f"ls -A {spec.data_dir}", timeout=60)
                kept = [line for line in listing.split() if line and not line.startswith(".wingman")]
                checks.append(DeployCheck(
                    name="data persists across container runs", status="passed" if code == 0 and kept else "failed",
                    detail=(f"a second container sees {', '.join(kept[:4])} in {spec.data_dir}" if kept else
                            f"nothing was written to {spec.data_dir}: the application stores its data elsewhere, so it "
                            "is lost when the container is removed")))
        code, out, _ = await _exec("docker", "run", "--rm", *limits, "--network", "none", *mount, tag,
                                   "python", "-m", spec.entrypoint, "--wingman-invalid-argument", timeout=60)
        clean = code != 0 and "Traceback" not in out
        last = out.strip().splitlines()[-1][:160] if out.strip() else "no output"
        checks.append(DeployCheck(name="invalid arguments are rejected cleanly", status="passed" if clean else "failed",
                                  detail=f"exit {code}" + ("" if clean else (": exit 0 for an unknown option" if code == 0 else
                                                                             ": a Python traceback instead of an error message"))
                                  + f" ({last})"))
    finally:
        if spec.data_dir:
            await _exec("docker", "volume", "rm", "-f", volume, timeout=20)
    return checks


def cleanup_command(name: str) -> list[str]:
    """Remove a check container AND its anonymous volumes (the Dockerfile declares VOLUME; -v stops it leaking)."""
    return ["docker", "rm", "-f", "-v", name]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
