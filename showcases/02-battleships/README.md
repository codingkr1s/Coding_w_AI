# Showcase 2 (Medium): Battleships

## Overview

A browser-based Battleships game for two players on one device, with a handover screen between turns, persistent
games and player statistics. Wingman's agents built it end to end; Nevio operated Wingman and only answered, reviewed and approved.
It is **Medium**: a database, a REST API with a separate JavaScript frontend, hidden information between players, 33
requirements and 15 classes.

Wingman project id: `showcase-medium-battleships`. Model: DeepSeek V4.1 Flash (all agents). AI usage: 155 calls,
about 0.87 USD.

## Requirements

Version 9 (29 requirements) was approved in P1 after 7 rounds of Wingman's AI requirements review. Maintenance added REQ-30 to REQ-33, giving version 10 with 33 requirements ([`project/docs/requirements.json`](project/docs/requirements.json)). They cover:
- ship placement on an 8×8 board: overlap, bounds, fleet 2/3/3/4/5, automatic placement;
- alternating turns with a handover screen;
- HIT/MISS results, sinking and victory;
- player tokens, so a player never sees the opponent's fleet;
- persistence across restarts and isolation of games;
- REQ-30 to REQ-33, added by maintenance: persistent player statistics.

## Wingman Workflow

| Phase | Result |
|---|---|
| P1 Requirements | 10 clarifying questions in 2 rounds; 7 review rounds; v9 approved (29 requirements; v10 after maintenance) |
| P2–P3 Design | 13 classes in v1; four refinements fixed real reviewer findings (handover, fleet rule, attack resolution, phase guards); v5, 0 blocking findings |
| P4 Code | 11 files from design v5, 0 blocking deviations |
| P5 Tests | 83 tests; repaired to 83/83 with "Fix failing tests with AI" and Change Studio edits |
| P6 Deployment | Docker image with a SQLite volume and a health check, verified |
| P7 Maintenance | persistent statistics (CH-6, CH-7) and frontend fixes (CH-8 to CH-13) |

## Technical stack and architecture

Python 3.12, FastAPI, SQLite and vanilla JavaScript in one Docker container. The layers are `GameController` (REST
API), `GameService` and `GameRules` (rules, free of database and HTTP code), repositories for games, attacks and
statistics, and a static frontend (`index.html`, `app.js`).

UML: [`project/design/diagrams/`](project/design/diagrams/), model [`project/design/model.json`](project/design/model.json).

## Results

- **Generated tests:** 93/93 in Wingman's Docker sandbox (three consecutive runs); 0 design–code differences.
- **Deployment:** verified; the container starts and answers.
- **Independently confirmed** ([`evidence/`](evidence/)): two full games through the API (32/32 checks each), 13/13
  checks through the real browser UI, and statistics that survive a container restart.
- **Import:** the snapshot opens in a fresh workspace ([`evidence/import-check.json`](evidence/import-check.json)).
- **Weak spot:** mutation testing detected 3 of 10 sampled defects (code v18).

## Maintenance

The request was "persistent player statistics" (CH-6, kind requirement). Wingman added REQ-30 to REQ-33, the
`WinRecord` entity and the `StatisticsRepository`, a `win_records` table with one win per game, the endpoint
`GET /api/statistics`, and 10 new tests.

The impact analysis missed the statistics screen in `app.js`; it was added with CH-7. Verification:
- 93/93 tests, with the 83 earlier tests still passing;
- deployment re-validated;
- a win is counted once, kept after a restart, and not reset by a new game.

## Limitations

- Change Studio plans show `verification_failed` because Wingman's preflight misread the test helper module. The
  tests themselves pass.
- Frontend and backend were generated against different JSON field names. Only the real UI revealed it (fixed with
  CH-11 and CH-12).
- REQ-33 has no test of its own. Several failures needed a written diagnosis by the developer; Wingman's Developer still
  produced every diff.

Full report: [`evidence/full-report.md`](evidence/full-report.md).

## Project artifacts

| | |
|---|---|
| Requirements (v10, 33) | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG) | [`project/design/diagrams/`](project/design/diagrams/), model [`project/design/model.json`](project/design/model.json) |
| Generated code | [`project/app/battleships_hot_seat/`](project/app/battleships_hot_seat/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (13 change requests) |
| Independent checks and report | [`evidence/`](evidence/), [`evidence/full-report.md`](evidence/full-report.md) |

## Running the application

From the repository root:
```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\02-battleships workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "Showcase Medium - Battleships"
```
In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app` while
Wingman is stopped (both use port 8000).
