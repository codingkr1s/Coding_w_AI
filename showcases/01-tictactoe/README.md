# Showcase 1 (Small): Tic-Tac-Toe

## Overview

A two-player Tic-Tac-Toe web game for one device. It was built interactively through Wingman's web interface, as the
demo project for our presentation. It is **Small** because it has one screen, no database, three classes and 18
requirements. That makes it the shortest path through the complete Wingman workflow.

Wingman project id: `tic-tac-toe`. Model: DeepSeek V4.1 Flash (all agents). AI usage: 22 calls, about 0.07 USD.

## Requirements

Eighteen requirements (12 functional, 6 non-functional), approved as version 1
([`project/docs/requirements.json`](project/docs/requirements.json)):
- a 3×3 board where X moves first and turns alternate;
- occupied squares, invalid square ids and moves after the game ends are rejected;
- win and draw detection, and a restart;
- the game state lives in a server-side session, and an unknown session starts a new game;
- non-functional: playable without JavaScript, self-contained assets, a minimal class structure, container
  deployment, response time.

## Wingman Workflow

| Phase | Result |
|---|---|
| P1 Requirements | 2 rounds of clarifying questions answered in the UI; requirements v1 approved |
| P2–P3 Design | design v1, then a refinement requested in the chat: `place_mark()` and `switch_player()` became one `play_move()`. A blocking review finding (a session gap) was fixed by the Architect. Design v3 approved |
| P4 Code | 7 files generated from design v3, 0 blocking deviations |
| P5 Tests | 7 test files; the test environment was prepared (Jinja2), then 58/58 passed |
| P6 Deployment | Dockerfile, compose and run scripts generated; container verified |
| P7 Maintenance | active; no change applied (see Maintenance) |

## Architecture

Server-rendered layered web app: FastAPI and Jinja2 templates with HTML form posts, and no JavaScript. Three classes:
- `Game` (entity: board, turn, status, `play_move`, win/draw);
- `GameService` (orchestration);
- `GameController` (routes and an in-memory session store keyed by an opaque cookie).

Python 3.12, Uvicorn, pytest, Docker. UML (use cases, classes, three sequences, components, deployment):
[`project/design/diagrams/`](project/design/diagrams/), model in [`project/design/model.json`](project/design/model.json).

## Verification

- **Generated tests:** 58 tests, run in Wingman's Docker sandbox: 58 passed. Re-run after importing the snapshot into
  a fresh workspace: 58 passed ([`evidence/import-check.json`](evidence/import-check.json)).
- **Deployment:** image built, container started, health check answered (deploy v3).
- **Not done for this project:** no independent browser acceptance suite and no mutation testing. Those exist for
  Battleships and for the separate model benchmark.

## Maintenance

No maintenance change was applied. One change was started in the Change Studio (CH-1, "close verification gaps"). The
Tester proposed extra tests for REQ-15. The proposal was reviewed and rejected, so nothing was written. For a
completed maintenance change, see Battleships.

## Limitations

- In Wingman's Run & Preview, the embedded game first lost its session cookie, so turns did not alternate. This was a
  Wingman preview issue, fixed in Wingman (commit `e9ba763`). The application was not changed.
- Only Wingman's own tests verify the game. No independent acceptance checks were run.

## How to Run and Import

From the repository root:
```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\01-tictactoe workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "Tic Tac Toe"
```
`workspace` is Wingman's default workspace. If you use another one, pass the folder you set in `WINGMAN_WORKSPACE`. In
Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app` while
Wingman is stopped (both use port 8000).
