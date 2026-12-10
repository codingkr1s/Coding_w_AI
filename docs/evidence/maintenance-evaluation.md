# Maintenance evidence (criterion C2)

How Wingman keeps requirements, design, code and tests aligned under change, what the three showcases actually
recorded, and how to read the change statuses. Everything below was read from the recorded project data
(`showcases/*/project/maintenance/changes/CH-*.json`, `…/tests/report.json`) on 9 Dec 2026. Nothing was re-run, and no
recorded status was altered. The statuses are **historical**: they describe the state at the time of each change.

## 1. Mechanisms (implemented in `backend/wingman/changes.py`, `lifecycle.py`, `tools/drift.py`, `tools/codetrace.py`)

- **One change flow for four kinds of change** (`requirement`, `design`, `code`/`edit`, `bug`, plus `tests`). The Change
  Studio writes a *plan* first: understanding, requirement and design diffs, affected classes and files, tests to run,
  risks.
- **Impact analysis from the trace graph** (`tools/codetrace.py`): requirement → use case → class → code symbol → test,
  marked confirmed, direct or inferred.
- **Two approvals:** the developer approves the plan, then the code diff. Version and file-hash checks stop a change
  that was planned against outdated artefacts. A snapshot allows restore.
- **Verification** after the change: the tests run on the new code (Docker sandbox), the AST structure is compared with
  the design, and the deployment can be re-validated. The result is recorded on the change as `verification`.
- **Drift detection** (`tools/drift.py: compare_design_code`): classes, methods, parameters, bases and enum values are
  compared between the approved design and the code. **Code → design**: "Update design from code" records the code
  structure in the design. **Design → code**: Wingman proposes a diff that the developer applies or rejects.
  Behaviour inside method bodies is *not* compared.
- **Staleness:** changing an approved upstream artefact marks downstream artefacts stale until they are re-approved.

## 2. Status totals (VERIFIED: counted from the change files)

| Showcase | Requests | completed | verification_failed | rejected | failed |
|---|---|---|---|---|---|
| 01 Tic-Tac-Toe | 4 | 2 (CH-1, CH-4) | 1 (CH-3) | 1 (CH-2) | 0 |
| 02 Battleships | 13 | 0 | 12 | 1 (CH-8) | 0 |
| 03 BlockWorld 2D | 36 | 4 (CH-30, 33, 35, 36) | 24 | 6 | 2 (CH-13, CH-23) |

## 3. What `verification_failed` really means

The status means: *the change was applied, but at the moment of verification something was not clean.* It does **not**
mean the resulting application was broken, and a working final application does **not** prove that each step succeeded.
The recorded `verification` blocks give the actual cause:

| Cause (read from `verification`) | Showcase and changes | What it tells us |
|---|---|---|
| **Tests not run, environment cannot run the application.** The note says the code imports `_api` and no declared dependency provides it. `_api.py` is a helper module inside the project's own `tests/integration/` folder. | Battleships: all 12 (CH-1 to 7, 9 to 13) | Verification infrastructure limit, not an application defect. Root cause: `tools/preflight.py: local_roots` only recognises the first path component of a project file as a local module, so `tests/integration/_api.py` (put on `sys.path` by `tests/conftest.py`) is not treated as the project's own code, and the change verification (`changes.py`, which calls `_run_tests` without `force`) refuses to run the tests. A manual "run anyway" in P5 bypasses it; the other two showcases have no such helper and show no preflight issue. **Fixed on 10 Dec 2026** (uncommitted at the time of writing): `preflight.py` now also treats helper modules and helper packages under the project's own `tests/` folder as local for imports made by tests (`test_tree_modules`), unless a declared or installed distribution has that name; application code gets no such exemption. Regression tests: `backend/tests/test_preflight_local_helpers.py`. The recorded histories were not changed: the twelve Battleships changes stay `verification_failed`. See section 6. The tests themselves were run separately: `tests/report.json` has 93/93 on the final code v21. |
| **Timed out after 120 s (killed).** | BlockWorld: 10 (CH-2, 4, 6, 7, 8, 18, 19, 20, 21, 27) | The verification run was killed before tests finished; the change's effect on the tests is unknown at that step. Later runs show 78/78. |
| **Tests ran and passed, but structural differences from the design remained** (1 or 2). | BlockWorld: 10 (CH-10, 11, 12, 14, 15, 16, 24, 25, 26, 28) | Expected in a multi-step implementation: each step implements one part of an approved design, so drift only reaches 0 when the last part lands. CH-30 closed it (section 4, example 3). |
| **Tests failed.** | BlockWorld CH-3 (6 failed), CH-9 (3), CH-32 (3); Tic-Tac-Toe CH-3 (6) | Real failures. In all four cases the next change repaired the *tests* (wrong test expectations), not the application (examples 1 and 4.2). |
| **No tests exist yet.** | BlockWorld CH-1 | Correct: the change was made before tests were generated. |

