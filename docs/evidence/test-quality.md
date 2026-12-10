# Test quality evidence (criterion C7)

What the repository can show about the quality of generated tests: a generated test that fails on an injected defect and
passes after the correction, one concrete case of a wrong generated test, how mutation testing works here, and which
test suites were actually executed for this submission. Items are marked **EXECUTED 9 Dec 2026** (run for this
document), **RECORDED** (read from the repository, produced by an earlier run) or **NOT RE-RUN**.

## 1. Injected defect: red, then green (Tic-Tac-Toe)

**Requirement.** REQ-2, "X starts": the first valid move places an X.
**Generated test.** `showcases/01-tictactoe/project/app/tests/integration/test_routes.py::test_first_move_places_x`
(tagged `@pytest.mark.requirement("REQ-2")`). It plays the move at row 1, column 1 and asserts that the page contains
the accessible label `Row 1, column 1, X`.
**Correct code.** `showcases/01-tictactoe/project/app/tic_tac_toe/controllers.py`, `parse_coordinate` (line 56 in the final
code v10):

```python
if value is None:
    return None
```

**Injected defect (mutant M1).** `value is None` → `value is not None`. A missing form value is then accepted and a
real one is rejected, so no move is ever placed.

**Recorded by Wingman's mutation testing** (`showcases/01-tictactoe/project/tests/mutation.json`, mutant `M1`, on code
v7 where the same statement was on line 55): outcome `killed`, `exit_code` 1, `killed_by`
`tests/integration/test_routes.py::test_first_move_places_x`, `requirement_ids` `["REQ-2"]`, detail "Detected: an
assertion failed".

### Reproduction (EXECUTED 9 Dec 2026, isolated copy, no LLM, no Docker)

A copy of `showcases/01-tictactoe/project/app` (final code v10) was placed in a temporary folder outside the
repository, with a temporary virtual environment (`flask 3.1.3`, `pytest 9.2.0`). The showcase itself was not touched;
at the end the copy's `tic_tac_toe/` was byte-identical to the showcase again.

| Step | Command (inside the copy) | Result |
|---|---|---|
| 1 Original code | `pytest tests/integration/test_routes.py::test_first_move_places_x -q` | `1 passed in 0.35s` |
| 2 Defect injected (`if value is not None:`) | same command | `1 failed in 0.35s`; `assert 'Row 1, column 1, X' in '<!DOCTYPE html>…'`: the page did not contain the X |
| 3 Defect removed (`if value is None:`) | same command | `1 passed in 0.28s` |
| 4 Whole suite on the corrected copy | `pytest -q` | `86 passed in 1.30s` |

To repeat it: copy `showcases/01-tictactoe/project/app` to a scratch folder, `python -m venv venv`,
`venv\Scripts\pip install flask pytest`, run step 1, edit line 56 of `tic_tac_toe/controllers.py` as in step 2, run the
same test, revert the edit, run it again. Wingman performs the same procedure automatically for many such mutants
(section 3), in Docker.

What this shows: a generated, requirement-tagged test detects a concrete defect in the statement it exercises. What it
does not show: that all defects are detected. Four of the ten mutants in this project survived.

## 2. A wrong generated test (Tic-Tac-Toe, CH-3 / CH-4)

During the maintenance change "visible move counter" (RECORDED: `showcases/01-tictactoe/project/maintenance/changes/CH-3.json`
and `CH-4.json`), Wingman's Tester wrote six counter tests that submitted **0-based** coordinates (`row 0, col 0`).
The requirements use **1-based** coordinates (REQ-3 "row 1 column 1"; REQ-27 rejects row 4), so the application rejected
the moves and the counter stayed at zero. Six tests failed (80 passed, 6 failed) although the counter worked. An AI
repair candidate that loosened the assertions was rejected by the operator. CH-4 added 1 to every row and column in
`tests/test_ch_3.py` and changed no assertion and no application file: 86/86.

Lesson recorded for the report: generated tests can encode a wrong oracle, and a repair that makes a test pass is not
automatically a correct repair. A different failure of the same kind: in the first Tic-Tac-Toe run only 27 of 77 tests
passed; four reviewed repairs fixed one real application defect (the page read a `game.board` attribute that did not
exist) and three test defects (`showcases/01-tictactoe/README.md`, Verification).

## 3. Mutation testing in Wingman

