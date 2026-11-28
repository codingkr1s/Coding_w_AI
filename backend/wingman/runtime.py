"""Run & Preview: run the real generated application from P6, in isolated Docker containers. No AI call.

CLI tools: every command is a separate `docker run --rm … python -m <entry> <args>` against a named preview volume
mounted at the data directory (data persists between commands). Arguments are an argv array, never a shell string.
Web services: one long-running container published on 127.0.0.1 only; readiness is a real HTTP answer.

A session records the content hash of the application files it runs, so a later code change shows it as outdated.
Nothing here writes a Wingman artefact: launching, commands and reset never change versions or test evidence.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shlex
import socket
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Literal

from pydantic import BaseModel

from .models.code import DeployReport
from .store import Project
from .tools.codewriter import CodeWriter
from .tools.evidence import raw_hashes

LABEL = "wingman.preview"
LIMITS = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "512m", "--cpus", "1",
          "--pids-limit", "256"]
BUILD_TIMEOUT_S = 600
COMMAND_TIMEOUT_S = 60
READY_TIMEOUT_S = 60
IDLE_S = 30 * 60
MAX_LIFETIME_S = 2 * 60 * 60
MAX_LINE = 2000
MAX_ARGS = 64
OUTPUT_LIMIT = 64_000
HISTORY = 100
SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")

State = Literal["launching", "running", "stopping", "stopped", "failed", "expired"]


class CommandRun(BaseModel):
    id: str
    line: str
    argv: list[str]
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False
    ts: float = 0.0


class RuntimeSession(BaseModel):
    session_id: str
    project_id: str
    kind: Literal["cli", "asgi", "wsgi"]
    state: State = "launching"
    stage: str = ""                       # what launching is doing right now (from the backend, not invented)
    entrypoint: str = ""
    image: str = ""
    image_id: str = ""
    content_hash: str = ""
    code_version: int = 0
    started_at: float = 0.0
    last_activity: float = 0.0
    container: str = ""
    url: str = ""
    host_port: int = 0
    exit_code: int | None = None
    error: str = ""
    error_kind: str = ""                  # build | startup | readiness | crash | docker
    error_output: str = ""
    volume: str = ""
    data_dir: str = ""
    limits: dict[str, str] = {}
    reused_image: bool = False
    suggestions: list[dict[str, str]] = []
    history: list[CommandRun] = []


class RuntimeError_(Exception):
    """A request the runtime refuses (shown as 409/422 by the API)."""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "app"


def content_hash(sources: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(raw_hashes(sources), sort_keys=True).encode()).hexdigest()


def parse_command(line: str, entrypoint: str) -> list[str]:
    """User input -> argv for the application. Never a shell: quotes are honoured, nothing is expanded."""
    if len(line) > MAX_LINE:
        raise RuntimeError_(f"The command is longer than {MAX_LINE} characters.")
    try:
        argv = shlex.split(line, posix=True)
    except ValueError as e:
        raise RuntimeError_(f"Could not read the command: {e}.") from None
    if argv[:2] in (["python", "-m"], ["python3", "-m"]) and len(argv) >= 3:
        argv = argv[3:] if argv[2] == entrypoint else argv
    elif argv and argv[0] in (entrypoint, entrypoint.split(".")[-1]):
        argv = argv[1:]
    if len(argv) > MAX_ARGS:
        raise RuntimeError_(f"At most {MAX_ARGS} arguments.")
    if any("\x00" in a for a in argv):
        raise RuntimeError_("The command contains a NUL character.")
    return argv


_SECTION = re.compile(r"^(\S[^:]*):\s*$")
_GROUP = re.compile(r"^( +)(\S+)\s*$")                       # "  entity" or "  {a,b}": the subparser's own line
_CHOICE = re.compile(r"^( +)([A-Za-z0-9_][A-Za-z0-9_.-]*)(?:\s{2,}\S.*)?$")   # "    court     Manage courts."


def help_subcommands(text: str) -> list[str]:
    """Subcommands from argparse help, only names the help itself lists. Two layouts:

    - the choices in braces: "usage: notes [-h] {note,tag} ..." (no metavar);
    - a subparser with a metavar ("entity", "action"): its line inside a section such as "positional arguments:",
      followed by the choices indented deeper, one per line ("    court     Manage courts.").

    A positional argument with a help text of its own is an ordinary argument, not a subcommand group. Only plain
    tokens are accepted; anything else yields no suggestion rather than an invented command."""
    m = re.search(r"\{([A-Za-z0-9_,.-]+)\}", text)
    if m:
        return [t for t in m.group(1).split(",") if SAFE_TOKEN.match(t)]
    found: list[str] = []
    in_section = False
    group_indent: int | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        section = _SECTION.match(line)
        if section:
            in_section = section.group(1).strip().lower() not in ("options", "optional arguments", "usage")
            group_indent = None
            continue
        if not in_section:
            continue
        indent = len(line) - len(line.lstrip(" "))
        if group_indent is not None and indent > group_indent:
            choice = _CHOICE.match(line)
            if choice and SAFE_TOKEN.match(choice.group(2)) and choice.group(2) not in found:
                found.append(choice.group(2))
            continue
        group = _GROUP.match(line)
        group_indent = len(group.group(1)) if group and not group.group(2).startswith("-") else None
    return found


def usage_needs_arguments(text: str, command: str = "") -> bool:
    """Does `<command> --help` show required arguments? Everything in [ ... ] is optional; what remains after the
    program and command words is required (positionals or required options)."""
    m = re.search(r"usage:(.*?)(?:\n\s*\n|\Z)", text, re.S)
    if not m:
        return True
    usage = re.sub(r"\s+", " ", m.group(1)).strip()
    previous = None
    while previous != usage:
        previous, usage = usage, re.sub(r"\[[^\[\]]*\]", "", usage)
    words = [w for w in usage.split() if w]
    known = set(command.split())
    rest = words[1:] if words else []
    return any(w not in known for w in rest)


async def exec2(*args: str, timeout: float) -> tuple[int, str, str, bool]:
    """Like sandbox._exec but keeps stdout and stderr apart. Never a shell."""
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out.decode(errors="replace")[-OUTPUT_LIMIT:], err.decode(errors="replace")[-OUTPUT_LIMIT:], False
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -9, "", "", True


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RuntimeManager:
    def __init__(self, publish=None) -> None:
        self.sessions: dict[str, RuntimeSession] = {}     # key: project directory
        self.locks: dict[str, asyncio.Lock] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        self.publish = publish                            # (project, event) -> None

    # ------------------------------------------------------------------ helpers

    def _key(self, project: Project) -> str:
        return str(project.dir.resolve())

    def _lock(self, project: Project) -> asyncio.Lock:
        return self.locks.setdefault(self._key(project), asyncio.Lock())

    def volume(self, project: Project) -> str:
        return f"wingman-preview-data-{slug(project.id)}-{hashlib.sha256(self._key(project).encode()).hexdigest()[:8]}"

    def _event(self, project: Project, action: str, **detail: Any) -> None:
        event = {"id": uuid.uuid4().hex[:10], "ts": time.time(), "type": "runtime", "action": action, **detail}
        project._append_jsonl("runtime.jsonl", event)
        if self.publish:
            self.publish(project, event)

    def _sources(self, project: Project) -> dict[str, str]:
        writer = CodeWriter(project)
        out = {}
        for p in writer.list_files():
            try:
                out[p] = writer.read(p)
            except UnicodeDecodeError:
                continue
        return out

    def get(self, project: Project, session_id: str) -> RuntimeSession:
        s = self.sessions.get(self._key(project))
        if s is None or s.session_id != session_id:
            raise KeyError(session_id)
        return s

    # ------------------------------------------------------------------ status

    async def availability(self, project: Project) -> dict[str, Any]:
        report = project.read("deploy", DeployReport)
        writer = CodeWriter(project)
        if report is None or report.spec is None:
            return {"available": False, "reason": "Generate the deployment files first: Run & Preview starts the "
                    "application from its Dockerfile."}
        if not writer.resolve("Dockerfile").exists():
            return {"available": False, "reason": "The Dockerfile is missing; regenerate the deployment files."}
        dockerfile = writer.read("Dockerfile")
        if not re.search(r"^USER (?!root\b)\S+", dockerfile, re.M):
            return {"available": False, "reason": "The Dockerfile does not switch to a non-root user. Previews only run "
                    "applications as a non-root user; regenerate or repair the deployment files."}
        if report.spec.kind not in ("cli", "asgi", "wsgi"):
            return {"available": False, "reason": f"Applications of type '{report.spec.kind}' cannot be previewed yet. "
                    "Run them with `docker compose up --build` in the app/ folder."}
        code, _, err, timed_out = await exec2("docker", "version", "--format", "{{.Server.Version}}", timeout=10)
        if code != 0 or timed_out:
            return {"available": False, "reason": "Docker is not running, so the application cannot be started here. "
                    "Start Docker Desktop, or run it yourself: " + "; ".join(report.commands)}
        return {"available": True, "reason": ""}

    def assistant_context(self, project: Project) -> str:
        """The Run & Preview state as plain text for the assistant, when the developer asks a question on that page.

        Deterministic and cheap (no Docker call): the deployment spec, the session, its startup error, the usage lines
        from the program's own help and the last commands with their exit codes and (shortened) output.
        """
        report = project.read("deploy", DeployReport)
        spec = report.spec if report else None
        lines = [f"Application type: {spec.kind if spec else 'unknown'}; entry point: {spec.entrypoint if spec else '-'}",
                 f"Deployment verified: {bool(report and report.verified)} ({report.outcome if report and report.outcome else 'no outcome'})"]
        s = self.sessions.get(self._key(project))
        if s is None:
            lines.append("Preview session: none (the application is not running).")
            return "\n".join(lines)
        outdated = bool(s.content_hash and s.state in ("running", "launching")
                        and s.content_hash != content_hash(self._sources(project)))
        lines.append(f"Preview session: {s.state}{' (OUTDATED: it runs an older code version)' if outdated else ''}; "
                     f"code version v{s.code_version}; stage: {s.stage or '-'}")
        if s.url:
            lines.append(f"Web preview URL: {s.url}")
        if s.error:
            lines.append(f"Error ({s.error_kind or 'unknown'}): {s.error}")
        if s.error_output:
            lines.append("Error output (end):\n" + s.error_output[-1500:])
        usage = [f"{x['command']}: {x['usage']}" if x.get("usage") else x["command"]
                 for x in s.suggestions if x.get("kind") != "help" and x.get("command")]
        if usage:
            lines.append("Commands from the program's help:\n" + "\n".join(f"- {u}" for u in usage[:30]))
        if s.history:
            lines.append("Last commands (newest last):")
            for c in s.history[-6:]:
                lines.append(f"$ {c.line}  -> exit {'timeout' if c.timed_out else c.exit_code}")
                if c.stdout.strip():
                    lines.append("stdout: " + c.stdout.strip()[-800:])
                if c.stderr.strip():
                    lines.append("stderr: " + c.stderr.strip()[-800:])
        return "\n".join(lines)

    async def status(self, project: Project) -> dict[str, Any]:
        await self.sweep(project)
        report = project.read("deploy", DeployReport)
        session = self.sessions.get(self._key(project))
        if session is not None and session.kind in ("asgi", "wsgi") and session.state == "running":
            await self._check_alive(project, session)
        current = content_hash(self._sources(project))
        outdated = bool(session and session.state in ("running", "launching") and session.content_hash
                        and session.content_hash != current)
        avail = await self.availability(project)
        events = project._read_jsonl("runtime.jsonl")[-30:]
        data = session.model_dump(exclude={"history"}) if session else None
        if data is not None:
            data["history"] = [c.model_dump() for c in session.history[-50:]]
        return {**avail, "kind": report.spec.kind if report and report.spec else None,
                "entrypoint": report.spec.entrypoint if report and report.spec else "",
                "deployment": {"verified": bool(report and report.verified), "outcome": report.outcome if report else ""},
                "session": data, "outdated": outdated, "volume": self.volume(project),
                "events": events, "limits": {"memory": "512m", "cpus": "1", "pids": "256",
                                              "idle_minutes": str(IDLE_S // 60), "max_hours": str(MAX_LIFETIME_S // 3600)}}

    async def _check_alive(self, project: Project, s: RuntimeSession) -> None:
        code, out, _, _ = await exec2("docker", "inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", s.container, timeout=10)
        if code != 0 or not out.startswith("true"):
            logs = await self._logs_text(s.container)
            exit_code = int(out.split()[1]) if code == 0 and len(out.split()) > 1 else None
            s.state, s.error_kind, s.exit_code = "failed", "crash", exit_code
            s.error = f"The application stopped unexpectedly (exit {exit_code})." if exit_code is not None else \
                "The application container is gone."
            s.error_output = logs
            await exec2("docker", "rm", "-f", s.container, timeout=20)
            self._event(project, "crashed", session=s.session_id, exit_code=exit_code)

    async def sweep(self, project: Project | None = None) -> None:
        now = time.time()
        for s in list(self.sessions.values()):
            if s.state != "running":
                continue
            idle = now - s.last_activity > IDLE_S
            too_old = now - s.started_at > MAX_LIFETIME_S
            if idle or too_old:
                if s.container:
                    await exec2("docker", "rm", "-f", s.container, timeout=20)
                s.state = "expired"
                s.error = ("Stopped after 30 minutes without activity." if idle else "Stopped after the maximum lifetime of 2 hours.")
                if project is not None and project.id == s.project_id:
                    self._event(project, "expired", session=s.session_id)

    async def cleanup_orphans(self) -> int:
        """Containers left by a previous Wingman process (sessions are in memory). Volumes (demo data) are kept."""
        code, out, _, _ = await exec2("docker", "ps", "-aq", "--filter", f"label={LABEL}", timeout=15)
        ids = out.split() if code == 0 else []
        if ids:
            await exec2("docker", "rm", "-f", *ids, timeout=60)
        return len(ids)

    # ------------------------------------------------------------------ launch

    async def launch(self, project: Project) -> RuntimeSession:
        async with self._lock(project):
            existing = self.sessions.get(self._key(project))
            current = content_hash(self._sources(project))
            if existing and existing.state in ("launching", "running") and existing.content_hash == current:
                return existing                                         # refresh / double click: no duplicate
            if existing and existing.state in ("launching", "running"):
                await self._stop_container(existing)
            avail = await self.availability(project)
            if not avail["available"]:
                raise RuntimeError_(avail["reason"])
            report = project.read("deploy", DeployReport)
            spec = report.spec
            session = RuntimeSession(session_id=uuid.uuid4().hex, project_id=project.id, kind=spec.kind,
                                     entrypoint=spec.entrypoint, content_hash=current,
                                     code_version=project.meta().versions.get("code", 0), started_at=time.time(),
                                     last_activity=time.time(), volume=self.volume(project), data_dir=spec.data_dir,
                                     image=f"wingman-preview-{slug(project.id)}:{current[:12]}", stage="Preparing",
                                     limits={"memory": "512m", "cpus": "1", "pids": "256", "network": (
                                         "none" if spec.kind == "cli" else "bridge, published on 127.0.0.1 only")})
            self.sessions[self._key(project)] = session
            self._event(project, "launch_requested", session=session.session_id, kind=spec.kind,
                        code_version=session.code_version)
            self.tasks[self._key(project)] = asyncio.create_task(self._start(project, session))
            return session

    async def wait(self, project: Project) -> None:
        task = self.tasks.get(self._key(project))
        if task is not None:
            await task

    async def _start(self, project: Project, s: RuntimeSession) -> None:
        try:
            if not await self._ensure_image(project, s):
                return
            if s.kind == "cli":
                await self._start_cli(project, s)
            else:
                await self._start_web(project, s)
        except Exception as e:  # docker vanished mid-launch: say so, never leave "launching"
            s.state, s.error_kind, s.error = "failed", "docker", f"{type(e).__name__}: {e}"
            self._event(project, "failed", session=s.session_id, kind="docker")

    async def _ensure_image(self, project: Project, s: RuntimeSession) -> bool:
        s.stage = "Checking for a built image"
        code, out, _, _ = await exec2("docker", "image", "inspect", "-f", "{{.Id}}", s.image, timeout=15)
        if code == 0:
            s.image_id, s.reused_image = out.strip(), True
            self._event(project, "image_reused", session=s.session_id, image=s.image)
            return True
        s.stage = "Building the image (first launch of this code version)"
        self._event(project, "building", session=s.session_id, image=s.image)
        code, out, err, timed_out = await exec2("docker", "build", "-t", s.image, "--label", f"{LABEL}.project={slug(project.id)}",
                                                str(CodeWriter(project).root), timeout=BUILD_TIMEOUT_S)
        if code != 0:
            s.state, s.error_kind = "failed", "build"
            s.error = "The image did not build." + (" (timed out)" if timed_out else "")
            s.error_output = (err or out)[-4000:]
            self._event(project, "failed", session=s.session_id, kind="build")
            return False
        code, out, _, _ = await exec2("docker", "image", "inspect", "-f", "{{.Id}}", s.image, timeout=15)
        s.image_id = out.strip()
        return True

    def _base(self, s: RuntimeSession, name: str) -> list[str]:
        mount = ["-v", f"{s.volume}:{s.data_dir}"] if s.data_dir else []
        return ["docker", "run", *LIMITS, "--label", LABEL, "--label", f"{LABEL}.session={s.session_id}",
                "--name", name, *mount]

    async def _start_cli(self, project: Project, s: RuntimeSession) -> None:
        s.stage = "Starting the program (--help)"
        name = f"wingman-preview-{s.session_id[:12]}-help"
        code, out, err, timed_out = await exec2(*self._base(s, name), "--rm", "--network", "none", s.image,
                                                "python", "-m", s.entrypoint, "--help", timeout=COMMAND_TIMEOUT_S)
        if code != 0:
            s.state, s.error_kind, s.exit_code = "failed", "startup", code
            s.error = "The program did not start: `--help` " + ("timed out." if timed_out else f"exited with {code}.")
            s.error_output = (err + out)[-4000:]
            self._event(project, "failed", session=s.session_id, kind="startup", exit_code=code)
            return
        s.stage = "Reading the available commands from the program's help"
        s.suggestions = await self._suggestions(s, out)
        s.state, s.stage, s.last_activity = "running", "", time.time()
        self._event(project, "ready", session=s.session_id, kind="cli", image=s.image, reused=s.reused_image)

    async def _suggestions(self, s: RuntimeSession, top_help: str) -> list[dict[str, str]]:
        """Commands the program itself documents (its argparse help). Nothing is invented."""
        out = [{"command": "--help", "label": "Show the program's help", "kind": "help"}]
        subs = help_subcommands(top_help)
        if not subs or not SAFE_TOKEN.match(s.entrypoint.replace(".", "_")):
            return out
        # one container prints the help of every subcommand and of every action below it (values are plain tokens)
        script = ('for a in "$@"; do echo "@@@WINGMAN $a"; python -m "$E" $a --help 2>&1; done')
        name = f"wingman-preview-{s.session_id[:12]}-subs"
        code, text, _, _ = await exec2(*self._base(s, name), "--rm", "--network", "none", "-e", f"E={s.entrypoint}",
                                       "--entrypoint", "sh", s.image, "-c", script, "sh", *subs, timeout=COMMAND_TIMEOUT_S)
        sections = _sections(text)
        pairs = []
        for sub in subs:
            actions = help_subcommands(sections.get(sub, ""))
            out.append({"command": f"{sub} --help", "label": f"Help for '{sub}'", "kind": "help"})
            pairs += [f"{sub} {a}" for a in actions]
        if pairs:
            name = f"wingman-preview-{s.session_id[:12]}-acts"
            code, text, _, _ = await exec2(*self._base(s, name), "--rm", "--network", "none", "-e", f"E={s.entrypoint}",
                                           "--entrypoint", "sh", s.image, "-c", script, "sh", *pairs,
                                           timeout=COMMAND_TIMEOUT_S)
            sections = _sections(text)
            for pair in pairs:
                usage = sections.get(pair, "")
                line = _usage_line(usage)
                # Runnable as is only when the help shows no arguments at all. With options (argparse marks even
                # needed ones as optional) it is a template the developer completes: the help's own placeholders.
                runnable = bool(usage) and not usage_needs_arguments(usage, pair) and not any(m for _, m in _options(line))
                out.append({"command": pair,
                            "label": pair, "kind": "run" if runnable else "template", "usage": line})
        return out

    async def _start_web(self, project: Project, s: RuntimeSession) -> None:
        report = project.read("deploy", DeployReport)
        spec = report.spec
        port = _free_port()
        name = f"wingman-preview-{s.session_id[:12]}"
        s.stage = "Starting the server"
        code, out, err, _ = await exec2(*self._base(s, name), "-d", "-p", f"127.0.0.1:{port}:{spec.port}", s.image,
                                        timeout=60)
        if code != 0:
            s.state, s.error_kind, s.error, s.error_output = "failed", "startup", "The container did not start.", (err or out)[-4000:]
            self._event(project, "failed", session=s.session_id, kind="startup")
            return
        s.container, s.host_port = name, port
        s.stage = f"Waiting for the application to answer on {spec.health_path or '/'}"
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + READY_TIMEOUT_S
        last = "no answer"
        while time.monotonic() < deadline:
            code, state, _, _ = await exec2("docker", "inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", name, timeout=10)
            if code == 0 and state.startswith("false"):
                s.exit_code = int(state.split()[1]) if len(state.split()) > 1 else None
                last = f"the container exited ({s.exit_code})"
                break
            try:
                status = await asyncio.to_thread(_http_status, url + (spec.health_path or "/"))
                if status < 500:
                    s.url, s.state, s.stage, s.last_activity = url + "/", "running", "", time.time()
                    self._event(project, "ready", session=s.session_id, kind=s.kind, port=port, image=s.image,
                                reused=s.reused_image)
                    return
                last = f"HTTP {status}"
            except Exception as e:  # not up yet
                last = type(e).__name__
            await asyncio.sleep(0.7)
        s.state, s.error_kind = "failed", "startup" if s.exit_code is not None else "readiness"
        s.error = (f"The application exited during startup (exit {s.exit_code})." if s.exit_code is not None else
                   f"The application did not answer within {READY_TIMEOUT_S} s ({last}).")
        s.error_output = await self._logs_text(name)
        await exec2("docker", "rm", "-f", name, timeout=20)
        s.container = ""
        self._event(project, "failed", session=s.session_id, kind=s.error_kind, exit_code=s.exit_code)

    # ------------------------------------------------------------------ CLI commands

    async def run_command(self, project: Project, session_id: str, line: str) -> CommandRun:
        s = self.get(project, session_id)
        if s.kind != "cli":
            raise RuntimeError_("This application is a web service; use its page instead of commands.")
        if s.state != "running":
            raise RuntimeError_(f"The application is not running ({s.state}). Launch it first.")
        argv = parse_command(line, s.entrypoint)
        run = CommandRun(id=uuid.uuid4().hex[:10], line=line, argv=argv, ts=time.time())
        async with self._lock(project):
            started = time.monotonic()
            name = f"wingman-preview-{s.session_id[:12]}-{run.id}"
            code, out, err, timed_out = await exec2(*self._base(s, name), "--rm", "--network", "none", s.image,
                                                    "python", "-m", s.entrypoint, *argv, timeout=COMMAND_TIMEOUT_S)
            if timed_out:
                await exec2("docker", "rm", "-f", name, timeout=20)
        run.exit_code, run.stdout, run.stderr, run.timed_out = (None if timed_out else code), out, err, timed_out
        run.duration = round(time.monotonic() - started, 2)
        s.history = (s.history + [run])[-HISTORY:]
        s.last_activity = time.time()
        # the event records the outcome, not the arguments (they may contain personal data)
        self._event(project, "command", session=s.session_id, exit_code=run.exit_code, timed_out=timed_out,
                    args=len(argv))
        return run

    # ------------------------------------------------------------------ stop / restart / reset / logs

    async def _stop_container(self, s: RuntimeSession) -> None:
        if s.container:
            await exec2("docker", "rm", "-f", s.container, timeout=30)
            s.container = ""

    async def stop(self, project: Project, session_id: str) -> RuntimeSession:
        s = self.get(project, session_id)
        async with self._lock(project):
            if s.state in ("stopped", "failed", "expired"):
                return s                                            # idempotent
            task = self.tasks.get(self._key(project))
            if task is not None and not task.done():
                task.cancel()
            s.state = "stopping"
            await self._stop_container(s)
            s.state, s.stage, s.url = "stopped", "", ""
            self._event(project, "stopped", session=s.session_id)
            return s

    async def restart(self, project: Project, session_id: str) -> RuntimeSession:
        await self.stop(project, session_id)
        return await self.launch(project)

    async def reset_data(self, project: Project) -> dict[str, Any]:
        s = self.sessions.get(self._key(project))
        if s is not None and s.state in ("launching", "running"):
            await self.stop(project, s.session_id)
        volume = self.volume(project)
        code, _, err, _ = await exec2("docker", "volume", "rm", "-f", volume, timeout=30)
        if code != 0:
            raise RuntimeError_(f"Could not remove the preview data: {err.strip()[:300]}")
        self._event(project, "reset", volume=volume)
        return {"removed": volume}

    async def logs(self, project: Project, session_id: str) -> dict[str, Any]:
        s = self.get(project, session_id)
        if s.kind == "cli":
            return {"kind": "cli", "commands": [c.model_dump() for c in s.history[-HISTORY:]]}
        if not s.container:
            return {"kind": s.kind, "stdout": "", "stderr": s.error_output, "note": "The server is not running."}
        code, out, err, _ = await exec2("docker", "logs", "--tail", "300", "--timestamps", s.container, timeout=15)
        return {"kind": s.kind, "stdout": out, "stderr": err}

    async def _logs_text(self, container: str) -> str:
        code, out, err, _ = await exec2("docker", "logs", "--tail", "60", container, timeout=15)
        return (out + err)[-4000:] if code == 0 else ""

    def touch(self, project: Project) -> None:
        s = self.sessions.get(self._key(project))
        if s is not None:
            s.last_activity = time.time()


def _sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in text.split("@@@WINGMAN ")[1:]:
        head, _, body = part.partition("\n")
        out[head.strip()] = body
    return out


def _usage_line(text: str) -> str:
    m = re.search(r"usage:(.*?)(?:\n\s*\n|\Z)", text, re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip()[:200] if m else ""


def _options(usage: str) -> list[tuple[str, str]]:
    """(--option, METAVAR) pairs from a usage line, -h/--help left out."""
    return [(o, m) for o, m in re.findall(r"\[?(--[A-Za-z0-9][A-Za-z0-9-]*)(?:[ =]([^\s\[\]{}|-][^\s\[\]{}|]*))?\]?", usage)
            if o not in ("--help",)]


def _template(command: str, usage: str) -> str:
    """The command with every option and the help's own placeholder, e.g. `court add --name NAME`."""
    parts = [command]
    for option, metavar in _options(usage):
        parts.append(f"{option} {metavar}" if metavar else option)
    return " ".join(parts)


def _http_status(url: str) -> int:
    try:
        return urllib.request.urlopen(url, timeout=2).status
    except urllib.error.HTTPError as e:   # an answer (4xx) means the server is up
        return e.code