Other statuses: `rejected` is a human decision (a plan or diff was refused, or Wingman refused to apply it);
`failed` means no model could complete the step (BlockWorld CH-13 and CH-23: the model returned no valid JSON, so
the change never started). **Not
determinable from the repository:** whether each of the 10 timed-out changes passed its tests at that moment.

## 4. Worked examples (one per direction, plus a misleading-status case)

Each example lists the request, the affected artefacts, the recorded approvals, the modifications, the verification and
the remaining inconsistencies. Sources: the `steps` list of each change file and `project/.wingman/history.jsonl`
(artefact versions with author and summary). All **RECORDED**; nothing was re-run.

### Example 1: requirement-driven (Tic-Tac-Toe, "visible move counter", CH-2, CH-3, CH-4)

| | |
|---|---|
| Request | "Add a visible move counter … starts at zero, increases after each valid move, unchanged after invalid moves, reset on restart." (`showcases/01-tictactoe/project/maintenance/changes/CH-3.json`, kind `requirement`) |
| First attempt | CH-2 (kind `design`): Wingman proposed a design-only change, the rule check reported 1 error and the plan flagged "unrequested design edits" (UC-1 to UC-3, three classes, SEQ-1 to SEQ-3). The operator **rejected** it; nothing was written. The request was resubmitted as a requirement change. |
| Impact (CH-3) | From the trace graph: 19 confirmed, 11 direct, 25 inferred; 5 files and 2 tests to run |
| Approvals | "Approved the plan", then "Approved the code diff" (`tic_tac_toe/models.py`, `repositories.py`, `services.py`, `controllers.py`) |
| Modifications | Requirements v5 (REQ-28, REQ-29, REQ-30 added, REQ-21 changed) by the Analyst; design v8 by the Architect (`Game.move_count`); code v8 (4 files, through the guarded writer); code v9: tests for REQ-28 to REQ-30 (`tests/test_ch_3.py`) by the Tester |
| Verification | Application starts; **80 passed, 6 failed**; structure **0** differences; container rebuilt and started; warning "New behaviour without a test" (no test referred to `Game.get_move_count`). Status `verification_failed`. |
| Cause of the failures | The six new tests used 0-based coordinates; the requirements use 1-based ones (REQ-3 "row 1 column 1"). The counter worked, the tests were wrong. |
| Repair | CH-4 (kind `edit`, tests only, code diff approved): add 1 to every row and column, assertions and application files unchanged. **86 passed, 0 failed, structure 0**, container revalidated. `completed`. |
| Independent check | 4/4 counter checks in the browser (`showcases/01-tictactoe/evidence/acceptance/`; see the showcase README for the label caveat) |
| Remaining inconsistency | CH-3 stays `verification_failed` in the history; the final state is verified by CH-4. An AI candidate that loosened the assertions was rejected (showcase README). |

### Example 2: design-driven (BlockWorld 2D, CH-12, CH-16, CH-24)

Three changes of kind `design` ran the complete flow *design change → plan approved → design written → code diff
proposed and approved → code written → verification*. None ended `completed`, but each shows design-to-code propagation
and none introduced the remaining difference:

| Change | Design change | Code written (approved diff) | Tests | Structure |
|---|---|---|---|---|
| CH-12 | v8: `PageController` serves the game page as HTML at `GET /` | `blockworld_2d/controllers.py`, code v25 | 78 passed, 0 failed | 2 differences |
| CH-16 | v11: exactly one sun; UC-7 and the `GameClient` component text | `blockworld_2d/controllers.py`, code v29, smoke start passed | 78 passed, 0 failed | 1 difference |
| CH-24 | v14: refactoring, `PageController` assembles the page from four modules | 5 files (`client_core.py`, `client_render.py`, `client_shell.py`, `client_ui.py`, `controllers.py`), code v34 | 78 passed, 0 failed | 1 difference |