`backend/wingman/tools/mutation.py` finds mutation sites in the generated code with a small AST mutator (operators: a validation `raise` becomes `pass`,
comparisons flip, `and`/`or` swap, a `not` is dropped, an integer constant is shifted by one, a returned value becomes
`None`; validation and branching defects have priority), samples a bounded number (10 or 20 here), applies one at a time to a
temporary copy in the Docker sandbox, runs the tests and records the outcome per mutant: `killed` (a test failed:
the defect was detected), `survived` (all tests passed: not detected) or `timeout`. No LLM call is involved. The score
is killed / sampled. A surviving mutant is either a real test gap or an equivalent change; the record keeps the file,
line, original and mutated text and the affected requirements. These are the recorded results (`tests/mutation.json` of
each showcase):

| Showcase | Sampled of candidates | Killed | Survived | Timeout | Mutation run on code | Final code | Final tests |
|---|---|---|---|---|---|---|---|
| Tic-Tac-Toe | 10 of 152 | 6 | 4 | 0 | v7 | v10 | 86/86 |
| Battleships | 10 of 456 | 3 | 7 | 0 | v18 | v21 | 93/93 |
| BlockWorld 2D | 20 of 418 | 1 | 16 | 3 | v25 | v43 | 102/102 |

**Why the score and the pass rate differ.** A pass rate says that the tests agree with the code; a mutation score says
whether they would notice if the code were wrong. BlockWorld has 102 passing tests and a mutation score of 5 %.
**Why the numbers are historical.** Each mutation run was made on the code version of that time. The code changed
afterwards (Tic-Tac-Toe by three versions, BlockWorld by 18), and mutation testing was not repeated on the final code.
The scores say nothing certain about the final code. Caveats: the Tic-Tac-Toe kills M2, M6 and M10 are attributed to
`test_unit_suite_passes`, a test that runs the unit suite, so those kills do not point to a specific requirement; the four
Tic-Tac-Toe survivors are guard clauses in the page renderer and repository (`raise ValueError` replaced by `pass`).
A re-run on the final code would give current numbers; it needs Docker, no paid calls, and takes minutes per project. It
was **not run** for this submission.

## 4. Other checks on the stored tests

EXECUTED 9 Dec 2026 (text search over `showcases/*/project/app/tests`): no `or True`, `pytest.skip` or `xfail`. RECORDED:
`tests/report.json` of every showcase has all cases `passed` and carries the code version it ran on (10, 21, 43: the
latest code version of each project, so the test results are not stale). BlockWorld: 44 of 54 requirements have passing
tests; the sky, clouds and picture inventory have no tests, and 60 fps is not measured (showcase README).

