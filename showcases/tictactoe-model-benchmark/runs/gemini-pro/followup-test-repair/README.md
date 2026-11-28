# Follow-up: Gemini 3.1 Pro's hanging test suite

A targeted follow-up verification, **not part of the benchmark**. The benchmark's timings, costs and repair counts
(`results.json`, `../timeline.jsonl`, `../p7-reevaluation/`) are unchanged. This folder records what happened when
Gemini Pro's own generated test suite was made to run to completion and was repaired with the same model.

| | |
|---|---|
| Starting point | a copy of `../p7-reevaluation/project-export` (the project after the re-evaluated maintenance change CH-2) |
| Wingman | `4538332` (the test-runner fix below; it includes the maintenance fix `7d9f1a2`) |
| Model | `gemini:gemini-3.1-pro-preview`, the model that generated the application; no fallback |
| Spending cap | `config/models-gemini-pro-followup.toml`: the project's recorded cost plus at most 1.00 USD |
| Operator rules | the frozen P5 repair rules: apply a validated improvement unless it removes or loosens an assertion, skips a test or changes an expected value against the requirement; stop after 3 sessions or after a session without a validated improvement |

## 1. Root cause of the hang

| Question | Finding (evidence) |
|---|---|
| Is the cleanup loop meant to run forever? | **Yes.** `SessionCleanupTask.run()` (`app/tic_tac_toe_web_game/services.py`) is `while True: cleanup_inactive_sessions(30); time.sleep(1800)`. `main.py` starts it as a daemon thread in the FastAPI lifespan: a background job by design (REQ-12). |
| Is the test wrong? | **Yes.** `test_session_cleanup_timeout` (`tests/unit/test_game.py`) calls `cleanup_task.run()` directly. The first iteration removes the expired session, then the call sleeps 30 minutes and never returns. |
| Is the production code defective? | **No.** `cleanup_inactive_sessions` removes sessions older than the timeout and handles naive and aware timestamps. The application passed 16/16 independent checks before and after this follow-up. |
| Why did pytest give no usable result? | The sandbox killed the whole run after 120 s. pytest writes its junit report only at the end, and Wingman discarded the output of a killed process. So there was no report, no test name and no partial result. |
| Why could the AI repair not start? | `Fix failing tests with AI` needs test cases. A killed run had none, so the session stopped at once with "there are no results to repair" (recorded as an empty session in `../p7-reevaluation/timeline.jsonl`). |

**Origin: both.** The generated test calls an endless loop. Wingman's runner turned that one hanging test into a run
with no information. That also hid two other failing tests (below).

## 2. Wingman fix (`4538332`)

| Where | Change |
|---|---|
| `tools/sandbox.py` | A runner plugin written only into the temporary copy of each run (never into the project): a per-test limit of 30 s (Docker sandbox, `SIGALRM`) and a progress log. The output written before a kill is kept. `cases_from_progress()` rebuilds the finished tests and names the running one when a whole run is killed. |
| `lifecycle.py` | A killed run keeps its partial cases and names the test that was running. It stays a failed run (`report.error` set, never `ok`). |
| `tools/failures.py` | A timed-out test is its own failure group, "Did not finish in time", with the application frame where it was waiting. Its category is diagnosable, its wording neutral (the code may never return, or the test may call something meant to run forever). |

Regression tests: `backend/tests/test_test_timeouts.py`, 6 tests (killed run with partial results; output kept;
progress log outcomes; diagnosable timeout group; a killed run reaching the repair session; Docker per-test limit).
Affected suites: 198 passed, 1 skipped (symlinks unavailable on Windows).

## 3. What the complete suite showed once it could finish

With the fix, the unchanged suite ran to the end in 35 s: **16 passed, 3 failed** (`timeline.jsonl`, first
`tests-run`). The hang had hidden two genuine test failures:

| Test | Failure | Cause |
|---|---|---|
| `test_session_cleanup_timeout` | stopped after 30 s in `services.py::run` at `time.sleep(1800)` | calls the endless background loop |
| `test_api_move_counter_flow` (from CH-2) | 404 | calls `/game/{session_id}/move`; the API is `POST /game/move?session_id=…` |
| `test_rest_api_dispatch` | 404 | looks the routes up in `app.routes`, where the routes of the included router do not appear in this FastAPI version, then falls back to a guessed `/game/{session_id}/move` |

## 4. Repairs by Gemini Pro through Wingman

| Session | Group | Attempts | Result |
|---|---|---|---|
| 1 | test_api_move_counter_flow | 1 | validated (classified `test_defect`), **applied**: the calls use the real routes; every assertion unchanged |
| 1 | test_session_cleanup_timeout | 1 | validated (classified `test_defect`), **applied**: one cleanup step `repo.cleanup_inactive_sessions(30)` instead of the endless `run()`; the assertion (the expired session is removed) unchanged |
| 1 | test_rest_api_dispatch | 2 | no improvement |
| 2 | test_rest_api_dispatch | 2 | no improvement (the candidate searched `app.routes` for POST routes, which are not there); session blocked, so the operator rules stop here |

The exact approved changes are in [`approved-test-repairs.diff`](approved-test-repairs.diff). No production file
changed: the application files are byte-identical to `../p7-reevaluation/project-export/app`.

**Limitation of the cleanup repair.** The repaired test checks the cleanup step the loop performs. It no longer runs
`SessionCleanupTask.run()` itself, so the loop's wiring (which timeout it passes, how often it runs) is not tested.

## 5. Final results

| | Result |
|---|---|
| Generated test suite | completes (5 s, no test reaches the per-test limit): **18 passed, 1 failed**, 0 skipped, 0 errors |
| Remaining failure | `test_rest_api_dispatch`: a test defect (route discovery), unresolved by Gemini Pro within the limits |
| Independent acceptance (frozen A1–A16) | **16/16** (12/12 gameplay, 4/4 move counter), 0 not executed, 0 model calls |
| Deployment | validated (image built, started, `/health` answered) |
| Additional model calls | 14 calls, 36,884 input and 49,943 output tokens, **0.67 USD** (cap 1.00 USD), 11.7 min |
| DeepSeek, Gemini Flash | untouched |

The target of a completed **and fully passing** generated suite was not reached. The suite now completes, every test
has a result, and 18 of 19 pass. The remaining failure is a test defect that would need human diagnosis, which the
protocol excludes, or a further approved model attempt.

## Files

| File | Content |
|---|---|
| `timeline.jsonl` | every operator step, with Wingman's cost and call counter |
| `approved-test-repairs.diff` | the two applied repairs |
| `acceptance.json`, `acceptance-output.txt`, `acceptance-run.json`, `runtime-logs.json` | final independent acceptance |
| `project-export/` | the project after the follow-up (repair session and proposals in `tests/` and `.wingman/history/proposal/`) |