Files: `showcases/03-large-project/project/maintenance/changes/CH-12.json`, `CH-16.json`, `CH-24.json`. The version
log `project/.wingman/history.jsonl` records the matching design versions (v8, v11 and v14; author `architect`).
**Remaining inconsistency:** the differences persisted from earlier steps (the same count of 2, then 1, was already
reported by CH-10 and CH-11 (2), CH-15 (1) and CH-19 to CH-21 (1); INFERRED from those records), and the final one, `DayNightCycle.cycle_seconds`, was
closed by CH-30 (example 3). The status is `verification_failed` because the check counts any open difference.
**Does this prove the required behaviour?** It proves that a design change reaches the code under approvals and that
the tests still pass afterwards. Within the recorded BlockWorld histories no design-kind change ends `completed` with zero differences; that
case is closed by the composite (CH-12/16/24 followed by CH-30) and, as a single change, by the later live run in
[Tic-Tac-Toe CH-5](../../showcases/01-tictactoe/evidence/design-change/README.md).

### Example 3: code-driven drift and reconciliation (BlockWorld 2D, CH-29, CH-30)

| | |
|---|---|
| Detection | `…/changes/CH-29.json` (source `design_approval`, `rejected`): design v15 was approved while the code came from v14. Wingman reported "1 structural difference(s) remain between the code and design v15 (`DayNightCycle.cycle_seconds()` exists in the code but not in the design). The code cannot be kept as it is; request a code proposal instead." It refused to proceed. |
| Request | CH-30 (kind `code`): "`DayNightCycle.cycle_seconds` is implemented as a read-only property computed from the four phase durations (code); the design lists it as an attribute. Record the code structure in the design." |
| Artefacts | Design v16 by the `maintainer` ("Updated from code: added `DayNightCycle.cycle_seconds()` to the design"), code v39 ("Re-baselined after code-to-design update") |
| Verification | Docker runner, 78 passed, 0 failed, **structure 0**, deployment `validated`; status **`completed`** |
| Earlier instance | Design v9, "Updated from code: updated the values of enum BlockType; … ItemType" (author `maintainer`) after the enum edit CH-1 |
| Remaining inconsistency | None at the structural level. Behaviour inside methods is not compared. |

The drift record shows the whole arc (`project/.wingman/history.jsonl`, artefact `drift`, summaries "N items"): 3 differences
after design v10 was approved, 1 after CH-15, 5 after design v12, back to 1, and **0 from v92 on**.

### Example 4: a misleading status (Battleships, "persistent player statistics", CH-6 and CH-7)

Both are `verification_failed` with "Tests not run" (the `_api` preflight problem, section 3). The feature is evidenced
by `tests/report.json` (93/93 on the final code v21) and by the independent checks: statistics survive a container
restart (`showcases/02-battleships/evidence/`). A second case: BlockWorld CH-32 to CH-36 closed test gaps for REQ-42 to
REQ-54: CH-32 wrote tests (87 passed, 3 failed), CH-33 repaired three defective tests (90/90, `completed`), CH-34 was
rejected, CH-35 and CH-36 added unit tests (97, then 102/102, `completed`).

## 5. The Battleships preflight defect: root cause, fix, evidence (10 Dec 2026)

