# Showcase 1 (Small): Tic-Tac-Toe

## Overview

A two-player Tic-Tac-Toe web game for one device. Wingman's agents built it through the complete workflow, from P1
Requirements to P7 Maintenance; Nevio operated Wingman and only answered, reviewed and approved. It is **Small**: one page, no
database, no JavaScript, 7 classes and 30 requirements.

Wingman project id: `showcase-tictactoe-final`, on Wingman `5253013`. Model: DeepSeek V4.1 Flash (all agents). AI
usage: 78 calls, 0.29 USD; P1–P6 took 34 min, P7 18 min.

## Requirements

Version 4 (27 requirements) was approved after 2 clarification rounds and 3 AI review rounds. It covers:
- a 3×3 board, X starts, turns alternate;
- invalid moves (occupied, out of range, missing, after the end) are rejected with an inline message;
- all win lines, draw, locked board, restart;
- a signed cookie session, keyboard access.

Maintenance added REQ-28 to REQ-30, giving v5 ([`project/docs/requirements.json`](project/docs/requirements.json)).

## Wingman Workflow

| Phase | Result |
|---|---|
| P1 Requirements | 2 clarification rounds, 3 review rounds; v4 approved |
| P2–P3 Design | v1 had 8 classes. Four refinements through the Architect: pass-through `GameService` removed, duplicate state removed, SEQ-2 completed, form contract defined. One blocking review finding was fixed. v7 approved with 7 classes |
| P4 Code | 8 files from design v7, 0 blocking deviations |
| P5 Tests | 77 tests; repaired from 27 passing to 77/77 |
| P6 Deployment | Docker, gunicorn; verified on the first validation |
| P7 Maintenance | visible move counter (CH-3, CH-4); design change CH-5 (`Game.cell_at`) |

## Technical stack and architecture

Python, Flask and Jinja2 with server-rendered HTML forms; every cell is its own form posting `row` and `col`. The classes:
- `Board`, `Game`, `GameStatus` and `MoveResult`: the rules, in pure Python;
- `GameSessionRepository`: the signed cookie session;
- `PageRenderer`: the HTML page;
- `GameController`: the routes.

UML: [`project/design/diagrams/`](project/design/diagrams/); design before and after refinement:
[`evidence/design/`](evidence/design/).

## Results

- **Generated tests:** 86/86 in Wingman's Docker sandbox (two runs). The first run was 27 passed, 50 failing. Four
  reviewed repairs fixed one real code defect (the page read a non-existent `game.board`) and three test defects.
- **Mutation testing:** 6 of 10 injected defects detected (score 0.6).
- **Deployment:** image built, container started, `/health` answered, before and after maintenance.
- **Independent browser checks** ([`evidence/acceptance/`](evidence/acceptance/); the frozen suite and its adapter are included):
  - the initial version passed 12/12;
  - the final version passed 12/12 gameplay with the frozen benchmark suite, whose 4 counter checks did not execute
    because it does not recognise the label "Move count: N";
  - a copy accepting that label, with every expectation unchanged, passed 16/16.

## Maintenance

The request was a visible move counter.
- **Plan:** Wingman suggested a design change because of the word "interface". That plan (CH-2) was rejected before
  anything was written. The request was resubmitted as a requirement change (CH-3).
- **Changes:** REQ-28 to REQ-30, design v8 (`Game.move_count`), 4 code files including the page, and 9 new tests.
- **Test fix:** six of the new tests used 0-based coordinates and failed. An AI candidate that loosened the assertion
  was rejected. CH-4 corrected the coordinates.
- **Result:** 86/86 tests, deployment re-validated, 4/4 counter checks in the browser.

**Design-driven change (CH-5).** A second change started in the design: `PageRenderer` reached into `Game`'s private board
(`game._board`), which the design could not express. Wingman added a public `Game.cell_at`, updated the UML (design v9) and
changed two code files (code v11). Plan and diff were approved in Change Studio; the status is `completed`, with 86/86 tests, 0
structural differences and deployment validated. It was run on a copy of the project, so `project/` still holds the state before
this change. Details, approvals and all records: [`evidence/design-change/`](evidence/design-change/README.md).

## Limitations

- CH-3 stays marked `verification_failed` in the history; its test defect was corrected by CH-4.
- The four surviving mutants are in page rendering, so the HTML output is weakly tested.
- Two test defects needed a written diagnosis by the developer; Wingman's Developer produced both diffs.
- The original demo project is kept in the Git history (before this commit).

## Project artifacts

| | |
|---|---|
| Requirements (v5, 30) | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG) | [`project/design/diagrams/`](project/design/diagrams/), model [`project/design/model.json`](project/design/model.json) |
| Generated code | [`project/app/tic_tac_toe/`](project/app/tic_tac_toe/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (CH-1 to CH-4); CH-5 in [`evidence/design-change/`](evidence/design-change/README.md) |
| Independent checks | [`evidence/acceptance/`](evidence/acceptance/) |

## Running the application

From the repository root:
```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\01-tictactoe workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "showcase-tictactoe-final"
```
In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app`, then
open http://localhost:5000.
