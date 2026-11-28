"""P6: deterministic diagnosis of a failed deployment check, and targeted repairs of the deployment files.

Evidence first: the check output (exit code, traceback) and a runtime probe of the built image (user, working
directory, ownership and writability of the working directory and the data directory). A cause is only "confirmed"
when the probe shows it; otherwise it is "likely" or "unclear". No AI call: these are common, recognisable Docker
problems, and the repairs are small edits to files Wingman generated. Nothing is written without approval.
"""

from __future__ import annotations

import difflib
import re
from typing import Literal

from pydantic import BaseModel

from ..models.code import DeployCheck, DeploymentSpec

PROBE_SCRIPT = ('echo "user=$(id -u):$(id -un)"; echo "cwd=$(pwd)"; '
                'for d in "$(pwd)" "$WINGMAN_DATA"; do [ -z "$d" ] && continue; '
                'if [ -d "$d" ]; then o=$(stat -c %U "$d"); if touch "$d/.wingman-probe" 2>/dev/null; '
                'then rm -f "$d/.wingman-probe"; w=yes; else w=no; fi; echo "dir=$d owner=$o writable=$w"; '
                'else echo "dir=$d missing"; fi; done')


class RuntimeProbe(BaseModel):
    user: str = ""
    cwd: str = ""
    dirs: dict[str, dict[str, str]] = {}     # path -> {"owner": ..., "writable": "yes"|"no"|"missing"}
    raw: str = ""


class DeployRepair(BaseModel):
    id: str
    title: str
    why: str
    files: dict[str, str] = {}               # path -> complete new content
    diffs: dict[str, str] = {}
    ai_needed: bool = False
    tests_rerun: bool = False                # the repair changes only deployment files: test evidence stays valid
    spec_kind: str = ""                      # the corrected runtime type recorded in the deployment spec on apply
    verification: list[str] = []             # what is checked after applying


class DeployDiagnosis(BaseModel):
    stage: Literal["build", "startup", "smoke", "persistence", "static", "unknown"]
    outcome: str                             # one line: "Image built. Application startup failed."
    cause: str                               # machine key, e.g. "workdir_not_writable"
    title: str
    explanation: str
    confidence: Literal["confirmed", "likely", "possible", "unclear"]
    evidence: list[str] = []
    probe: RuntimeProbe | None = None
    repair: DeployRepair | None = None
    next_step: str = ""


def parse_probe(text: str) -> RuntimeProbe:
    probe = RuntimeProbe(raw=text[-1500:])
    for line in text.splitlines():
        if line.startswith("user="):
            probe.user = line[5:].strip()
        elif line.startswith("cwd="):
            probe.cwd = line[4:].strip()
        elif line.startswith("dir="):
            m = re.match(r"dir=(\S+) (?:owner=(\S+) writable=(\S+)|missing)", line)
            if m:
                probe.dirs[m.group(1)] = ({"owner": m.group(2), "writable": m.group(3)} if m.group(2)
                                          else {"owner": "", "writable": "missing"})
    return probe


def outcome_line(checks: list[DeployCheck]) -> str:
    by = {c.name: c for c in checks}
    build, start = by.get("docker build"), by.get("container starts and answers")
    if build is None:
        failed = [c.name for c in checks if c.status == "failed"]
        return "Static checks failed: " + ", ".join(failed) + "." if failed else "Files ready; not built yet."
    if build.status == "unavailable":
        return "Docker is not available; nothing was built."
    if build.status == "failed":
        return "The image did not build."
    if start is None or start.status in ("skipped", "unavailable"):
        return "Image built; the container was not started."
    if start.status == "failed":
        return "Image built. Application startup failed."
    rest = [c for c in checks if c.name not in ("docker build", "container starts and answers") and c.status == "failed"]
    if rest:
        return "Image built and the application started, but: " + "; ".join(c.name for c in rest) + "."
    return "Image built, the application started and answered."


