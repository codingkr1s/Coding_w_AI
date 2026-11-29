# Wingman showcases

Three projects of increasing size, each built with Wingman's multi-agent workflow (P1 Requirements to P7
Maintenance). Every showcase contains the **complete Wingman project**, not only the generated code: requirements,
UML, code, tests, deployment, maintenance changes, version history and chat. Any team member can open it in their own
Wingman and continue working.

| Showcase | Project in Wingman | Status | Complexity | Verification | Maintenance |
|---|---|---|---|---|---|
| [01 Tic-Tac-Toe](01-tictactoe/README.md) | `showcase-tictactoe-final` | available | Small: 30 requirements, 7 classes, no database | 86/86 tests, deployment verified, 16/16 browser checks* | visible move counter (CH-3, CH-4) |
| [02 Battleships](02-battleships/README.md) | `showcase-medium-battleships` | available | Medium: 33 requirements, 15 classes, SQLite, REST + JS frontend | 93/93 tests, deployment verified, 13/13 browser checks | persistent player statistics (CH-6, CH-7) |
| [03 BlockWorld 2D](03-large-project/README.md) | `showcase-large-blockworld-2d` | available | Large: 54 requirements, 21 classes, SQLite, WebSocket + canvas client, up to 4 players | 102/102 tests, deployment verified, 9/9 + 4/4 WebSocket E2E, 10/10 browser checks | day/night cycle and one sun (CH-13 to CH-16, CH-35, CH-36) |

\* The 16/16 comes from a copy of the frozen benchmark suite whose counter-label pattern also accepts "Move count: N".
The frozen suite itself reports 12/12 gameplay and 4 checks not executable
([details](01-tictactoe/README.md#verification)).

Commands are run from the repository root. On macOS or Linux use `backend/.venv/bin/python` and `./start.sh`.
`workspace` is Wingman's default workspace; use the folder of your `WINGMAN_WORKSPACE` if you set one.

## Importing all showcases

After `git pull`:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import-all workspace
.\start.ps1        # then open http://localhost:8000: every showcase is in the project list
```

`import-all` checks every snapshot against its file hashes, then imports each available showcase. It is safe to run
again after every `git pull`:
- a project you already have is never replaced; it is reported as identical or as changed locally;
- a showcase without a snapshot is reported as pending.

To replace your local copy with the latest snapshot on purpose, run
`showcase.py import showcases\<folder> workspace --replace`. Your old copy is moved to `workspace-import-backups/`.

## Creating a demo copy

Use a copy for live demos and experiments. The original stays untouched.

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py clone showcases\01-tictactoe workspace --name "Tic-Tac-Toe Live Demo"
```

The copy gets its own id (here `tic-tac-toe-live-demo`), its own folder and its own name in Wingman's project list.
It keeps the complete history. You can change it, run tests, deploy and preview it like any project, and its preview
runs in its own container.

For a fresh rehearsal, clone again: the next copy becomes `tic-tac-toe-live-demo-2`. Old copies are never deleted
automatically. Delete the folder in the workspace yourself when you no longer need it.

## Contributing a showcase

For Kristian and the Large project, step by step in [`03-large-project/IMPORT-GUIDE.md`](03-large-project/IMPORT-GUIDE.md):

1. `git pull`
2. `showcase.py export <your-workspace> <project-id> showcases\03-large-project`. This prints what is left to do.
3. Fill in `03-large-project/README.md`, add evidence, and update the table above.
4. `git add showcases/03-large-project showcases/README.md`, commit, `git push` (on rejection: `git pull --rebase`;
   never force-push).

Afterwards, Nevio runs `git pull` and `import-all` as above, and the Large project appears in his Wingman.

To update an existing showcase, export it again with `--replace`. Agree first who updates which showcase. GitHub
holds versioned snapshots, not a live database, so two people changing the same project in parallel cannot be merged
automatically.

## The tool

[`tools/showcase.py`](tools/showcase.py) needs no AI calls and no server. Its commands are `import-all`, `clone`,
`export`, `import`, `verify` and `inspect`. Tests: `backend\.venv\Scripts\python.exe -m pytest showcases\tools`.

**What a snapshot contains:** the whole project folder, plus `snapshot.json` with the SHA-256 of every file.

**What it leaves out:** the LLM answer cache, the Run & Preview log, `__pycache__`, `.pytest_cache` and `.env`.

**Safety checks:**
- Export refuses a busy project, a project that contains something that looks like a key, and a folder that holds
  another project.
- Import refuses a snapshot whose files, project id or paths do not match `snapshot.json`.

## Other material in this folder

- [`tictactoe-model-benchmark/`](tictactoe-model-benchmark/README.md): a separate experiment that compares three AI
  models on the same task. It is not one of the three showcases.
- `01-task-manager.json`, `02-expense-tracker.json`, `03-inventory-reservations.json`, `results/` and `runs/`: input
  and recorded runs of the scripted showcase runner (`scripts/run_showcase.py`), which Wingman's evidence view and
  `docs/` refer to.
