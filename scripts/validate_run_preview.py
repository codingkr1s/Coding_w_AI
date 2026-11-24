"""Run & Preview end to end on a COPY of a real project (no AI call, real Docker).

    cd backend
    python ../scripts/validate_run_preview.py --source ../workspace/sports-booking-manager --out ../docs/validation/run-preview.json

Launches the application through Wingman's RuntimeManager, runs real commands (dates relative to today, so the run
never expires), checks persistence, the 24-hour rule, invalid input, stop/restart, reset, and that nothing in the
project (versions, evidence, files) changed. The copy, its image and its preview volume are removed afterwards.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from wingman.runtime import RuntimeManager, content_hash, exec2  # noqa: E402
from wingman.store import ProjectStore  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    source = Path(args.source)
    workspace = Path(tempfile.mkdtemp(prefix="wingman-run-preview-"))
    shutil.copytree(source, workspace / source.name, ignore=shutil.ignore_patterns("llm-cache", "__pycache__"))
    project = ProjectStore(workspace).get(source.name)
    manager = RuntimeManager()
    before = {"versions": dict(project.meta().versions), "content": content_hash(manager._sources(project))}
    now = dt.datetime.now()
    later = (now + dt.timedelta(days=3)).strftime("%Y-%m-%d")
    soon = now + dt.timedelta(hours=20)
    steps: list[dict] = []
    ok = True

    def expect(label: str, condition: bool) -> None:
        nonlocal ok
        ok &= condition
        steps.append({"check": label, "ok": condition})
        print(("ok   " if condition else "FAIL ") + label)

    try:
        session = await manager.launch(project)
        await manager.wait(project)
        expect("launched (state running)", session.state == "running")
        print("   suggestions:", [s["command"] for s in session.suggestions])
        commands = [
            ("court list", 0),
            ('court add --name "Court 1" --sport tennis --slot-minutes 60', 0),
            ('customer add --name "Ana Lopez" --phone +41791234567', 0),
            (f'booking create --phone +41791234567 --court "Court 1" --date {later} --time 10:00', 0),
            (f'booking create --phone +41791234567 --court "Court 1" --date {soon:%Y-%m-%d} --time {soon:%H}:00', 0),
            ("booking list", 0),
            ("booking cancel --id 2", 1),                                    # REQ-25: less than 24 hours before
            (f'booking create --phone +41791234567 --court "Court 1" --date {later} --time 10:00', 1),   # overlap
            ("booking fly", 2),                                              # invalid argument
        ]
        for line, expected in commands:
            run = await manager.run_command(project, session.session_id, line)
            steps.append({"command": line, "exit_code": run.exit_code, "stdout": run.stdout.strip()[-600:],
                          "stderr": run.stderr.strip()[-300:], "duration": run.duration})
            print(f"   $ {line}\n     exit {run.exit_code}: {(run.stdout or run.stderr).strip()[:160]}")
            expect(f"exit {expected}: {line}", run.exit_code == expected)
        listing = next(s for s in steps if s.get("command") == "booking list")["stdout"]
        expect("bookings persisted across separate invocations", "Court 1" in listing and listing.count("active") >= 2)
        expect("24-hour rule message", "less than 24 hours" in next(s for s in steps if s.get("command") == "booking cancel --id 2")["stdout"] + next(s for s in steps if s.get("command") == "booking cancel --id 2")["stderr"])
        expect("still running after failing commands", session.state == "running")
        await manager.stop(project, session.session_id)
        expect("stopped", session.state == "stopped")
        s2 = await manager.launch(project)
        await manager.wait(project)
        expect("relaunch reuses the image", s2.reused_image)
        r = await manager.run_command(project, s2.session_id, "court list")
        expect("data survives stop and relaunch", "Court 1" in r.stdout)
        await manager.reset_data(project)
        s3 = await manager.launch(project)
        await manager.wait(project)
        r = await manager.run_command(project, s3.session_id, "court list")
        expect("reset empties only the preview data", "Court 1" not in r.stdout and r.exit_code == 0)
        after = {"versions": dict(project.meta().versions), "content": content_hash(manager._sources(project))}
        expect("no Wingman version or file changed", after == before)
        expect("no database written into the project folder", not list((project.dir / "app").rglob("*.db")))
        await manager.stop(project, s3.session_id)
    finally:
        await manager.reset_data(project)
        for s in list(manager.sessions.values()):
            await exec2("docker", "rmi", "-f", s.image, timeout=60)
        shutil.rmtree(workspace, ignore_errors=True)
    result = {"project": source.name, "mode": "copy, real Docker, no AI call", "ok": ok, "steps": steps,
              "date": dt.date.today().isoformat()}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
