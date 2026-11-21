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


def render_files(spec: DeploymentSpec, package: str, project_name: str) -> dict[str, str]:
    service = re.sub(r"[^a-z0-9-]+", "-", project_name.lower()).strip("-") or "app"
    if spec.kind == "asgi":
        cmd = f'["uvicorn", "{spec.entrypoint}", "--host", "0.0.0.0", "--port", "{spec.port}"]'
        expose = f"EXPOSE {spec.port}\n"
        health = (f"HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "
                  f"\"import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:{spec.port}"
                  f"{spec.health_path or '/'}').status == 200 else 1)\"\n")
    else:
        cmd = f'["python", "-m", "{spec.entrypoint}"]'
        expose, health = "", ""
    data = f"VOLUME [\"{spec.data_dir}\"]\n" if spec.data_dir else ""
    dockerfile = (
        f"FROM {PYTHON_IMAGE}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n"
        "WORKDIR /srv/app\n"
        "COPY requirements.txt ./\n"
        f"RUN pip install --no-cache-dir -r requirements.txt{' uvicorn' if spec.kind == 'asgi' else ''}\n"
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
        + (f"    ports:\n      - \"{spec.port}:{spec.port}\"\n" if spec.kind == "asgi" else "")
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
    if spec.kind != "asgi":
        # A command-line tool has no HTTP health route; its evidence is the smoke command run in the container.
        checks.append(DeployCheck(name="health route exists in the code", status="skipped",
                                  detail="not applicable to a command-line tool (the container smoke command is the check)"))
    else:
        health_ok = bool(spec.health_path) and any(spec.health_path in t for t in sources.values())
        checks.append(DeployCheck(name="health route exists in the code", status="passed" if health_ok else "failed",
                                  detail=spec.health_path or "no health path declared"))
    docker = files["Dockerfile"]
    checks.append(DeployCheck(name="Dockerfile is non-root and has a CMD",
                              status="passed" if "USER app" in docker and "\nCMD " in docker else "failed"))
    return checks


async def docker_checks(spec: DeploymentSpec, app_dir: Path, image_name: str, docker_image: str) -> list[DeployCheck]:
    """Build the image and start it; the application must answer (service) or exit 0 (CLI)."""
    status = await docker_status(docker_image)
    if status.runner != "docker":
        # The sandbox image is only needed for tests; builds need just the daemon.
        daemon_ok = "daemon" not in status.detail and "not installed" not in status.detail
        if not daemon_ok:
            return [DeployCheck(name="docker build", status="unavailable", detail=status.detail),
                    DeployCheck(name="container starts and answers", status="unavailable", detail=status.detail)]
    tag = f"wingman-{re.sub(r'[^a-z0-9]+', '-', image_name.lower()).strip('-')}:check"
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
        argv = spec.smoke_command.split()
        code, out, timed_out = await _exec("docker", "run", "--rm", *limits, "--network", "none", tag,
                                           "python", "-m", spec.entrypoint, *argv, timeout=60)
        checks.append(DeployCheck(name="container starts and answers", status="passed" if code == 0 else "failed",
                                  detail=f"exit {code}: {out[-400:]}"))
        return checks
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


def cleanup_command(name: str) -> list[str]:
    """Remove a check container AND its anonymous volumes (the Dockerfile declares VOLUME; -v stops it leaking)."""
    return ["docker", "rm", "-f", "-v", name]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
