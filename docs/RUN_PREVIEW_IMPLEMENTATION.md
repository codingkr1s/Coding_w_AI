# Run & Preview: implementation

Run the real generated application in its own workspace, **Run & Preview** (`#/p/<project>/preview`), directly below
P6 Deployment in the sidebar: command-line tools through a command runner, web services as a live page. No AI call is involved at any point. Security model: `RUN_PREVIEW_SECURITY.md`. Evidence:
`RUN_PREVIEW_VALIDATION.md`.

## Audit (what existed, what is reused)

| Existing | Reused for |
|---|---|
| `tools/deploy.py`: rendered Dockerfile (non-root `USER app`, data volume), `docker build`, CLI smoke and HTTP health checks, resource limits | The same image recipe and the same limits; readiness check for web services |
| `tools/sandbox._exec`: subprocess without a shell | Every Docker call (a variant keeps stdout and stderr apart) |
| `DeploymentSpec` (`kind` cli/asgi, entrypoint, port, health path, data dir) | The application type and how to start it; nothing is guessed from the project name |
| `tools/evidence.raw_hashes`, `deploy_status` | The identity of the code a session runs; outdated detection |
| Deployment diagnosis and repair (`tools/deploy_diagnosis.py`) | A failed launch points to "Run deployment checks", which diagnoses and proposes the repair (no second repair system) |
| Event bus / SSE | Runtime events (`type: "runtime"`), separate from model activity |

Nothing like a runtime or preview existed.

## Architecture

- `wingman/runtime.py`: `RuntimeManager`, which owns sessions, Docker calls, cleanup and versioning. It is created once per app.
- `wingman/api_runtime.py`: the HTTP contract, registered from `api.py`, plus an Origin guard for state-changing requests.
- `frontend/src/components/RunPreviewView.tsx`: the Run & Preview page, the one implementation of launch, stop, restart, reset, the command console (CLI), the embedded page (web), logs, session details and runtime activity. The pure helpers live in `lib/runtime.ts`, with tests.
- `frontend/src/lib/useRuntime.ts`: the runtime status of the open project, held by the workspace (`RuntimeContext`). The sidebar, P6 and the page read the same status, so leaving the page neither stops the session nor starts a second one.

## Workspace, navigation and P6

- **Route.** `#/p/<project>/preview`, in the existing hash router (`useHashRoute`): direct links, refresh, back and forward and project switching work like every other view.
- **Not a phase.** The seven phases are unchanged. Run & Preview is a sidebar entry right below P6 Deployment, with a play icon and no phase code or approval.
  - The entry is neutral while no session exists.
  - It shows a small mark only for a session that is launching, running, outdated or failed (`railIndicator`).
  - The mark is the preview session's state, never P6's approval status.
- **P6.** It is back to deployment: files, checks, build, startup verification, diagnosis, repair and approval. The embedded console is gone. A "Run & Preview" card links to the workspace (`deployPreviewLink`):
  - prominent once the deployment is verified;
  - after a failure, it says to resolve the failure in P6 first;
  - when stale, it asks to verify again.

  The link never bypasses a check.
- **Session across navigation.** The backend owns the session and its command history (the last 50 commands).
  - The status is reloaded on every runtime event from the event stream. It is polled every second while launching, and every 15 s while running, to notice a crash or an idle expiry.
  - Returning to the page shows the same session and output.
  - Polling never keeps a session alive: only an open web preview reports activity, once a minute while visible.
- **Assistant.** On the page, the assistant shows "Run & Preview" with page-specific suggestions. Opening the page or the assistant makes no AI call.
  - A question sent from the page carries `context: {view: "preview"}`. The backend then adds a deterministic summary of the runtime state (`RuntimeManager.assistant_context`): the type, the session, the startup error, the usage lines from the help, and the last six commands with exit codes and shortened output.
  - Questions are answered by DevOps (`devops.explain`). Changes and approvals keep their normal path.
  - Runtime output goes to the model only with such a question, and it is never copied into the conversation.

Session states are `launching`, `running`, `stopping`, `stopped`, `failed` and `expired`. Two further states are derived:
- `outdated`: the code changed since the launch;
- `unavailable`: no Docker, no deployment files, or the Dockerfile runs as root.

### Application types

- **CLI** (`kind: cli`).
  - **Launch.** The launch builds or reuses the image and verifies that the program starts (`--help`, or else the smoke command). It then derives command suggestions from the program's own argparse help output.
  - **Commands.** Each command is a **separate invocation** (`docker run --rm … python -m <entry> <args>`). Arguments come from `shlex.split` into an argument array, never through a shell. All invocations of a project share a named preview volume at the data directory, so data persists between commands.
  - **No REPL.** Interactive terminal programs (PTY) are not supported. Wingman does not pretend they are.
