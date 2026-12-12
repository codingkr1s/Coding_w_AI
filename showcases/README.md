# Wingman showcases

Three applications of increasing size, each built by Wingman's agents through P1 Requirements to P7 Maintenance. The
developers operated Wingman (Nevio: Tic-Tac-Toe and Battleships; Kristian: BlockWorld 2D): they answered clarifying
questions, reviewed proposals and approved or rejected steps; Wingman's agents generated everything else. Every showcase is the
**complete Wingman project**, not only the generated code: requirements, UML, code, tests, deployment, change history,
version history and chat. Any Wingman installation can open it ([import](#importing-the-showcases)), and the important
files can be read directly in this folder.

| Showcase | Folder | Size |
|---|---|---|
| [Tic-Tac-Toe](01-tictactoe/README.md) | `01-tictactoe/` | Small |
| [Battleships](02-battleships/README.md) | `02-battleships/` | Medium |
| [BlockWorld 2D](03-large-project/README.md) | `03-large-project/` | Large |

## Comparison

All figures come from the recorded project data, not from a new run. Model for all agents: DeepSeek V4.1 Flash via
OpenRouter.

| | Tic-Tac-Toe | Battleships | BlockWorld 2D |
|---|---|---|---|
| Stack | Flask, Jinja2, server-rendered forms, cookie session | FastAPI, JavaScript frontend, SQLite | FastAPI, WebSocket server, canvas client, SQLite, up to 4 players |
| Requirements / acceptance criteria | 30 / 66 | 33 / 84 | 54 / 122 |
| UML (final design) | 7 classes, 3 use cases, 3 sequences, 3 components | 15 classes, 10 use cases, 8 sequences, 5 components | 21 classes, 8 use cases, 6 sequences, 3 components |
| Phases P1 to P7 | all approved | all approved | all approved |
| Generated tests, final code | 86 of 86 pass (code v10) | 93 of 93 pass (code v21) | 102 of 102 pass (code v43) |
| Design/code comparison, final code | 0 differences | 0 blocking (7 informational extras) | 0 differences |
| Deployment, final code | Docker image built, container started, `/health` answered | same | same |
| Independent checks | 12 of 12 browser gameplay checks (frozen suite) | 32 of 32 API checks, 13 of 13 browser checks | WebSocket 9/9 and 4/4, building 4/4, headless Chrome 10/10 |
| Mutation testing (earlier code version) | 6 of 10 sampled defects detected, 4 survived (code v7) | 3 of 10 detected, 7 survived (code v18) | 1 of 20 detected, 16 survived, 3 timed out (code v25) |
| Change requests (attempts) | 4: 2 completed, 1 `verification_failed`, 1 rejected | 13: 12 `verification_failed`, 1 rejected | 36: 4 completed, 24 `verification_failed`, 6 rejected, 2 failed |
| Maintenance goals reached | move counter (+ design change CH-5 on a copy) | persistent player statistics, frontend corrections | day/night cycle, more blocks, picture inventory, client modules, test coverage |
| AI usage | 78 calls, 0.29 USD | 155 calls, 0.87 USD | 223 calls, 1.31 USD |

The three final code versions pass 281 of 281 generated tests. The test, deployment and drift records are those stored in
each project for the final code version; they were not re-run for this repository.

### How to read the numbers

- **Generated tests** are written by Wingman's Tester and show that the code agrees with its own tests. **Independent
  checks** are separate scripts (HTTP, WebSocket, headless browser) in each showcase's `evidence/`; they exist because
  generated tests can be wrong or blind to the frontend.
- **Mutation testing** injects a bounded sample of defects (10 or 20) and counts how many the tests detect. Timeouts are
  not counted as detected, so BlockWorld's 1 of 20 is 5 % of the sample (6 % of the 17 conclusive mutants). The runs
  predate the final code and were not repeated.
- **Tic-Tac-Toe:** the exported project holds the four change requests above. A fifth, design-driven change (CH-5,
  completed) was run on a clone afterwards and is documented in
  [`01-tictactoe/evidence/design-change/`](01-tictactoe/evidence/design-change/README.md). The frozen browser suite
  reports 12 of 12 gameplay checks and cannot execute 4 move-counter checks because it does not recognise the label
  "Move count: N"; a copy that accepts the label, with every expectation unchanged, passes 16 of 16
  ([details](01-tictactoe/README.md#6-final-verification-and-deployment-results)).

### Change management and the recorded statuses

Each change request is one attempt, recorded with the status at its verification. The statuses describe attempts, not
the outcome of the requested feature:

| Status | Meaning | Where it occurs |
|---|---|---|
| `completed` | applied and verified clean: tests pass, 0 structural differences | TTT 2, BlockWorld 4 |
| `verification_failed` | applied, but the verification was not clean at that moment | TTT 1, Battleships 12, BlockWorld 24 |
| `rejected` | the developer rejected the plan or the diff at the approval gate, or Wingman's drift check refused it; nothing was applied | TTT 1, Battleships 1, BlockWorld 6 |
| `failed` | the model returned no valid answer in three attempts; Wingman reported what had been written and offered restore | BlockWorld 2 |

The `verification_failed` records have these causes:

- *Tests not run (12, Battleships).* Wingman's preflight treated the test helper module `tests/integration/_api.py` as a
  missing package. This was corrected in `backend/wingman/tools/preflight.py` (`test_tree_modules`, 12 regression tests).
  The recorded histories were not changed and the changes were not re-verified; the tests pass on the final code (93/93).
- *Timeout after 120 s (10, BlockWorld).* A dedicated backend process had stopped starting test containers; after its
  restart the same run took 1.3 s.
- *Tests passed, design/code differences open (10, BlockWorld).* Each step of a multi-step implementation covers one part of
  an approved design; the last step (CH-30) closed the final difference.
- *Test defects (4: Tic-Tac-Toe CH-3, BlockWorld CH-3, CH-9, CH-32).* Generated tests with wrong expectations; each was
  repaired by the next change.
- *No tests yet (1, BlockWorld CH-1).*

The requested features are present in the final state of the three projects; section 6 of each showcase README lists the
checks that support this. Every rejected or failed attempt was followed by a change that reached its goal.

## Where to find things

Inside each showcase folder:

| What | Path |
|---|---|
| Overview, verification, limitations | `README.md` |
| Requirements and acceptance criteria | `project/docs/requirements.md`, `project/docs/requirements.json` |
| UML (PlantUML source and SVG), design model | `project/design/diagrams/`, `project/design/model.json` |
| Generated application, runnable | `project/app/` (`Dockerfile`, `docker-compose.yml`, `README.md`) |
| Generated tests | `project/app/tests/` |
| Test and mutation results | `project/tests/report.json`, `project/tests/mutation.json` |
| Deployment report | `project/deploy/report.json` |
| Change requests (plans, diffs, verification) | `project/maintenance/changes/CH-*.json` |
| Version history of every artefact, chat, events | `project/.wingman/history/`, `chat.jsonl`, `events.jsonl` |
| Independent checks, screenshots, decision log | `evidence/` |
| Operator inputs and helper scripts | `evidence/operator/` (Tic-Tac-Toe), `evidence/operator-scripts/` (Battleships): texts entered into Wingman and scripts that call only Wingman's HTTP API. The same steps are available in the UI. |
| Hash manifest | `snapshot.json` |

## Running a generated application without Wingman

Needs Docker. From the showcase folder: `cd project/app && docker compose up --build`, then open
http://localhost:5000 (Tic-Tac-Toe) or http://localhost:8000 (Battleships; BlockWorld in two browser windows). Stop one app
before starting another on the same port. In Wingman, Run & Preview starts the app in its own container.

## Importing the showcases

Commands are run from the repository root. On macOS or Linux use `backend/.venv/bin/python` and `./start.sh`.
`workspace` is Wingman's default workspace; use the folder of your `WINGMAN_WORKSPACE` if you set one.

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import-all workspace
.\start.ps1        # then open http://localhost:8000: every showcase is in the project list
```

`import-all` checks every snapshot against its file hashes, then imports each showcase. It is safe to run again: a project
you already have is never replaced (it is reported as identical or changed locally). To replace your local copy on
purpose, run `showcase.py import showcases\<folder> workspace --replace`; the old copy moves to
`workspace-import-backups/`.

**Demo copy.** Use a clone for live demos so the original stays untouched:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py clone showcases\01-tictactoe workspace --name "Tic-Tac-Toe Live Demo"
```

The clone gets its own id, keeps the complete history and can be changed, tested, deployed and previewed like any
project.

## The tool

[`tools/showcase.py`](tools/showcase.py) needs no AI calls and no server. Commands: `import-all`, `clone`, `export`,
`import`, `verify`, `inspect`. Tests: `backend\.venv\Scripts\python.exe -m pytest showcases\tools`.

A snapshot is the whole project folder plus `snapshot.json` with the SHA-256 of every file. It leaves out the LLM answer
cache, the Run & Preview log, `__pycache__`, `.pytest_cache` and `.env`. Export refuses a busy project, a project that
contains something that looks like a key, and a folder that holds another project; import refuses a snapshot whose files,
project id or paths do not match `snapshot.json`. `showcase.py export <workspace> <project-id> <showcase-folder>` writes a snapshot (`--replace` updates one).

## Earlier experiments (not part of the three showcases)

- [`tictactoe-model-benchmark/`](tictactoe-model-benchmark/README.md): the same Tic-Tac-Toe task built with three
  different models and judged by one independent browser suite. A separate, exploratory experiment.
- `01-task-manager.json`, `02-expense-tracker.json`, `03-inventory-reservations.json`, `results/` and `runs/`: scenario
  inputs and recorded runs of the scripted runner `scripts/run_showcase.py`. Wingman's Evidence view and a backend test
  read `results/` and `runs/`, so they stay in place.