_DB_OPEN = re.compile(r"unable to open database file|PermissionError: \[Errno 13\]|Read-only file system|"
                      r"attempt to write a readonly database", re.I)


def diagnose(spec: DeploymentSpec, checks: list[DeployCheck], files: dict[str, str],
             probe: RuntimeProbe | None) -> DeployDiagnosis | None:
    """Explain the first failed check. Returns None when nothing failed."""
    by = {c.name: c for c in checks}
    outcome = outcome_line(checks)
    build, start = by.get("docker build"), by.get("container starts and answers")
    if build is not None and build.status == "failed":
        missing = re.search(r"No matching distribution found for (\S+)|Could not find a version that satisfies the "
                            r"requirement (\S+)", build.detail)
        if missing:
            name = missing.group(1) or missing.group(2)
            return DeployDiagnosis(stage="build", outcome=outcome, cause="requirement_not_installable", confidence="confirmed",
                                   title=f"requirements.txt names a package pip cannot install ({name})",
                                   explanation="The image build stops while installing requirements.txt.",
                                   evidence=[build.detail[-400:]], next_step="Correct the name or version in requirements.txt "
                                   "(Code tab), then build again.")
        return DeployDiagnosis(stage="build", outcome=outcome, cause="build_failed", confidence="unclear",
                               title="The image build failed", explanation="Wingman has no deterministic explanation for "
                               "this build error. The last lines of the build output are below.", evidence=[build.detail[-600:]],
                               next_step="Inspect the Dockerfile and the build output.")
    mismatch = _server_mismatch(spec, checks, files, outcome)
    if mismatch is not None:
        return mismatch
    if start is not None and start.status == "failed":
        detail = start.detail
        if _DB_OPEN.search(detail):
            return _diagnose_write_failure(spec, outcome, detail, files, probe)
        module = re.search(r"ModuleNotFoundError: No module named '([^']+)'", detail)
        if module:
            return DeployDiagnosis(stage="startup", outcome=outcome, cause="module_missing", confidence="confirmed",
                                   title=f"The application imports '{module.group(1)}', which the image does not contain",
                                   explanation="The module is neither part of the code nor installed from requirements.txt.",
                                   evidence=[_tail(detail)], next_step="Declare the distribution in requirements.txt, or fix "
                                   "the import, then build again.")
        if spec.kind == "cli" and re.search(r"usage:|error: (unrecognized|invalid|the following arguments)", detail):
            return DeployDiagnosis(stage="smoke", outcome=outcome, cause="smoke_command_rejected", confidence="likely",
                                   title=f"The smoke command '{spec.smoke_command}' is not accepted by the CLI",
                                   explanation="The program started but rejected the command line used for the check.",
                                   evidence=[_tail(detail)], next_step="Regenerate the deployment files, or correct the smoke "
                                   "command.")
        return DeployDiagnosis(stage="startup", outcome=outcome, cause="startup_failed", confidence="unclear",
                               title="The application failed at startup", explanation="No known pattern matched. The "
                               "application's own output is below.", evidence=[_tail(detail)],
                               next_step="Inspect the traceback; a code defect is fixed in the Code tab or the Change Studio.")
    failed = [c for c in checks if c.status == "failed"]
    if not failed:
        return None
    first = failed[0]
    stage = "persistence" if "persist" in first.name else "smoke" if "argument" in first.name else "static"
    return DeployDiagnosis(stage=stage, outcome=outcome, cause="check_failed", confidence="likely" if stage != "static" else "confirmed",
                           title=f"Check failed: {first.name}", explanation=first.detail or "See the check output.",
                           evidence=[first.detail[-400:]] if first.detail else [], next_step="Inspect the deployment files.")


