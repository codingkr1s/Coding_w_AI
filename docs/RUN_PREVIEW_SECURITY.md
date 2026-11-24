# Run & Preview: security model

Generated applications are untrusted code. Run & Preview executes them only inside Docker containers, as a non-root user, with resource limits, and without access to Wingman's secrets, the host's files or the Docker socket.

Each claim below is tested in `backend/tests/test_runtime.py`, which runs real Docker, or in `frontend/scripts/run-preview-check.mjs`, which uses a real browser.

## Containers

| Protection | How | Tested |
|---|---|---|
| Non-root | The image's own `USER app` (uid 10001). A launch is refused if the Dockerfile has no non-root `USER`. | `docker inspect` shows `Config.User == app`, and `availability()` refuses a root Dockerfile. |
| No capabilities, no privilege escalation | `--cap-drop ALL --security-opt no-new-privileges`; never `--privileged` | Inspected: `CapDrop` contains `ALL`, `Privileged` is false. |
| Resources | `--memory 512m --cpus 1 --pids-limit 256`; 60 s per CLI command; 600 s per image build; 60 s web readiness | Inspected: `Memory` is 536870912, `PidsLimit` is 256. |
| No host access | No bind mount at all: the only mount is a named Docker volume for the data directory. No `docker.sock`. | Inspected `Mounts`. |
| No secrets | The container gets no environment from Wingman (no `-e` apart from the help helper's entry name). API keys stay in the backend process. | `env` inside the container contains no `API_KEY` and no `OPENROUTER`. |
| Network: CLI | `--network none` for every command | by construction (the argument is always passed) |
| Network: web | Default bridge. The port is published on `127.0.0.1` only, never on all interfaces. | Inspected `PortBindings.HostIp == 127.0.0.1`. |
| Cleanup | CLI commands run with `--rm`. A web container is removed on stop, crash, failed readiness, idle timeout (30 min) and maximum lifetime (2 h). Labelled orphans are removed when Wingman starts. | crash, expiry and orphan tests; check after stop that the container is gone |

**Known gap:** a web container on the default bridge can reach the internet outbound. Preventing this would need an internal network with a published port, which Docker Desktop does not route to the host. This is documented as a limitation.

## Command execution (CLI)

- **Argument array, never a shell string.** User input is split with `shlex.split` into an argument array and passed to `docker run … python -m <entry> <args…>`.
  - There is no shell on the host or in the container.
  - `; rm -rf /`, `$HOME` and `&&` reach the application as literal text. Tested: a note with the text `Court 1; rm -rf /` was stored verbatim.
- **Input limits.** Input is limited to 2000 characters and 64 arguments, and NUL characters are refused.
- **The help-reading helper.** It is the only use of `sh`, and it runs *inside* the container. Its values come from the program's own help and are accepted only if they match `^[A-Za-z0-9_][A-Za-z0-9_.-]*$`. A help output containing `$(...)` yields no suggestions at all.
- **Interactive programs.** They are not run: there is no PTY and no shell is offered.

## Web preview isolation

- **Own origin.** The application is embedded from its own origin, `http://127.0.0.1:<port>/`, which is different from Wingman's origin. Its scripts cannot read Wingman's page or storage. Tested in the browser: `window.parent.document` throws.
- **Origin guard.** `api_runtime.origin_guard` refuses every POST, PUT, PATCH or DELETE request to `/api/…` whose `Origin` is not Wingman itself, or a configured development origin (Vite on 5173, `WINGMAN_ALLOWED_ORIGINS`).
  - A forged request from inside the previewed page is refused. In the browser, the `fetch` was blocked before it reached the server.
  - In the API test, the guard returns 403.
- **Cookies.** Wingman sets none, so no session is shared through cookies (cookies are not isolated by port).
- **iframe sandbox.** The iframe runs with `sandbox="allow-scripts allow-forms allow-same-origin allow-popups"` and `referrerPolicy="no-referrer"`. `allow-same-origin` refers to the application's *own* origin, which apps need for their own storage. It is safe because that origin differs from Wingman's.
- **No proxy.** There is no generic proxy, so there is no path for server-side request forgery. The only URL used is the port Wingman itself published for that session.

## Sessions and data

- **One session per project.** Sessions are guarded by a per-project lock, so concurrent launches return the same session. Commands, stop and logs require the session id **within its project's URL**; any other id returns 404. Tested: a guessed id fails.
- **Separate data volumes.** Each project directory has its own volume, `wingman-preview-data-<project>-<sha(dir)[:8]>`. Two projects, or two copies of the same project, never share data. Tested: data added in one project is not visible in the other.
- **Reset.** It needs `{confirm: true}` (otherwise 422) and a confirmation dialog in the UI. It removes only that volume. The project folder is never used as the database: no `*.db` appears in `app/`.
- **Logging.** Runtime events record the outcome (exit code, number of arguments), **not** the command text, because it may contain personal data. Tested: the stored events contain no argument. The command history is kept only in memory, for the running session.

## The dedicated workspace (`#/p/<id>/preview`)

Moving Run & Preview out of P6 changed only the frontend: the same endpoints, guards, limits and isolation apply.

- **No new host access, no new endpoint.** The only backend additions are an optional chat context `view: "preview"` (a literal; anything else is refused with 422) and a read-only text summary of the session for the assistant.
- **No second session.** The status lives at workspace level and the backend lock keeps one session per project. Tested: navigating away and back, browser back and forward, refresh and project switching keep the same session id and one container.
- **No hidden keep-alive.** Status polling does not count as activity. Only an open web preview reports activity, so a forgotten session still expires after 30 minutes.
- **The assistant.** Runtime output reaches the model only when the developer sends a question from the page. It is never copied into the chat history. Opening the page makes no AI call (tested).

## Not protected / out of scope

- **Single-user only.** Wingman has no user accounts. Run & Preview inherits that: anyone who can reach Wingman on this machine can operate it, and Wingman binds to `127.0.0.1`.
- **Outbound internet for web previews.** See the known gap above.
- **Image builds.** They run `pip install` with network access, like the existing deployment check.