**Independent checks** are separate from generated tests: Tic-Tac-Toe 12/12 gameplay checks with the frozen benchmark
suite (`showcases/01-tictactoe/evidence/acceptance/`; four counter checks did not execute because that suite does not
recognise the label "Move count: N", and a copy that accepts the label passed 16/16); Battleships 32/32 API checks and
13/13 browser checks (`evidence/11-ui-playthrough/ui_play_log.json`; the first browser run failed with "Invalid player
token for this game" although the backend tests were green); BlockWorld 10/10 headless-Chrome steps
(`evidence/e2e/browser-final.json`, 10 steps all `PASS`) and the WebSocket checks in `evidence/e2e/`.

## 5. Status of the Wingman test suites

| Suite | Status | Detail |
|---|---|---|
| Frontend logic tests | **EXECUTED 10 Dec 2026: PASS** | `cd frontend && npm test`: 155 tests, 155 pass (also 9 Dec) |
| Showcase snapshots | **EXECUTED 10 Dec 2026: PASS** | `showcase.py verify` for all three: SHA-256 of every file matches (172, 322, 488 files) |
| Backend suite, without `tests/test_docker_integration.py` | **EXECUTED 10 Dec 2026: PASS** | 655 selected tests: **632 passed, 23 skipped, 0 failed, 0 errors** (three parallel runs of about 34 minutes, `backend/.venv`, Docker not running). Baseline of 9 Dec: 620 passed, 23 skipped; the difference is the 12 new preflight regression tests. Earlier 9 Dec result kept for the record: 620 / 23 / 0 on 643 tests. |
| `backend/tests/test_preflight_local_helpers.py` | **EXECUTED 10 Dec 2026: PASS** | 12/12; against the unfixed `preflight.py` 8 of 12 fail (see `maintenance-evaluation.md`, section 5) |
| `scripts/test-start-docker.ps1` (Docker detection of `start.ps1`, stubbed `docker`) | **EXECUTED 10 Dec 2026: PASS** | 4/4 under Windows PowerShell 5.1; `pwsh` is not installed on the machine used |
| `showcases/tools` tests | **EXECUTED 10 Dec 2026: 15 passed** (before: 14 passed, 1 failed) | The failing `test_export_into_the_prepared_template_tells_the_contributor_what_is_left` assumed `showcases/03-large-project` is an empty placeholder; it holds BlockWorld since commit `53e2de5`. The test now builds that placeholder in a temporary folder (`prepared_template`) and keeps its assertions, plus checks that the pending overview row and missing evidence are reported. Checked on a temporary copy that it fails when the placeholder replacement, the README TODO report, the pending-row report or the missing-evidence report is broken (4 of 4 mutations detected). The real showcase is untouched. |
| `tests/test_docker_integration.py` (4 tests) | **EXECUTED 10 Dec 2026: PASS** | 4 passed in 31 s: isolation probes, infinite-loop timeout, memory limit, build/start/answer of the sample app (Docker 28.5.1, image `wingman-sandbox:1` built 5 Nov, PlantUML container running) |
| Docker- and PlantUML-dependent tests that were skipped without Docker | **EXECUTED 10 Dec 2026: PASS** | `test_runtime.py`, `test_deploy_diagnosis.py`, `test_failures.py`, `test_test_timeouts.py`, `test_wsgi_deploy.py`, `test_uml.py`, `test_codetools.py`: **106 passed, 1 skipped (symlinks), 0 failed** in 6.5 minutes; all 12 Docker skips and 3 PlantUML skips ran |
| Run & Preview end to end (Docker running, mock server, temporary workspace, clone of the Tic-Tac-Toe showcase) | **EXECUTED 10 Dec 2026: PASS** | `POST /runtime/launch` built the preview image and started the container; the running application answered: page with form actions `/move` and `/restart`, a game played to "X wins" with "Move count: 5", a move after the end rejected ("game is over"), restart reset the counter to 0; preview stopped, test image and volume removed |
| `start.ps1 -Mock` with Docker running | **EXECUTED 10 Dec 2026: PASS** | printed "PlantUML server on http://localhost:18080", skipped the image build (image present), server started; `/api/health` showed `plantuml.local = true` |
| CI job `frontend` reproduced locally on a clean clone | **EXECUTED 10 Dec 2026: PASS** (Node 24, not 22) | `npm ci` (162 packages), `npm run build`, and additionally `npm test` 155/155. CI itself runs only `npm ci` and `npm run build`. |
| GitHub Actions | **NOT VERIFIED** | `.github/workflows/ci.yml` runs the backend (`pip install -e "./backend[dev]"`, `pytest -q` with `WINGMAN_ALLOW_UNSANDBOXED=1`) and the frontend build on every push; the run status could not be read (no `gh`, no network access to Actions from this audit) |
| Quality audit (26 Nov) | RECORDED | `docs/quality-audit/REPORT.md`: 60 suspected problems, 45 confirmed and fixed (33 new backend tests), 14 left open and listed |

## 6. Backend suite: environment and speed (EXECUTED 9 Dec 2026)

- With the wrong Python (system Python without `pytest-asyncio`) the result was 241 passed, 341 failed, 33 errors: every
  failure is "async fixture … no plugin" or a missing module. This is an environment error, not a code result. Use
  `backend/.venv` (`start.ps1` creates it) or `pip install -e "./backend[dev]"`.
- With `backend/.venv` the suite passes but is **slow**: pipeline-level tests such as those in `tests/test_audit_fixes.py`
  take roughly 25 s each on the Windows machine used (7 tests in 170 s). A stack dump during one of them shows the
  time inside `ssl.create_default_context` of `httpx` (HTTP client creation). It is slowness, not a deadlock: no test
  hung. A single serial run needs about 100 minutes, which is why two earlier attempts with a 15-minute limit stopped at
  roughly a quarter of the suite. The full result was obtained by running the test files in four parallel `pytest`
  processes (files split into four groups of similar size):
  `cd backend; .venv\Scripts\python.exe -m pytest <files of one group> -v`.
- Result: `620 passed, 23 skipped` over the four groups (146+147+160+167 passed; 10+11+1+1 skipped). Skip reasons
  (EXECUTED 9 Dec 2026, `pytest -rs` on the seven files that contain skips): **12 need a Docker daemon** (8 in
  `test_runtime.py`, one each in `test_deploy_diagnosis.py`, `test_failures.py`, `test_test_timeouts.py`,
  `test_wsgi_deploy.py`), **3 need a PlantUML server** (`test_uml.py`), **1 needs symlinks** (`test_codetools.py`, not
  available on this Windows account) and **7 are live Gemini tests** (`WINGMAN_LIVE_TESTS` unset, by design). No skip hides a
  failing assertion; with Docker running, the 12 Docker skips and the 4 tests of `test_docker_integration.py` execute.
- A green suite shows that the mock-LLM pipeline, the stores, the deterministic tools and the API behave as the tests
  expect. It does not show the quality of real-model output; that evidence is the three showcases.

## 7. Commands for the checks that need Docker (executed on 10 Dec 2026 once Docker Desktop was running; on 9 Dec the engine was stopped)

```powershell
# 1. start Docker Desktop and wait until `docker version` shows a Server section
docker version
docker build -t wingman-sandbox:1 infra/sandbox          # once; needs network
docker compose -f infra/docker-compose.yml up -d         # PlantUML server on port 18080 (for test_uml.py)
cd backend
.venv\Scripts\python.exe -m pytest tests/test_docker_integration.py -v          # the 4 Docker integration tests
.venv\Scripts\python.exe -m pytest tests/test_runtime.py tests/test_deploy_diagnosis.py tests/test_failures.py tests/test_test_timeouts.py tests/test_wsgi_deploy.py tests/test_uml.py -rs -v
```

Expected: no skips with a "Docker" or "PlantUML" reason. These tests build containers and take longer than the others.

## 8. Fresh-clone check and the `start.ps1` fix (EXECUTED 9 and 10 Dec 2026, temporary clones, mock mode, no LLM)

**9 Dec, original script: FAIL.** `.\start.ps1 -Mock` on Windows PowerShell 5.1 with Docker Desktop installed but not running stopped at
`docker info` with `NativeCommandError: error during connect … dockerDesktopLinuxEngine`. Cause: `$ErrorActionPreference = "Stop"` turns
the stderr output of a failing native command into a terminating error in PowerShell 5.1, so the script's own "Docker is not running"
fallback was never reached. The same mechanism affected `docker image inspect wingman-sandbox:1` on a first start with Docker running
but no sandbox image.

**10 Dec, fixed script, clean clone of `main` plus the uncommitted changes, no manual edit: PASS.**

| Step | Result |
|---|---|
| `start.ps1 -Mock -Port 8052`, Docker Desktop installed but not running | Warning "Docker is installed but not running (start Docker Desktop …)", then the environment is created, `backend[dev]` installed, `npm install` (162 packages), UI built, server on http://localhost:8052 in mock mode |
| `showcase.py import-all workspace` | 3 projects imported |
| API: requirements, design, code for each showcase | 30 / 33 / 54 requirements, designs with 7 / 15 / 21 classes and 7 / 12 / 10 views, code and manifest present |
| `GET /api/sandbox` | `{"runner":"unavailable","available":false,"detail":"The Docker daemon is not running. Start Docker Desktop and retry."}`: a Docker-dependent function reports its unavailability instead of faking success. `/api/health` shows `plantuml.local = false` with the public fallback. |
| UI in headless Edge (puppeteer-core): project list, click into a project, then Overview, Requirements, Architecture, Code, Tests, Deployment, Changes, Living Blueprint and Evidence of all three projects | Every view rendered, no JavaScript error, no HTTP 4xx. Tests views show "60 of 86 / 93 / 102 shown", Blueprints list 30 / 33 / 54 requirement ids. |
| Stop | Killing the script and its `python` processes closed port 8052 (health request refused) |

The frontend is served by the same server after `npm run build` (default mode), so "frontend starts" and "frontend reaches the backend" are
one result here; the dev server (`-Dev`, port 5173) was not started. The above was run with Docker stopped. Docker-dependent functions
were exercised on 10 Dec with Docker running (section 5: Docker tests, Run & Preview end to end, `start.ps1 -Mock`). Without Docker and without
internet the UI cannot render diagrams (UML is rendered on demand through PlantUML; the stored SVGs in `project/design/diagrams/` remain
readable in the repository).

The earlier "0 requirements" API result was a mistake in the check script (it read `requirements` at the top level; the endpoint returns
`document.requirements`), not an import bug.

**Regression test for the script:** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test-start-docker.ps1` (optionally `-Shell pwsh`).
It extracts the real functions `Invoke-NativeQuiet` and `Get-DockerState` from `start.ps1` with the PowerShell parser and runs them in a
fresh process with `$ErrorActionPreference = "Stop"` against a stub `docker` command. Result under Windows PowerShell 5.1: A1 Docker
running with image, A1b Docker running without image (first start), A2 daemon stopped, A3 Docker not installed: 4/4 PASS. The original
one-line check fails in the same stub setup (A2: `NativeCommandError`). These are stub-based checks of the Docker detection; the end-to-end
runs above are the real integration checks for A2 (installed, stopped) and A4 (mock mode without Docker). A1 end to end (real Docker running) was run on 10 Dec
(see the table in section 5).