- **Web** (`kind: asgi`).
  - **Start and readiness.** One long-running container, published on `127.0.0.1` only. Wingman waits for real readiness: the health path returns a status below 500, and the container is still running.
  - **Embedding.** The page is embedded from its own origin `http://127.0.0.1:<port>/`. It is a different origin from Wingman, so the application's scripts cannot read Wingman's page or storage. Wingman's state-changing API refuses foreign origins. "Open in new tab" uses the same URL.
  - **No proxy.** There is no general proxy, so the route cannot reach arbitrary URLs.
- **Other runtimes** are reported as not supported, with the external `docker compose up --build` instructions.

### Identity and versioning

- **What a session records:**
  - the content hash of all application files at launch;
  - the code version;
  - the image tag (`wingman-preview-<project>:<hash12>`) and the image id.
- **Image reuse.** An image with that tag is reused, so the same content is never rebuilt.
- **Outdated sessions.** If the files change, the session is `outdated`. The UI offers "Rebuild and relaunch", and the old runtime is never labelled current.
- **No effect on evidence.** Launching, commands and reset write no artefact. Versions, test evidence and deployment evidence are untouched.

### Lifecycle and cleanup

- **Concurrency.** There is one session per project, guarded by a per-project lock. A repeated launch returns the running session, for example after a browser refresh.
- **Stop.** Stopping is idempotent.
- **Timeouts.** A session that is idle for 30 minutes is stopped and marked `expired`. The maximum lifetime is 2 hours. A background sweep checks every 60 s.
- **Orphans.** On start, Wingman removes containers labelled `wingman.preview` that a previous process left behind. Preview volumes are kept, so demo data survives a restart.
- **Crashes.** A web container that exits is detected on the next status call. The session becomes `failed`, with the exit code and the logs.

### Data

- **Volume.** The preview volume is `wingman-preview-data-<project>-<dir hash>`, one per project directory. Two copies of a project, or two projects, never share data.
- **Reset.** "Reset preview data" removes only that volume. It needs confirmation and stops the runtime first. Source, requirements, design, tests and history are untouched.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{id}/runtime` | availability, session, outdated flag, suggestions, recent runtime events (no AI call) |
| POST | `/api/projects/{id}/runtime/launch` | start (returns at once; the state goes from launching to running or failed) |
| POST | `/api/projects/{id}/runtime/{sid}/command` | CLI: `{line}` → `{argv, exit_code, stdout, stderr, duration, timed_out}` |
| POST | `/api/projects/{id}/runtime/{sid}/stop` | idempotent |
| POST | `/api/projects/{id}/runtime/{sid}/restart` | stop and launch again (same data) |
| GET | `/api/projects/{id}/runtime/{sid}/logs` | web: recent stdout and stderr; CLI: command history |
| POST | `/api/projects/{id}/runtime/reset` | `{confirm: true}`: delete the preview volume |

A session id that does not belong to the project in the path returns 404.

## Testing strategy

- **Unit tests:** argument parsing, help parsing, identity, the state machine and the guards.
- **Docker integration tests on fixtures:**
  - a SQLite CLI;
  - a minimal ASGI web app with a static asset and a form;
  - an application that fails at startup.
- **Real end-to-end check:** the browser drives the real P6 UI on a copy of the Sports Booking Manager and on the web fixture.

Also `POST /api/projects/{id}/runtime/{sid}/touch` (the open web preview reports activity, so it does not expire while in use).

### Suggestions

Suggestions are read from the program's own argparse help:
- **Directly runnable:** commands whose help shows no arguments and no options with values, for example `court list`.
- **Template:** commands with value options, for example `court add`. A click inserts the command name and shows the help's real usage line. Argparse marks needed options as optional, so Wingman never guesses values.

## Known limitations

- **No interactive programs.** There is no PTY or REPL support. A program that reads from stdin gets no input and ends.
- **Supported web runtimes.** Only what the deployment spec supports: ASGI through uvicorn. React/Vite builds and multi-service Compose projects show the external `docker compose up --build` instructions instead.
- **Outbound network.** Web previews can reach the internet outbound (default bridge). CLI commands cannot (`--network none`).
- **Sessions live in memory.**
  - After a Wingman restart, containers are cleaned up and the preview shows "Not running".
  - The demo data in the volume survives, but the on-screen command history does not.
- **Single user.** Wingman has no accounts; access control is "whoever can reach Wingman on 127.0.0.1".
- **Manual use is not evidence.** Using a preview is never recorded as test or deployment evidence.
