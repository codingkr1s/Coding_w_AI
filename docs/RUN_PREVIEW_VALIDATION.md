# Run & Preview: validation

All runs on 24 Nov 2026. **No real LLM call was made**: the runtime never touches the model router, and every server
run was in mock mode.

## Automated tests

| Suite | Result |
|---|---|
| Backend pytest, full suite | **407 passed, 8 skipped, 0 failed** (before this feature: 396 passed) |
| `tests/test_runtime.py` (11 tests, real Docker) | 11 passed. Run three times in a row: stable, and no image, volume or container is left behind. |
| Frontend `npm test` | **113 passed** (5 new in `lib/runtime.test.ts`) |
| TypeScript `tsc --noEmit` | no errors |
| Production build | succeeded |

`test_runtime.py` covers:
- **Units, without Docker:**
  - arguments are an argv array (shell metacharacters stay literal);
  - suggestions come only from the program's own help, and unsafe help tokens are refused;
  - the Origin guard returns 403 for a foreign origin;
  - an invalid session id returns 404;
  - reset without confirmation returns 422.
- **CLI, with Docker:**
  - real commands, with stdout and stderr kept apart and exit codes 0, 2 and 2;
  - persistence across invocations, and isolation between two projects;
  - stop is idempotent; a stopped session refuses commands;
  - relaunch reuses the image and the data;
  - reset removes only that project's data, and the source is untouched;
  - events contain no command arguments;
  - no Wingman artefact version changes.
- **Concurrent launch:** two simultaneous launches return one session, and a refresh returns the same session.
- **Versioning:** a code change marks the session outdated. Relaunching gives a new image for the new content. Test evidence is untouched.
- **Failures:**
  - a CLI that cannot start ends in `failed` / `startup` with the real error;
  - a web app that crashes at startup ends in `failed`, shows the real error output, and leaves no container behind;
  - a crash while running is detected.
- **Web, with Docker:**
  - the page, a static script and the JSON form work through the real server;
  - container inspection shows a non-root user, 512 MB, 256 processes, `CapDrop` ALL, a port on 127.0.0.1 only, not privileged, and no host mounts;
  - there are no secrets in the container environment;
  - logs show the real requests;
  - after stop the URL is unreachable and the container is gone.
- **Lifecycle:** a session expires after 30 minutes idle, and orphan containers are removed on start.

## E2E A: Sports Booking Manager (real project, copy)

`scripts/validate_run_preview.py` ran on a copy, through Wingman's `RuntimeManager`, with dates relative to today. Evidence: `docs/validation/run-preview-2026-11-24.json`, with 28 steps, all ok.

The launch verified `--help`. The suggestions were derived from the program's help:

`--help`, `customer add`, `customer show`, `court add`, `court deactivate`, `court list`, `booking create`, `booking cancel`, `booking show`, `booking list`, plus the help of each group.

| Command | Exit | Real output |
|---|---|---|
| `court list` | 0 | `No courts found` |
| `court add --name "Court 1" --sport tennis --slot-minutes 60` | 0 | `Court created: id=1, name=Court 1, sport=tennis, slot=60, status=active` |
| `customer add --name "Ana Lopez" --phone +41791234567` | 0 | `Customer created: id=1, …` |
| `booking create … --date <today+3> --time 10:00` | 0 | `Booking created: id=1, …` |
| `booking create … --date <in 20 h>` | 0 | `Booking created: id=2, …` |
| `booking list` | 0 | both bookings, status `active` |
| `booking cancel --id 2` | 1 | `Error: cannot cancel a booking less than 24 hours before its start time` (REQ-25) |
| `booking create …` for the same slot | 1 | `Error: court 'Court 1' is already booked at …` |
| `booking fly` | 2 | `Error: unknown command 'booking fly'` |

After the commands:
- the session was still running after the failing commands;
- stop, then relaunch: the image was reused and the data was still there;
- reset: `court list` showed an empty database again;
- no Wingman version or file changed;
- no `*.db` was written into the project folder.

The original project was not modified.

## Browser: `frontend/scripts/run-preview-check.mjs`, 55/55 passed

Real Edge, mock-mode server. The workspace held only copies (the Sports Booking Manager) and fixtures (Greeter, Broken greeter).

Widths 1440, 1280 and 900 px, with no horizontal scroll. axe-core (WCAG 2.2 AA) passed in light and dark mode for six states:
- CLI before launch;
- CLI with commands;
- the reset dialog;
- web running;
- web failed.

The axe run found two real accessibility issues, both fixed:
- a scrollable `<pre>` without keyboard focus;
- `aria-label` on a `<pre>` without a role.

- **E2E A (UI):**
  1. Launch application.
  2. "Ready for commands".
  3. The suggestions match the program's help.
  4. A template inserts `court add ` and shows the real usage line.
  5. Court, customer and two bookings are created through the input field, with Enter.
  6. The listing persists.
  7. The 24-hour rule gives exit 1, an invalid command gives exit 2, and the app keeps running.
  8. ArrowUp recalls the previous command.
  9. After a browser refresh, the same session with its output is there.
  10. Stop, then reset with confirmation (the dialog explains what stays), then Launch again: an empty database.
- **E2E B (web fixture, real ASGI server, uvicorn):**
  1. Launch, then real HTTP readiness.
  2. The iframe comes from its own origin `http://127.0.0.1:<port>/` and is sandboxed.
  3. The page renders, the static script runs, and the static CSS is applied.
  4. The form is submitted to the real server, and its answer is shown.
  5. The page cannot read Wingman's DOM.
  6. A forged `fetch` to Wingman's API from inside the page is blocked.
  7. After Refresh, the server keeps its state (`#2`).
  8. The logs show `POST /api/greet`.
  9. After Stop, the URL is unreachable.
- **E2E C (startup failure):**
  1. "Failed to run", with "the application failed at startup".
  2. The real error output (`GREETER_SECRET`) is shown.
  3. "Run deployment checks" is offered.
  4. No container is left behind.

The existing `deploy-check.mjs` (diagnosis, approval and repair of the SQLite failure) was re-run with Run & Preview on the same page, on a copy with the original faulty Dockerfile: all checks passed. A timing wait was added before clicking the repair button.

## Not verified

- **WebSocket traffic in a preview.** It is architecturally possible (direct port, no proxy), but the fixture has no WebSocket.
- **Frameworks other than raw ASGI with uvicorn.** React/Vite or multi-service Compose projects are not supported (see the implementation doc).
- **Responsive widths below 900 px.**
