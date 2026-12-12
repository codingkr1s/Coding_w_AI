# Showcase 3 (Large): BlockWorld 2D

## Overview

A side-view, Minecraft-style browser sandbox: walk, jump, mine, build, craft and light caves with torches. Up to four
players share one saved world in real time. Wingman's agents built it from P1 to P7. Kristian operated Wingman and only answered,
reviewed, approved or rejected, and filed change requests ([decision log](evidence/APPROVALS.md)). It is **Large**:
54 requirements, 21 classes, 3 components, SQLite, a WebSocket server and a canvas client.

Wingman project id: `showcase-large-blockworld-2d`, exported on Wingman `5ca6788`. Model: DeepSeek V4.1 Flash (all
agents). AI usage: 223 calls (+22 cache hits), 1.31 USD, on 28 Nov 2026.

![Day](evidence/screenshots/final-01-day.png)

## Requirements

Version 6 (41 requirements) was approved after 2 clarification rounds and 3 AI review rounds. Customer feedback
raised it to v8 (54 requirements, 122 acceptance criteria;
[`project/docs/requirements.json`](project/docs/requirements.json)). It covers:
- joining by name, at most four players, a seeded 128×64 world;
- walking, jumping, gravity and collision at 60 fps;
- mining and placing within reach, a ten-slot hotbar, crafting;
- torch light and a shared day/night cycle;
- real-time sync and persistence across restarts.

## Wingman Workflow

| Phase | Result |
|---|---|
| P1 Requirements | 2 clarification rounds, 3 review rounds; v6 approved |
| P2–P3 Design | v1 had 17 classes; two "Fix design issues" rounds; v4 approved with 0 blocking findings |
| P4 Code | 8 files; start check found an enum-casing crash, fixed by CH-1 |
| P5 Tests | 78 tests; repaired from 56/78 to 78/78 (repair sessions, CH-2 to CH-10) |
| P6 Deployment | Docker, uvicorn; verified; real play found two defects the check missed (CH-11, CH-12) |
| P7 Maintenance | 36 change requests, including customer feedback (one sun, day/night, more blocks, picture inventory) |

## Technical stack and architecture

Python, FastAPI with a WebSocket controller. The code is split into models, services, repositories and controllers. The
server owns blocks, inventory and crafting. Each browser simulates its own movement, and the server checks it.
- `World`, `Player`, `Inventory`, `Recipe`, `DayNightCycle`: the rules;
- `WorldService`, `PlayerService`, `CraftingService`, `WorldClock`: the services;
- `WorldRepository`, `PlayerRepository`: SQLite, storing only changed blocks;
- `GameWebSocketController`, `PageController`: the interface. The canvas client is held in four small modules
  (`client_*.py`, split out by CH-24).

3,415 lines of Python (including the client) and 1,420 lines of tests. UML:
[`project/design/diagrams/`](project/design/diagrams/).

## Results

- **Generated tests:** 102/102 in Wingman's Docker sandbox. 44 of 54 requirements have passing tests.
- **Mutation testing:** 1 of 20 sampled defects detected, 16 survived, 3 timed out (code v25; 5 % of the sample, 6 % of the 17 conclusive mutants).
- **Deployment:** image built, container started, `/health` answered.
- **Independent checks** ([`evidence/e2e/`](evidence/e2e/)): two WebSocket clients against the container, 9/9 and
  then 4/4 after a restart; building 4/4; headless Chrome 10/10 ([screenshots](evidence/screenshots/)).
- **Not verified:** 60 fps is not measured. The sky, clouds and picture inventory have no tests.

## Maintenance

The customer asked for one sun and a day/night cycle (CH-13, type requirement).
- **Plan:** requirements v7 (REQ-42 to REQ-49), design v10 (`DayNightCycle`, `WorldClock`).
- **Code:** Wingman's code step failed because the model returned no valid JSON. The code was written through
  Change-Studio edits instead (CH-14 to CH-16); the tests came with CH-35 and CH-36.
- **Result:** 102/102 tests, deployment re-validated; sunset, moon and stars shown in the browser
  ([night](evidence/screenshots/final-05-night.png)).

## Limitations

- Of the 36 changes, 4 are `completed`, 24 `verification_failed`, 6 rejected and 2 failed. A `verification_failed`
  change was applied, but Wingman flagged design drift or failing tests at that point.
- Weak tests: 1 of 20 sampled defects detected (see Results).
- Changes return whole files: CH-17 came back truncated and was rejected.
- The deployment check only probes `/health`.

## Project artifacts

| | |
|---|---|
| Requirements (v8, 54) | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG) | [`project/design/diagrams/`](project/design/diagrams/), model [`project/design/model.json`](project/design/model.json) |
| Generated code | [`project/app/blockworld_2d/`](project/app/blockworld_2d/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (36 change requests) |
| Independent checks, screenshots, decision log | [`evidence/e2e/`](evidence/e2e/), [`evidence/screenshots/`](evidence/screenshots/), [`evidence/APPROVALS.md`](evidence/APPROVALS.md) |

## Running the application

From the repository root:
```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\03-large-project workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "Showcase Large — BlockWorld 2D"
```
In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app`, then
open http://localhost:8000 in two browser windows.