def _server_mismatch(spec: DeploymentSpec, checks: list[DeployCheck], files: dict[str, str],
                     outcome: str) -> DeployDiagnosis | None:
    """The server speaks another interface than the application (a WSGI app under uvicorn, an ASGI app under
    gunicorn). Evidence: the startup traceback and/or the static check of the application object."""
    from .deploy import SERVER_CHECK, SERVER_PACKAGE, server_command
    from .web_runtime import ASGI_UNDER_WSGI, WSGI_UNDER_ASGI
    if spec.kind not in ("asgi", "wsgi"):
        return None
    by = {c.name: c for c in checks}
    start, static = by.get("container starts and answers"), by.get(SERVER_CHECK)
    start_detail = start.detail if start is not None and start.status == "failed" else ""
    evidence, target = [], None
    if spec.kind == "asgi" and WSGI_UNDER_ASGI.search(start_detail):
        target = "wsgi"
        evidence.append(_tail(start_detail))
    elif spec.kind == "wsgi" and ASGI_UNDER_WSGI.search(start_detail):
        target = "asgi"
        evidence.append(_tail(start_detail))
    if static is not None and static.status == "failed":
        target = target or ("wsgi" if spec.kind == "asgi" else "asgi")
        evidence.append(static.detail)
    if target is None:
        return None
    fixed = spec.model_copy(update={"kind": target})
    current = SERVER_PACKAGE[spec.kind]

    def edit(dockerfile: str) -> str:
        out = re.sub(rf"^(RUN pip install [^\n]*?) {current}\b", rf"\1 {SERVER_PACKAGE[target]}", dockerfile, flags=re.M)
        return re.sub(r"^CMD .*$", f"CMD {server_command(fixed)}", out, flags=re.M)

    repair = _repair(files, f"server-{target}", f"Serve the application with {SERVER_PACKAGE[target]} ({target.upper()})",
                     f"The application object is a {target.upper()} application, but the image starts it with "
                     f"{current} ({spec.kind.upper()}). The Dockerfile installs and runs {SERVER_PACKAGE[target]} "
                     "instead; the code is not changed.", edit)
    if repair is not None:
        repair.spec_kind = target
        repair.verification = ["rebuild the image", f"start it with {SERVER_PACKAGE[target]}",
                               "the health route answers with HTTP 200"]
    confirmed = bool(start_detail) and (WSGI_UNDER_ASGI.search(start_detail) or ASGI_UNDER_WSGI.search(start_detail))
    return DeployDiagnosis(stage="startup" if start_detail else "static", outcome=outcome, cause="server_mismatch",
                           confidence="confirmed" if confirmed else "likely",
                           title=f"A {target.upper()} application is started with a {spec.kind.upper()} server",
                           explanation=f"The deployment runs {current}, which speaks {spec.kind.upper()}; the application "
                                       f"object speaks {target.upper()}, so the server cannot call it.",
                           evidence=evidence, repair=repair,
                           next_step=f"Apply the repair: the image installs and starts {SERVER_PACKAGE[target]}.")


