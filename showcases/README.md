# Wingman showcases

Three projects of increasing size, each built with Wingman's multi-agent workflow (P1 Requirements to P7
Maintenance). Every showcase contains the **complete Wingman project**, not only the generated code: requirements,
UML, code, tests, deployment, maintenance changes, version history and chat. Any team member can open it in their own
Wingman and continue working.

| Showcase | Complexity | Main functionality | Wingman phases | Verification | Maintenance |
|---|---|---|---|---|---|
| [01 Tic-Tac-Toe](01-tictactoe/README.md) | Small: 30 requirements, 7 classes, no database | two-player game, server-rendered | P1–P7 completed | 86/86 tests, deployment verified, 16/16 browser checks* | visible move counter (CH-3, CH-4) |
| [02 Battleships](02-battleships/README.md) | Medium: 33 requirements, 15 classes, SQLite, REST + JS frontend | hot-seat naval game with hidden boards and statistics | P1–P7 completed | 93/93 tests, deployment verified, 13/13 browser checks | persistent player statistics (CH-6, CH-7) |
| [03 Large project](03-large-project/README.md) | Large | **pending**: Kristian's project, not imported yet | – | – | – |

\* The 16/16 comes from a copy of the frozen benchmark suite whose counter-label pattern also accepts "Move count: N".
The frozen suite itself reports 12/12 gameplay and 4 checks not executable
([details](01-tictactoe/README.md#verification)).

Showcase 3 is a template until Kristian adds his project ([`03-large-project/IMPORT-GUIDE.md`](03-large-project/IMPORT-GUIDE.md)).

## Get the projects into your Wingman

From the repository root, after `git pull`:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\01-tictactoe workspace
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import showcases\02-battleships workspace
.\start.ps1        # macOS/Linux: ./start.sh (and backend/.venv/bin/python above); open http://localhost:8000
```

`workspace` is Wingman's default workspace. Use the folder of your `WINGMAN_WORKSPACE` if you set one. The import
verifies the snapshot first. It never touches other projects, and it stops if a project with the same id already
exists. `--replace` moves your existing copy to `workspace-import-backups/` first.

## Share an updated project

1. Agree in the team who updates which showcase. GitHub holds versioned snapshots, not a live shared database. Two
   people editing the same project at the same time cannot be merged automatically: the second export would replace
   the first.
2. Export your local project:
   `showcase.py export <workspace> <project-id> showcases\<folder> --replace`
3. Check it with `showcase.py verify showcases\<folder>`, then commit and push. The previous snapshot stays in the
   Git history.

## The tool

[`tools/showcase.py`](tools/showcase.py) has four commands: `export`, `import`, `verify` and `inspect`. It needs no
AI calls and no server. A Wingman project is one folder in the workspace with a `wingman.json`, and Wingman lists every
such folder.

**What a snapshot contains:** the whole project, plus `snapshot.json`, which records the SHA-256 of every file.

**What it leaves out:**
- the LLM answer cache (`.wingman/llm-cache`), which is rebuilt on demand;
- the run log of Run & Preview (`.wingman/runtime.jsonl`);
- `__pycache__` and `.pytest_cache`;
- `.env`.

**Safety checks:**
- Export refuses a busy project, a project that contains something that looks like a key, and a folder that holds
  another project.
- Import and verify refuse a snapshot whose files do not match `snapshot.json`.

## Other material in this folder

- [`tictactoe-model-benchmark/`](tictactoe-model-benchmark/README.md): a separate experiment that compares three AI
  models on the same task. It is not one of the three showcases.
- `01-task-manager.json`, `02-expense-tracker.json`, `03-inventory-reservations.json`, `results/` and `runs/`: input
  and recorded runs of the scripted showcase runner (`scripts/run_showcase.py`), which Wingman's evidence view and
  `docs/` refer to.
