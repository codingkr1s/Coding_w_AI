# Showcase 1 (Small): Tic-Tac-Toe

## 1. Application overview

A two-player Tic-Tac-Toe web game for one device: one page, server-rendered, no database and no JavaScript. Wingman's agents
built it through the complete workflow from P1 Requirements to P7 Maintenance; Nevio operated Wingman (answered
questions, reviewed and approved). Wingman project id `showcase-tictactoe-final`, exported on Wingman `5253013`. Model:
DeepSeek V4.1 Flash for all agents. AI usage: 78 calls, 0.29 USD; P1 to P6 took 34 min, P7 18 min.

## 2. Requirements and scope

30 requirements with 66 acceptance criteria. Version 4 (27 requirements) was approved after 2 clarification rounds and
3 AI review rounds; maintenance added REQ-28 to REQ-30, giving version 5
([`project/docs/requirements.md`](project/docs/requirements.md)). Scope:

- a 3×3 board, X starts, turns alternate;
- invalid moves (occupied, out of range, missing, after the end) are rejected with an inline message;
- all win lines, draw, locked board, restart;
- a signed cookie session and keyboard access.

## 3. Generated architecture and implementation

Python, Flask and Jinja2; every cell is its own form posting `row` and `col`. Seven classes:

- `Board`, `Game`, `GameStatus`, `MoveResult`: the rules, in pure Python;
- `GameSessionRepository`: the signed cookie session;
- `PageRenderer`: the HTML page;
- `GameController`: the routes.

| Phase | Result |
|---|---|
| P1 Requirements | 2 clarification rounds, 3 review rounds; v4 approved |
| P2-P3 Design | v1 had 8 classes; four refinements through the Architect (pass-through `GameService` removed, duplicate state removed, SEQ-2 completed, form contract defined); v7 approved with 7 classes |
| P4 Code | 8 files from design v7, 0 blocking deviations |
| P5 Tests | 77 tests; first run 27 passing, repaired to 77/77 with four reviewed repairs (one code defect, three test defects) |
| P6 Deployment | Docker with gunicorn; verified on the first validation |
| P7 Maintenance | visible move counter (CH-3, CH-4); design change CH-5 |

## 4. Implemented features

Complete game rules, input validation with inline messages, session persistence in a signed cookie, accessible cell
labels ("Row 1, column 1, X"), a visible move counter (added by maintenance), and a Docker deployment with a health route.

## 5. Demonstrated change management

- **Requirement change (CH-3, CH-4).** For the request "visible move counter", Wingman first suggested a design change (CH-2, triggered by the word
  "interface"); the developer rejected that plan before anything was written and resubmitted the request as a requirement
  change. As CH-3, Wingman added REQ-28 to REQ-30, design v8 (`Game.move_count`), changes to 4 code files and 9 new tests. Six of the new tests
  used 0-based coordinates; CH-4 corrected them (an AI candidate that loosened the assertion was rejected). Result: 86/86
  tests, deployment re-validated, 4/4 counter checks in the browser.
- **Design change (CH-5).** `PageRenderer` reached into `Game`'s private board, which the design could not express. Wingman
  added a public `Game.cell_at`, updated the UML (design v9) and changed two code files (code v11). Plan and diff were
  approved in Change Studio; status `completed`, 86/86 tests, 0 structural differences, deployment validated. It was run
  on a copy of the project, so `project/` holds the state before this change. Plan, approvals and all records:
  [`evidence/design-change/`](evidence/design-change/README.md).

## 6. Final verification and deployment results

| Check | Result |
|---|---|
| Generated tests, final code v10 | 86 of 86 pass in Wingman's Docker sandbox |
| Design/code comparison | 0 structural differences |
| Deployment (v10) | image built, container started, `/health` answered, before and after maintenance |
| Independent browser checks ([`evidence/acceptance/`](evidence/acceptance/)) | initial version 12/12; final version 12/12 gameplay checks with the frozen suite, whose 4 counter checks cannot run because it does not recognise the label "Move count: N"; a copy that accepts the label, with every expectation unchanged, passes 16/16 |
| Mutation testing (code v7) | 6 of 10 injected defects detected |
| Change requests (exported project) | 4: CH-1 and CH-4 `completed`, CH-2 rejected by the developer, CH-3 `verification_failed` (its six test defects were corrected by CH-4) |

## 7. Relevant findings and limitations

- The four surviving mutants remove argument checks (`raise` → `pass`): two in `_cells_of`, two in
  `PageRenderer.render_page`. The generated tests do not exercise these guards.
- Two test defects needed a written diagnosis by the developer; Wingman's Developer produced both diffs.
- The mutation run predates the final code version.

## 8. Supporting evidence

| | |
|---|---|
| Requirements | [`project/docs/requirements.md`](project/docs/requirements.md), [`requirements.json`](project/docs/requirements.json) |
| UML (PlantUML and SVG), design model | [`project/design/diagrams/`](project/design/diagrams/), [`project/design/model.json`](project/design/model.json); design before and after refinement: [`evidence/design/`](evidence/design/) |
| Generated code | [`project/app/tic_tac_toe/`](project/app/tic_tac_toe/) |
| Generated tests | [`project/app/tests/`](project/app/tests/) |
| Test and mutation results | [`project/tests/report.json`](project/tests/report.json), [`mutation.json`](project/tests/mutation.json) |
| Deployment | [`project/app/Dockerfile`](project/app/Dockerfile), [`docker-compose.yml`](project/app/docker-compose.yml), [`project/deploy/report.json`](project/deploy/report.json) |
| Maintenance records | [`project/maintenance/changes/`](project/maintenance/changes/) (CH-1 to CH-4); CH-5 in [`evidence/design-change/`](evidence/design-change/README.md) |
| Developer inputs, workflow script, independent checks | [`evidence/developer-inputs/`](evidence/developer-inputs/), [`evidence/acceptance/`](evidence/acceptance/) |

**Run it.** From the repository root:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\01-tictactoe workspace
.\start.ps1        # macOS/Linux: ./start.sh ; then open http://localhost:8000 and choose "showcase-tictactoe-final"
```

In Wingman, Run & Preview starts the game. Without Wingman, run `docker compose up --build` in `project/app`, then open
http://localhost:5000.