def _diagnose_write_failure(spec: DeploymentSpec, outcome: str, detail: str, files: dict[str, str],
                            probe: RuntimeProbe | None) -> DeployDiagnosis:
    evidence = [_tail(detail)]
    data = spec.data_dir
    cwd_state = probe.dirs.get(probe.cwd) if probe and probe.cwd else None
    data_state = probe.dirs.get(data) if probe and data else None
    if probe:
        evidence.append(f"Runtime user {probe.user}, working directory {probe.cwd}"
                        + (f" (owner {cwd_state['owner']}, writable: {cwd_state['writable']})" if cwd_state else ""))
        if data_state:
            evidence.append(f"Data directory {data}: owner {data_state['owner']}, writable: {data_state['writable']}")
    dockerfile = files.get("Dockerfile", "")
    if data and data_state and data_state["writable"] == "no":
        repair = _repair(files, "chown_data_dir", f"Make {data} writable for the application user",
                         f"{data} exists but belongs to {data_state['owner']}; the non-root user cannot write the database.",
                         lambda d: _ensure_chown(d, data))
        return DeployDiagnosis(stage="startup", outcome=outcome, cause="data_dir_not_writable", confidence="confirmed",
                               title=f"The data directory {data} is not writable by the application user",
                               explanation="SQLite cannot create its file because the runtime user does not own the data "
                                           "directory.", evidence=evidence, probe=probe, repair=repair,
                               next_step="Review and apply the repair; Wingman then rebuilds and verifies again.")
    if data and cwd_state and cwd_state["writable"] == "no" and (data_state is None or data_state["writable"] == "yes") \
            and probe.cwd != data:
        repair = _repair(files, "run_in_data_dir", f"Run the application with its working directory in {data}",
                         f"The application creates its database relative to the working directory ({probe.cwd}), which "
                         f"belongs to root. {data} is the writable, persistent volume. Running in {data} (with the code "
                         "still importable from /srv/app) puts the database there, keeps the non-root user, and makes it "
                         "survive container restarts.", lambda d: _run_in_data_dir(d, data))
        return DeployDiagnosis(stage="startup", outcome=outcome, cause="workdir_not_writable", confidence="confirmed",
                               title=f"The database is written to {probe.cwd}, which the application user cannot write",
                               explanation=f"The application opens a relative database path, so SQLite tries to create it in "
                                           f"the working directory {probe.cwd} (owner {cwd_state['owner']}). The runtime user "
                                           f"{probe.user} is not root (correct), and the writable data volume {data} is not used.",
                               evidence=evidence, probe=probe, repair=repair,
                               next_step="Review and apply the repair; Wingman then rebuilds and verifies again.")
    if not data:
        return DeployDiagnosis(stage="startup", outcome=outcome, cause="no_data_dir", confidence="likely",
                               title="The application writes a file, but the deployment declares no data directory",
                               explanation="Without a writable volume the non-root user cannot create the database, and data "
                                           "would not persist.", evidence=evidence, probe=probe,
                               next_step="Regenerate the deployment files so that a data directory is declared.")
    return DeployDiagnosis(stage="startup", outcome=outcome, cause="write_failed", confidence="possible",
                           title="The application could not open or create a file",
                           explanation="The traceback shows a file could not be opened for writing. The runtime probe did not "
                                       "show a permission problem in the working or data directory, so the path the "
                                       "application uses is the likely cause (for example a directory that does not exist).",
                           evidence=evidence + ([dockerfile[-300:]] if dockerfile else []), probe=probe,
                           next_step="Check which path the application opens (Code tab) and where the volume is mounted.")


def _repair(files: dict[str, str], rid: str, title: str, why: str, edit) -> DeployRepair | None:
    old = files.get("Dockerfile")
    if old is None:
        return None
    new = edit(old)
    if new == old:
        return None
    diff = "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        fromfile="a/Dockerfile", tofile="b/Dockerfile"))
    return DeployRepair(id=rid, title=title, why=why, files={"Dockerfile": new}, diffs={"Dockerfile": diff},
                        verification=["rebuild the image", "run the smoke command in a fresh container",
                                      "check that the data directory is written and survives a second container run",
                                      "check that invalid arguments are rejected without a traceback"])


def _run_in_data_dir(dockerfile: str, data: str) -> str:
    if re.search(rf"^WORKDIR {re.escape(data)}\s*$", dockerfile, re.M):
        return dockerfile
    lines = dockerfile.splitlines(keepends=True)
    insert = f"ENV PYTHONPATH=/srv/app\nWORKDIR {data}\n"
    for i, line in enumerate(lines):
        if line.startswith("USER "):
            return "".join(lines[:i]) + insert + "".join(lines[i:])
    return dockerfile


def _ensure_chown(dockerfile: str, data: str) -> str:
    if f"chown app {data}" in dockerfile:
        return dockerfile.replace(f"chown app {data}", f"chown -R app {data}")
    return dockerfile.replace("RUN useradd --system --uid 10001 app",
                              f"RUN useradd --system --uid 10001 app && mkdir -p {data} && chown -R app {data}", 1)


def _tail(text: str, n: int = 600) -> str:
    text = text.strip()
    m = text.rfind("Traceback")
    return (text[m:] if m != -1 else text)[-n:]
