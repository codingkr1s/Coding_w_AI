"""P6 diagnosis and repair (scenarios 10, 11, 12).

Observed on the real Sports Booking Manager: the image built, the container failed with
`sqlite3.OperationalError: unable to open database file`. Established by a runtime probe of the image: the app runs as
uid 10001, opens a RELATIVE database path, so SQLite tries to create it in the working directory /srv/app (owned by
root); /data is writable but unused. The unit tests use that evidence; the docker test reproduces it with a minimal CLI
and verifies the repair for real (build, smoke, persistence across two containers, invalid arguments).
"""

from __future__ import annotations

import asyncio
import shutil
import textwrap

import pytest

from wingman.models.code import DeployCheck, DeploymentSpec
from wingman.tools import deploy_diagnosis as dd
from wingman.tools.deploy import docker_checks, image_tag, probe_image, render_files

CLI = DeploymentSpec(entrypoint="reserve", kind="cli", port=0, health_path="", env_vars=[], env_defaults=[],
                     data_dir="/data", smoke_command="court list")
WEB = DeploymentSpec(entrypoint="shop.api:app", kind="asgi", port=8000, health_path="/health", env_vars=[],
                     env_defaults=[], data_dir="/data", smoke_command="")

# The Dockerfile Wingman generated for the Sports Booking Manager (before this fix), verbatim.
OLD_DOCKERFILE = textwrap.dedent("""\
    FROM python:3.12-slim
    ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
    WORKDIR /srv/app
    COPY requirements.txt ./
    RUN pip install --no-cache-dir -r requirements.txt
    COPY . .
    RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
    VOLUME ["/data"]
    USER app
    CMD ["python", "-m", "reserve"]
    """)
TRACE = ('exit 1: Traceback (most recent call last):\n  File "/srv/app/reserve/services.py", line 110, in connect\n'
         '    connection = sqlite3.connect(str(path))\nsqlite3.OperationalError: unable to open database file\n')
PROBE = "user=10001:app\ncwd=/srv/app\ndir=/srv/app owner=root writable=no\ndir=/data owner=app writable=yes\n"


def _failed_start() -> list[DeployCheck]:
    return [DeployCheck(name="docker build", status="passed", detail="tag"),
            DeployCheck(name="container starts and answers", status="failed", detail=TRACE)]


def test_the_observed_sqlite_failure_is_diagnosed_from_runtime_evidence():
    d = dd.diagnose(CLI, _failed_start(), {"Dockerfile": OLD_DOCKERFILE}, dd.parse_probe(PROBE))
    assert d.outcome == "Image built. Application startup failed."
    assert d.cause == "workdir_not_writable" and d.confidence == "confirmed"
    assert any("Runtime user 10001:app, working directory /srv/app (owner root, writable: no)" in e for e in d.evidence)
    repair = d.repair
    assert repair and repair.id == "run_in_data_dir" and not repair.ai_needed and not repair.tests_rerun
    new = repair.files["Dockerfile"]
    assert "USER app" in new and "USER root" not in new                       # stays non-root
    assert new.index("WORKDIR /data") < new.index("USER app") and "ENV PYTHONPATH=/srv/app" in new
    assert "+WORKDIR /data" in repair.diffs["Dockerfile"]


def test_without_a_probe_the_cause_is_not_claimed_as_confirmed():
    d = dd.diagnose(CLI, _failed_start(), {"Dockerfile": OLD_DOCKERFILE}, None)
    assert d.confidence != "confirmed" and d.repair is None


def test_a_data_dir_owned_by_root_gets_a_chown_repair_not_root():
    probe = dd.parse_probe("user=10001:app\ncwd=/data\ndir=/data owner=root writable=no\n")
    d = dd.diagnose(CLI, _failed_start(), {"Dockerfile": OLD_DOCKERFILE.replace(" && chown app /data", "")}, probe)
    assert d.cause == "data_dir_not_writable" and d.confidence == "confirmed"
    assert "chown -R app /data" in d.repair.files["Dockerfile"] and "USER app" in d.repair.files["Dockerfile"]


