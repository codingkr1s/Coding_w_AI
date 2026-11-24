# Final product improvement: audit and plan

Baseline on 24 Nov 2026:
- branch `main`, clean apart from the uncommitted finding-status work, which was committed first as `4bb3cac`;
- backend suite: 330 passed, 8 skipped (10 min 22 s).

Evidence: the real project `workspace/sports-booking-manager`, read only. Its `.wingman/history.jsonl`, `deploy/report.json`, `maintenance/changes/CH-*.json` and `tests/report.json` were inspected. Everything that writes ran on copies.

Ownership: the work was split by files.

| Area | Workstreams | Owner | Detail |
|---|---|---|---|
| Evidence identity and staleness | D | main agent | this file |
| Deployment | C, scenarios 10–12 | main agent | this file |
| Testing and criteria | B, E | Specialist A | `docs/final/testing.md` |
| Changes, Blueprint, comparisons | H, F, G, B9 | Specialist C | `docs/final/changes-blueprint.md` |
| Evidence Lab, Activity, Assistant, fallback | I, J, K, A | Specialist E | `docs/final/evidence-activity-fallback.md` |

The stream documents contain the per-issue audit:
1. existing implementation
2. reproduction
3. root cause
4. solution
5. files
6. tests
7. risks
8. done

The two foundations are summarised here.

## D. Evidence versioning and stale state

**1. Existing implementation.** Every piece of evidence stored `code_version`. Every surface compared it with `meta.versions["code"]` by number:
- `insights.blueprint_of`
- `tools/verification.requirement_rows`
- `tools/testquality`
- `tools/failures.analyse`
- `verify.verification_of`
- the mutation gate

**2. Reproduction (real history).** The history shows that code v5 and v6 contain only deployment files. From then on, every requirement was "stale" while P5 showed 72/72:

```
code 4 tester   Applied: ... test_cli_general.py
testrun 3       docker: ok=True            <- 72/72 on code v4
code 5 devops   Generated 6 deployment files
code 6 devops   Generated 6 deployment files
```

**3. Root cause.**
- Deployment files are part of the code manifest, so generating them creates a new code version.
- A version number is too coarse to tell whether tested content changed.
- A second, opposite defect was found while testing the fix: a hand edit through `save_code_file` does **not** create a new code version. So by version number, an old run still looked current after the code under test was edited.

**4. Solution: `tools/evidence.py`.** Evidence is bound to content.
- A test run and a mutation run record:
  - `fingerprint`: the semantic hash of each file the tests depend on. Deployment files are excluded. Python files are hashed by syntax tree.
  - `raw`: the content hash of each file.
- `Orchestrator._currency(project, evidence)` returns one of three states, each with a reason, the changed files and the ignored files:
  - `current`
  - `equivalent`: reused, not re-run. Either only deployment files changed, or only comments and formatting changed (identical syntax tree, named as such).
  - `stale`
- It compares content even when the version number is equal, which catches hand edits.
- Runs recorded before fingerprints existed are compared through the recorded manifests (exact sha per file, deployment files excluded). In that case a comment-only edit stays stale, because the old content is not available to prove it.
- Unknown history is stale. Evidence is never kept on a guess.
- All the surfaces listed in item 1 now use it. `TestAnalysis.currency` and `verification.tests.currency` / `mutation.currency` expose the reason to the UI.

**5. Risks.**
- A syntax-tree-equal change could still matter if code reads its own source text. That is rare, and it is reported as "reused, not re-run", never as "re-verified".
- Deployment evidence is stricter: any change to any file makes it stale (see C).

**6. Tests.** `tests/test_evidence_currency.py` covers five cases:
- a deployment-only version;
- a comment-only edit;
- a behaviour change;
- a legacy report without fingerprints;
- unknown history.

Two existing tests in `test_verification.py` asserted the old number-based rule. They now assert the content-based contract: a version bump alone stays verified, a real code change makes the run stale, and mutation testing is refused on changed code.

## C. Deployment

**1. Existing implementation.**
- `tools/deploy.py` renders the files from a `DeploymentSpec`, runs static checks, and runs a real `docker build`.
- A CLI tool gets one smoke run; a web app gets an HTTP health check.
- `DeployView.tsx` shows checks and file names as badges, which cannot be clicked.

**2. Reproduction.** On an isolated copy, the real Dockerfile built, and `python -m reserve court list` failed with `sqlite3.OperationalError: unable to open database file`.

**3. Root cause, from a runtime probe of the built image:**
- the container runs as `uid=10001(app)`;
- the working directory is `/srv/app`, owned by root, so `touch /srv/app/x` gives "Permission denied";
- `/data` is owned by `app` and writable;
- the application opens the relative default `reservations.db` and reads no environment variable (`env_vars: []`). Neither the CMD nor the smoke run pass `--db`.

So SQLite tries to create the file in `/srv/app`, and the persistent volume `/data` is never used. It is not a missing directory and not a volume mount error. Running as root would "fix" it but is not acceptable.

**4. Solution.**
- **Lifecycle:** `deploy_status()` derives the stage:
  - none
  - files ready
  - static checks failed
  - validating
  - verified
  - failed, with the real outcome, e.g. "Image built. Application startup failed."
  - stale, with the changed files
  - Docker unavailable
- **Deterministic diagnosis** (`tools/deploy_diagnosis.py`):
  - inputs: the check output plus a runtime probe of the image (user, working directory, owner and writability of the working and data directories);
  - confidence is confirmed, likely, possible or unclear. "Confirmed" requires probe evidence;
  - causes: working directory not writable, data directory not writable, missing module, package not installable, smoke command rejected, unknown.
- **Repair** (scenario 10):
  - the repair is a targeted Dockerfile diff: `ENV PYTHONPATH=/srv/app` and `WORKDIR /data` before `USER app`. It stays non-root;
  - the UI states the files, the cause, why it helps, "no AI", "tests not re-run (deployment files only)" and the verification that follows;
  - "Review and apply repair" opens the gate dialog;
  - after approval: write through the guarded writer, record change `deploy_repair`, keep the previous content in `repair_history`, then rebuild and verify;
  - newly generated CLI deployments with a data directory get the same layout from `render_files`.
- **CLI verification** (scenario 11). Each step runs in a fresh container with a temporary named volume, which is always removed:
  1. the smoke command exits 0;
  2. a second container sees the written data in the data directory (persistence);
  3. an unknown option exits non-zero without a traceback.

  Web services keep the HTTP health check.
- **Files:** they can be clicked and are shown with syntax highlighting, path and a copy button. "Edit" leads to "Review change", which shows a diff, and then "Save file". A deployment file edit makes only the deployment stale, not the tests (scenario 12).
- **Legacy reports:** `legacy_deploy_report` treats a recorded `docker build` as an attempted validation. The real project therefore shows "Image built. Application startup failed." instead of "Not verified yet".

**5. Risks.**
- The probe needs `sh` and `stat` in the image. `python:*-slim` has them. Without them the diagnosis is not "confirmed" and no repair is proposed.
- A web app with relative file paths is not changed automatically.

**6. Tests.**
- `tests/test_deploy_diagnosis.py`, 6 tests. One reproduces the failure and verifies the repair in real Docker.
- `tests/test_deploy_repair_flow.py`, 2 tests: the approval gate, a wrong repair id, the repair history, the test evidence kept valid, and stale only the deployment.
- `scripts/validate_deploy_repair.py` ran on a copy of the real project, with 0 AI calls. Result: `docs/validation/deploy-repair-2026-11-24.json`.