- **Root cause.** `local_roots()` in `backend/wingman/tools/preflight.py` knew only the first path component of a project
  file as a local module name. `tests/integration/_api.py`, imported as `from _api import …` in 26 test files (pytest puts a test
  file's folder on `sys.path`; `tests/conftest.py` adds it explicitly), was therefore an unresolved third-party import and a
  blocking issue. All 35 recorded preflight runs of the Battleships project contain exactly this one issue; Tic-Tac-Toe and
  BlockWorld contain none. `changes.py` calls `_run_tests` without `force`, so the change verification refused to run the
  tests ("Tests not run: …").
- **Fix.** `test_tree_modules(files)` adds helper modules and helper packages under `tests/` to the local names for imports made
  by tests only. A name that a declared requirement or an installed distribution provides stays third-party (a helper called
  `requests.py` does not hide a missing `requests`); application code importing `_api` is still reported; unknown modules and
  declared-but-not-installed dependencies are still reported. No `sys.path` handling was added.
- **Regression tests** (`backend/tests/test_preflight_local_helpers.py`, 12 tests): helper module, helper package and helper directly under
  `tests/` are local; installed dependency fine; unknown and not-installed dependencies still blocking; underscore names are not
  local by themselves; no exemption for application code; helper does not shadow declared or installed distributions; the
  real Battleships sources. Run against the unfixed `preflight.py`, 8 of the 12 fail (the shared fixture contains the
  `_api` pattern); with the fix all 12 pass.
- **Replay on the recorded project (EXECUTED 10 Dec 2026, read-only):** `analyse()` on the real Battleships sources with a probe
  rebuilt from the recorded `tests/preflight.json`: unfixed code `ok = False`, blocking `[('unresolved', '_api')]`; fixed code
  `ok = True`, no blocking issue. (The probe is reconstructed, not a new Docker probe.)
- **The tests themselves** (EXECUTED 10 Dec 2026): a copy of `showcases/02-battleships/project/app` run with plain `pytest` outside
  Docker (`backend/.venv`, which has fastapi, httpx and pytest): 93 passed. So `_api` resolves at run time and the 93 tests run;
  this is not the Wingman sandbox path.
- **What this does not show.** It does not show that the twelve historical changes would have completed: with the blocker removed,
  their tests, drift and generated edits would still have to pass, and the recorded results stay as they are. A Docker-based
  re-verification of a Battleships change was not run.

## 6. Other causes of `verification_failed` and what is still limited

BlockWorld's 24 `verification_failed` changes have causes that the preflight fix does not touch: ten 120 s timeouts, ten changes where
tests passed but drift from the design remained, three real test failures (test defects) and one "no tests yet" (section 3). Open
limitations: structural drift only; a design-kind change that ends `completed` with no remaining difference is not in the recorded
BlockWorld histories (it is in the separate live run CH-5); whole-file replacement by the model (CH-17 truncated); one model.

**Evidence status per direction:** requirement-driven: Tic-Tac-Toe CH-3/CH-4 (complete, verified end state). Design-driven:
Tic-Tac-Toe CH-5 ([records](../../showcases/01-tictactoe/evidence/design-change/README.md), `completed`), and earlier BlockWorld CH-12, CH-16, CH-24 (propagation under approvals, tests 78/78, residual differences that predate them) plus CH-30. Code-driven:
BlockWorld CH-29/CH-30 (drift detected, reconciled, `completed`, drift 0).

**Update: the design-driven gap is closed by Tic-Tac-Toe CH-5** ([records and report](../../showcases/01-tictactoe/evidence/design-change/README.md)): a design change (new public `Game.cell_at`;
`PageRenderer` no longer reaches into `Game`'s private board) went through plan approval, code-diff approval and verification and ended
`completed` (design v9, code v11, 86 passed, structure 0, deployment validated, 4 model calls, 0.013 USD). The approvals are the operator's, not a human
developer's. The paragraph below is the demonstration that was proposed beforehand and is kept for the record.

**Proposed demonstration (before the run).**
- *Experiment:* `showcase.py clone showcases/01-tictactoe workspace --name "C2 design demo"`; in the clone, change the design
  through the Change Studio (for example add a `Game.last_move` attribute and a method to the `Game` class), approve the plan, let the
  Developer propose the code diff, approve it, and read the verification and drift scan. The original showcase stays untouched.
- *Calls and cost:* the recorded design-kind changes used 4 to 6 model calls; at the Tic-Tac-Toe average (78 calls for 0.29 USD) that is
  about 0.02 USD. Tests would run in the Docker sandbox (no extra model cost).
- *Risks:* the model may return invalid output (BlockWorld CH-13 and CH-23 failed this way) or leave a structural difference, in which case the
  result is another `verification_failed` that must be reported as such; the clone is disposable, so no existing artefact is at risk.
- *Criterion:* C2 (design to code). *Worth doing before submission?* Moderately: it would replace a composite of three changes plus CH-30 by one
  clean example, but a failed attempt adds nothing and the existing chain is already documented honestly. Recommended only if time remains
  after the commit, push and access checks.

## 7. Limitations (stated plainly)

- Of 36 BlockWorld change requests, 4 are `completed`; Battleships has none. The final applications work according to
  the independent checks, but the change history is noisy.
- Several statuses reflect verification infrastructure (`_api` preflight, 120 s timeout), not application quality.
- Drift detection is structural. A behavioural difference between design text and a method body is invisible to it.
- Whole files are returned by the model in a change; CH-17 (BlockWorld) came back truncated and was rejected.
- Real-model change quality was measured only with one model on three projects.
