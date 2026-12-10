# How to add showcase 3 (for Kristian)

> **Maintainer note (kept for reference).** This guide was written for the team member who added showcase 3 from their own workspace. Reviewers do not need it: the showcase is already in this repository and imports with `showcase.py import-all` (see `../README.md`).


You do not rebuild anything: you export the Wingman project you already have. Run the commands from the repository
root. On macOS/Linux, use `backend/.venv/bin/python` instead of `backend\.venv\Scripts\python.exe`.

## Checklist

- [ ] **1. Update the repository.** Run `git pull`.
- [ ] **2. Find your project.** Your projects are folders in your Wingman workspace (`<repo>/workspace` unless you set
      `WINGMAN_WORKSPACE`). The folder name is the project id. Check it:
      ```powershell
      backend\.venv\Scripts\python.exe showcases\tools\showcase.py inspect <your-workspace> <project-id>
      ```
- [ ] **3. Export it.** Make sure no Wingman job is running on the project, then:
      ```powershell
      backend\.venv\Scripts\python.exe showcases\tools\showcase.py export <your-workspace> <project-id> showcases\03-large-project
      ```
      - The command copies the whole project (requirements, UML, code, tests, deployment, changes, history, chat) to
        `project/` and writes `snapshot.json` with the hash of every file.
      - It leaves out caches, the Run & Preview log and `.env`, and it stops if it finds something that looks like an
        API key.
      - Your workspace project is not changed.
      - The output ends with `next_steps`, the list of what is still missing.
- [ ] **4. Check it.**
      ```powershell
      backend\.venv\Scripts\python.exe showcases\tools\showcase.py verify showcases\03-large-project > showcases\03-large-project\evidence\import-check.json
      ```
- [ ] **5. Describe it.**
      - Replace every `TODO` in [`README.md`](README.md) and delete the PENDING box. Keep the eight sections, as in
        [`../01-tictactoe/README.md`](../01-tictactoe/README.md); 300 to 500 words, numbers from Wingman.
      - Add evidence to `evidence/`: test results, deployment checks, screenshots, or an existing report as
        `full-report.md`.
      - In [`../README.md`](../README.md), replace the "pending" row of showcase 3.
- [ ] **6. Push it.**
      ```powershell
      git status          # only showcases/03-large-project/ and showcases/README.md should change
      git add showcases/03-large-project showcases/README.md
      git commit -m "Add showcase 3: <name>"
      git push            # if rejected: git pull --rebase, then git push again; never force-push
      ```
      Never commit `.env`.

## Afterwards (Nevio)

```powershell
git pull
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import-all workspace
backend\.venv\Scripts\python.exe showcases\tools\showcase.py clone showcases\03-large-project workspace --name "Large Project Test Copy"
```
