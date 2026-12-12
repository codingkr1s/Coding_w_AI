# Showcase 2 (Medium): Battleships

## 1. Application overview

A browser-based Battleships game for two players on one device, with a handover screen between turns, persistent games and
player statistics. Wingman's agents built it end to end; Nevio operated Wingman (answered questions, reviewed and
approved). Wingman project id `showcase-medium-battleships`. Model: DeepSeek V4.1 Flash for all agents. AI usage: 155 calls,
about 0.87 USD.

## 2. Requirements and scope

33 requirements with 84 acceptance criteria. Version 9 (29 requirements) was approved in P1 after 7 rounds of Wingman's
AI requirements review; maintenance added REQ-30 to REQ-33 (persistent player statistics), giving version 10
([`project/docs/requirements.md`](project/docs/requirements.md)). Scope:

- ship placement on an 8×8 board: overlap, bounds, fleet 2/3/3/4/5, automatic placement;
- alternating turns with a handover screen;
- HIT/MISS results, sinking and victory;
- player tokens, so a player never sees the opponent's fleet;
- persistence across restarts and isolation of games;
- lifetime win statistics per player name.

## 3. Generated architecture and implementation

Python 3.12, FastAPI, SQLite and vanilla JavaScript in one Docker container. Layers: `GameController` (REST API),
`GameService` and `GameRules` (rules, free of database and HTTP code), repositories for games, attacks and statistics, and a
static frontend (`index.html`, `app.js`). 15 classes, 10 use cases, 8 sequences, 5 components.

| Phase | Result |
|---|---|
| P1 Requirements | 10 clarifying questions in 2 rounds; 7 review rounds; v9 approved |
| P2-P3 Design | 13 classes in v1; four refinements fixed reviewer findings (handover, fleet rule, attack resolution, phase guards); v5 approved with 0 blocking findings |
| P4 Code | 11 files from design v5, 0 blocking deviations |
| P5 Tests | 83 tests; repaired to 83/83 with "Fix failing tests with AI" and Change Studio edits |
| P6 Deployment | Docker image with a SQLite volume and a health check, verified |
| P7 Maintenance | persistent statistics (CH-6, CH-7) and frontend corrections (CH-8 to CH-13) |

## 4. Implemented features

Fleet placement with validation, automatic placement, turn handover, attack resolution with sinking and victory, hidden
opponent information through per-player tokens, game persistence and resume, and a statistics screen with one win record
per game that survives container restarts.

## 5. Demonstrated change management

- **Requirement change: persistent statistics (CH-6, CH-7).** Wingman added REQ-30 to REQ-33, the `WinRecord` entity and
  `StatisticsRepository`, a `win_records` table with one win per game, the endpoint `GET /api/statistics` and 10 new
  tests (93/93 with the 83 earlier tests). The impact analysis listed the four backend files but not the statistics screen in
  `app.js`; CH-7 added it.
- **Frontend corrections (CH-8 to CH-13).** A real-browser playthrough showed that the frontend and backend had been
  generated against different JSON field names; CH-11 and CH-12 aligned the frontend with the API, CH-9 and CH-10 added the
  sunk-ship indicator, CH-13 stabilised one test. CH-8 was rejected by the developer (its diff matched sunk ships by id while
  the API returns names).
- **Status values.** The twelve applied changes carry the recorded status `verification_failed` for one reason: Wingman's
  preflight treated the test helper `tests/integration/_api.py` as a missing package, so the change verification reported
  "tests not run". The tests themselves pass (93/93 on the final code). The preflight was corrected in
  `backend/wingman/tools/preflight.py` (`test_tree_modules`, 12 regression tests). The recorded histories were not changed,
  and the twelve changes were not re-verified.

## 6. Final verification and deployment results

| Check | Result |
|---|---|
| Generated tests, final code v21 | 93 of 93 pass (three consecutive Docker runs) |
| Design/code comparison | 0 blocking differences; 7 informational extras (error classes, `Player.token`) |
| Deployment (v21) | image built, container started, `/health` answered |
| Independent checks ([`evidence/`](evidence/)) | two full games through the API (32/32 checks each), 13/13 checks through the real browser UI, statistics survive a container restart |
| Import | the snapshot opens in a fresh workspace ([`evidence/import-check.json`](evidence/import-check.json)) |
| Mutation testing (code v18) | 3 of 10 injected defects detected |

## 7. Relevant findings and limitations

- The backend tests exercise the API, not `app.js`. The field-name mismatch passed every automated check and was found by
  playing the game in a real browser, which is why this showcase carries independent browser checks.
- REQ-21 (layout) and REQ-33 (one win record per game, enforced by a unique constraint in the schema) have no dedicated test.
- The seven surviving mutants remove defensive checks; the tests cover the acceptance criteria rather than every internal
  guard.
- Several failures needed a written diagnosis by the developer; Wingman's Developer produced every diff.

## 8. Supporting evidence

| | |
|---|---|
| Requirements | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG), design model | [`project/design/diagrams/`](project/design/diagrams/), [`project/design/model.json`](project/design/model.json) |
| Generated code | [`project/app/battleships_hot_seat/`](project/app/battleships_hot_seat/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (13 change requests) |
| Run report, independent checks, playthrough screenshots | [`evidence/full-report.md`](evidence/full-report.md), [`evidence/`](evidence/) |

**Run it.** From the repository root:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\02-battleships workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "Showcase Medium - Battleships"
```

In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app` while Wingman
is stopped (both use port 8000).
