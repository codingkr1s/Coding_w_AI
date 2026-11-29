# How to add showcase 3 (for Kristian)

You do not need to rebuild anything. You export the Wingman project you already have, check it, describe it, and
push it. It takes about 15 minutes. Commands are for the repository root; on macOS/Linux use `backend/.venv/bin/python`
instead of `backend\.venv\Scripts\python.exe`.

## 1. Find your project

Your projects are folders in your Wingman workspace. This is `<repo>/workspace` unless you set `WINGMAN_WORKSPACE`.
Each project folder contains a `wingman.json`, and its `"id"` is the project id. Check what Wingman sees:

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py inspect <your-workspace> <project-id>
```

It prints:
- phases;
- the number of requirements, classes, diagrams, code and test files;
- maintenance changes;
- version history.

## 2. Export the complete project

Stop any running Wingman job on the project first, then run:

```powershell
git pull
backend\.venv\Scripts\python.exe showcases\tools\showcase.py export <your-workspace> <project-id> showcases\03-large-project
```

This copies the whole project to `showcases/03-large-project/project/` and writes `snapshot.json`, a SHA-256 hash for
every file. The copy includes:
- requirements and UML;
- code, tests and deployment files;
- maintenance changes;
- the full version history, chat and events.

The copy leaves out:
- caches (`.wingman/llm-cache`, `__pycache__`);
- the run log (`.wingman/runtime.jsonl`);
- any `.env` file.

Your workspace project is not changed. The export **stops** if it finds something that looks like an API key: remove
it and export again.

## 3. Check the export

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py verify showcases\03-large-project > showcases\03-large-project\evidence\import-check.json
```

`verify` checks every file against `snapshot.json`, scans for secrets, and loads the project with Wingman's own store
and models. Optional, a full import test into an empty workspace:
`... showcase.py import showcases\03-large-project <empty-folder>`, then start Wingman with
`WINGMAN_WORKSPACE=<empty-folder>` and open the project.

## 4. Add your evidence

Copy into `evidence/` what proves your results, for example:
- test reports;
- deployment checks;
- screenshots or logs of independent checks;
- an existing longer report as `full-report.md`.

Only add results that really happened.

## 5. Fill in the README

Replace every `TODO` in [`README.md`](README.md) and delete the "PENDING" box. Keep the eight sections and their
order, as in [`../01-tictactoe/README.md`](../01-tictactoe/README.md) and
[`../02-battleships/README.md`](../02-battleships/README.md). Aim for 300 to 500 words, and take the numbers from
Wingman (budget view, test runs, `inspect`). Then update the row for showcase 3 in [`../README.md`](../README.md).

## 6. Commit and push

```powershell
git status                       # only showcases/03-large-project/ and showcases/README.md should change
git add showcases/03-large-project showcases/README.md
git commit -m "Add showcase 3: <name>"
git push
```

Never commit `.env`. If `git push` is rejected, run `git pull --rebase` first.