def test_outcome_lines_separate_build_from_startup():
    assert dd.outcome_line([]) == "Files ready; not built yet."
    assert dd.outcome_line([DeployCheck(name="docker build", status="failed")]) == "The image did not build."
    assert dd.outcome_line(_failed_start()) == "Image built. Application startup failed."
    ok = [DeployCheck(name="docker build", status="passed"), DeployCheck(name="container starts and answers", status="passed"),
          DeployCheck(name="data persists across container runs", status="failed")]
    assert "but: data persists across container runs" in dd.outcome_line(ok)


def test_new_cli_deployments_run_in_the_data_volume_web_apps_keep_their_layout():
    cli = render_files(CLI, "reserve", "Sports Booking Manager")["Dockerfile"]
    assert "WORKDIR /data" in cli and cli.index("WORKDIR /data") < cli.index("USER app")
    web = render_files(WEB, "shop", "Shop")["Dockerfile"]
    assert "WORKDIR /data" not in web and "HEALTHCHECK" in web and "EXPOSE 8000" in web   # web: HTTP health check


def _docker_daemon() -> bool:
    if shutil.which("docker") is None:
        return False
    from wingman.tools.sandbox import _exec
    try:
        code, _, _ = asyncio.run(_exec("docker", "info", timeout=20))
    except Exception:
        return False
    return code == 0


MINI_MAIN = textwrap.dedent('''\
    import argparse, sqlite3, sys

    def main(argv=None):
        parser = argparse.ArgumentParser(prog="reserve")
        parser.add_argument("--db", default="reservations.db")
        sub = parser.add_subparsers(dest="entity", required=True)
        court = sub.add_parser("court").add_subparsers(dest="action", required=True)
        court.add_parser("list")
        args = parser.parse_args(argv)
        con = sqlite3.connect(args.db)
        con.execute("CREATE TABLE IF NOT EXISTS court (name TEXT)")
        rows = con.execute("SELECT name FROM court").fetchall()
        print("No courts found" if not rows else "\\n".join(r[0] for r in rows))
        return 0

    sys.exit(main())
    ''')


@pytest.mark.docker
@pytest.mark.skipif(not _docker_daemon(), reason="Docker daemon not available")
async def test_the_sqlite_failure_is_reproduced_and_the_repair_verified_in_docker(tmp_path):
    app = tmp_path / "app"
    (app / "reserve").mkdir(parents=True)
    (app / "reserve" / "__init__.py").write_text("")
    (app / "reserve" / "__main__.py").write_text(MINI_MAIN)
    (app / "requirements.txt").write_text("")
    (app / "Dockerfile").write_text(OLD_DOCKERFILE)
    name = "wingman-diag-test"
    checks = await docker_checks(CLI, app, name, "unused")
    by = {c.name: c for c in checks}
    assert by["docker build"].status == "passed"
    assert by["container starts and answers"].status == "failed" and "unable to open database file" in by["container starts and answers"].detail
    probe = dd.parse_probe(await probe_image(image_tag(name), "/data"))
    assert probe.cwd == "/srv/app" and probe.dirs["/srv/app"]["writable"] == "no" and probe.dirs["/data"]["writable"] == "yes"
    d = dd.diagnose(CLI, checks, {"Dockerfile": OLD_DOCKERFILE}, probe)
    assert d.cause == "workdir_not_writable" and d.confidence == "confirmed" and d.repair

    (app / "Dockerfile").write_text(d.repair.files["Dockerfile"])      # what "Apply repair" writes
    checks = {c.name: c for c in await docker_checks(CLI, app, name, "unused")}
    assert checks["container starts and answers"].status == "passed", checks["container starts and answers"].detail
    assert checks["data persists across container runs"].status == "passed"
    assert "reservations.db" in checks["data persists across container runs"].detail
    assert checks["invalid arguments are rejected cleanly"].status == "passed"
    probe = dd.parse_probe(await probe_image(image_tag(name), "/data"))
    assert probe.user.startswith("10001")                                   # still non-root after the repair
