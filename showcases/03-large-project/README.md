# Showcase 3 (Large): BlockWorld 2D

![Day](evidence/screenshots/final-01-day.png)

## 1. Application overview

A side-view, Minecraft-style browser sandbox: walk, jump, mine, build, craft and light caves with torches. Up to four
players share one saved world in real time. Wingman's agents built it from P1 to P7; Kristian operated Wingman (answered
questions, reviewed, approved or rejected, and filed change requests; [decision log](evidence/APPROVALS.md)). Wingman
project id `showcase-large-blockworld-2d`, exported on Wingman `5ca6788`. Model: DeepSeek V4.1 Flash for all agents. AI
usage: 223 calls (+22 cache hits), 1.31 USD, on 28 Nov 2026.

## 2. Requirements and scope

54 requirements with 122 acceptance criteria. Version 6 (41 requirements) was approved after 2 clarification rounds and 3
AI review rounds; feedback after playing the game raised it to version 8
([`project/docs/requirements.md`](project/docs/requirements.md)). Scope:

- joining by name, at most four players, a seeded 128×64 world;
- walking, jumping, gravity and collision at 60 fps;
- mining and placing within reach, a ten-slot hotbar, crafting;
- torch light, a shared day/night cycle with sun, moon, stars and clouds;
- real-time sync and persistence across restarts.

## 3. Generated architecture and implementation

Python, FastAPI with a WebSocket controller, SQLite, and a canvas client served as an embedded page. 21 classes, 8 use
cases, 6 sequences, 3 components. The server owns blocks, inventory and crafting; each browser simulates its own movement
and the server checks it.

- `World`, `Player`, `Inventory`, `Recipe`, `DayNightCycle`: the rules;
- `WorldService`, `PlayerService`, `CraftingService`, `WorldClock`: the services;
- `WorldRepository`, `PlayerRepository`: SQLite, storing only changed blocks;
- `GameWebSocketController`, `PageController`: the interface; the canvas client is held in four modules
  (`client_*.py`, split out by CH-24).

3,415 lines of Python (including the client) and 1,420 lines of tests.

| Phase | Result |
|---|---|
| P1 Requirements | 2 clarification rounds, 3 review rounds; v6 approved |
| P2-P3 Design | v1 had 17 classes; two "Fix design issues" rounds; v4 approved with 0 blocking findings |
| P4 Code | 8 files; the start check found an enum-casing crash, fixed by CH-1 |
| P5 Tests | 78 tests; repaired from 56/78 to 78/78 (repair sessions, CH-2 to CH-10) |
| P6 Deployment | Docker, uvicorn; verified; real play found two defects the check does not cover (CH-11, CH-12) |
| P7 Maintenance | 36 change requests, including feedback after playing (one sun, day/night, more blocks, picture inventory) |

## 4. Implemented features

Multiplayer join and sync, physics with server-side plausibility checks, mining, placing, a ten-slot hotbar, five crafting
recipes, torch light with depth darkening, a shared 270 s day/night cycle with sun, moon, stars and drifting clouds, sand,
glass and bricks, a picture inventory with recipe pictures, and persistence of blocks, inventory and positions across
container restarts.

## 5. Demonstrated change management

The 36 change requests reached these goals:

| Goal | Changes |
|---|---|
| Start crash, spawn position, wire format, HTML page, WebSocket dependency | CH-1, CH-6, CH-8, CH-11, CH-12 |
| Sky, single sun, day/night cycle (requirements v7, design v10) | CH-13 (requirements and design written; the code step hit a model-output failure), then CH-14 to CH-16 in smaller steps; reconciled and tested with CH-30, CH-35, CH-36 |
| More blocks, 10-slot hotbar, picture inventory (requirements v8, design v12) | CH-17 (diff rejected), CH-18 to CH-21, CH-23 to CH-28 |
| Split the embedded client into four modules without behaviour change | CH-24 (the assembled page is byte-identical, 31,966 characters) |
| Close test gaps for the new requirements | CH-31 and CH-34 rejected, CH-32, CH-33, CH-35, CH-36 |

**How to read the recorded statuses.** 4 changes are `completed` (CH-30, 33, 35, 36), 24 `verification_failed`, 6
`rejected`, 2 `failed`. Each status describes one change attempt at the moment of its verification:

- *`verification_failed` (24).* Ten verifications timed out after 120 s (a dedicated backend process had stopped starting
  test containers; after its restart the run took 1.3 s). Ten finished with all tests passing while one or two design/code
  differences remained, which is expected in a multi-step implementation: each step implements one part of an approved
  design, and the last part (CH-30) closed the final difference. Three recorded failing test runs (CH-3, CH-9, CH-32) were each followed by a
  change that repaired the tests; one change ran before tests existed.
- *`rejected` (6).* Five proposals were rejected by the developer at plan or diff review (wrong spawn rule, truncated
  `models.py`, wrong target, regex-based tests); CH-29 was refused by Wingman's drift check and replaced by CH-30. Nothing
  from a rejected proposal was applied.
- *`failed` (2).* CH-13 and CH-23: the model returned no valid JSON in three attempts. Wingman reported what had been
  written (requirements v7 and design v10; design v13) and offered restore; the work continued in smaller steps.

The final state of the project is given by its latest records on code v43 (section 6).

## 6. Final verification and deployment results

| Check | Result |
|---|---|
| Generated tests, final code v43 | 102 of 102 pass in Wingman's Docker sandbox; 44 of 54 requirements have tagged passing tests |
| Design/code comparison | 0 structural differences (design v16, code v43) |
| Deployment (v43) | image built, container started, `/health` answered |
| Independent checks ([`evidence/e2e/`](evidence/e2e/)) | two WebSocket clients against the container: 9/9, then 4/4 after a restart; building 4/4; headless Chrome 10/10 ([screenshots](evidence/screenshots/)) |
| Mutation testing (code v25) | 1 of 20 injected defects detected, 16 survived, 3 timed out (5 % of the sample, 6 % of the 17 conclusive mutants) |

## 7. Relevant findings and limitations

- The ten requirements without a generated test are mostly visual or structural (server-authoritative state, 60 fps, seed
  variable, sun, clouds, shared time of day, sun/moon indicator, glass rendering, picture tiles, recipe pictures). The sky
  and the picture inventory were checked in headless Chrome; 60 fps was not measured.
- Wingman's change step returns whole files. Files of more than about 1,000 lines exceed the model's output limit
  (CH-13, CH-17, CH-23); splitting the client into modules (CH-24) removed the problem for the later steps.
- The deployment check proves that the container builds, starts and answers `/health`; WebSocket support and the served page
  were verified by the independent checks.
- Mutation testing ran on code v25, before the later test additions.

## 8. Supporting evidence

| | |
|---|---|
| Requirements | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG), design model | [`project/design/diagrams/`](project/design/diagrams/), [`project/design/model.json`](project/design/model.json) |
| Generated code | [`project/app/blockworld_2d/`](project/app/blockworld_2d/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (36 change requests) |
| Independent checks, screenshots, decision log | [`evidence/e2e/`](evidence/e2e/), [`evidence/screenshots/`](evidence/screenshots/), [`evidence/APPROVALS.md`](evidence/APPROVALS.md) |

**Run it.** From the repository root:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\03-large-project workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "Showcase Large — BlockWorld 2D"
```

In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app`, then open
http://localhost:8000 in two browser windows.
