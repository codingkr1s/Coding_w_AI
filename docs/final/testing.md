# P5 Testing and acceptance-criterion evidence (workstreams B and E)

Specialist A. No real model call was made: everything below used the mock provider, deterministic analysis, copies of the
real projects and Docker.

## Audit and root causes

| Issue | Existing implementation | Status before | Root cause (evidence) |
|---|---|---|---|
| E1: "0/57 acceptance criteria with passing evidence" while 20/20 requirements had linked tests | `pyast.criterion_markers`, `testquality.analyze` (criterion rows), `@pytest.mark.criterion` in generated tests | Reproducible from the recorded history | **The markers were correct.** The real suite marks all criteria (60/60 on code v9). In the real history, the run `testrun/0003` was on code v4. Code v5 and v6 differ from v4 **only** in the six deployment files (checked on `.wingman/history/code/0004.json` against `0006.json`). Requirements v1 had exactly 57 criteria. `status_of` compared version numbers, so every linked criterion became `stale`, and 0 were "passing". This is fixed by the content-based evidence currency (`tools/evidence.py`, main agent), which P5 now uses everywhere. |
| B2: "No test run yet" after 10 files were generated | `TestsView` showed only an empty state until a report existed | Reproducible | The view only read `testrun`; there was no read model for the tests that exist. |
| B5: "54 distinct causes" | `tools/failures.py`: one group per normalised signature; assertions are never merged | Wording problem | A group is not an independent root cause. Groups whose key is deterministic evidence (same missing module, same raising frame) were not distinguished from message-only groups or single failures. |
| B6: "The test uses the application wrongly: AttributeError" | `classify`: any `AttributeError`/`TypeError` raised in the test body was put in `test_quality` | Reproducible | A heuristic presented as a fact. `'NoneType' object has no attribute` usually means the application returned `None`. |
| B7: "All test results (72)" as an empty collapsed panel | `<details>` closed by default | Reproducible | Layout. |
| B8: old failures dominate during a new run | Phase banner only | Reproducible | Nothing marked the previous report as history while a job was running. |
| E3: blocked criteria shown as failed | Criterion `status_of`: any `error` counted as failed | Real gap | A setup error (missing jinja2) is not evidence against the behaviour. Requirements already had `blocked`, criteria did not. |
| E5: mutation display | killed / survived / timeout (caught) / error / invalid and reviewed-equivalent are all shown; no score without judged mutants | Mostly fine | Errored and invalid mutants were not mentioned in the summary, so they were silently excluded from the denominator. Now stated. |

## What was implemented

### Backend
- **`tools/failures.py`, `models/testing.py`**:
  - every `FailureGroup` has a `certainty` (confirmed / likely / possible / unclear) and a `sharing` (shared / probable / individual);
  - the summary counts `shared_causes`, `probable_shared` and `individual`;
  - the headline says "N failure groups: … shared cause(s) (confirmed by evidence), … individual failure(s)" instead of "N distinct causes";
  - a `NoneType` AttributeError in the test body is now an `unknown` group, certainty *possible*, whose explanation names both possibilities; the Tester can still be asked;
  - other contract errors in the test body are "Possible test/contract mismatch";
  - environment-looking errors (OperationalError, …) are "likely".
- **`tools/testquality.py`, `models/verification.py`**:
  - criterion status `blocked`, when linked tests failed before reaching the behaviour (same `could_not_run` rule as requirements);
  - `results` lists the outcome per linked test, with parametrised variants merged and the worst outcome kept;
  - a criterion whose tests were all skipped is `not_run`;
  - the stale state comes from the evidence currency (`_evidence_version`).
- **`tests_authoring.py`** (new; routes registered with one line in `api.py`):
  - `GET tests/inventory`: test modules from the manifest plus unrecorded `tests/test_*.py`. It gives the AST test count (parametrised tests count once and are flagged), requirement and criterion markers, the category from the path, the origin, and how many criteria and functional requirements are marked. Nothing is run.
  - `GET tests/file?path=tests/...`: serves only files under `tests/`.
  - `POST tests/draft/preview`: validates and returns the exact unified diff. It writes nothing. Validation checks:
    - the path must be `tests/…/test_*.py`, and the guarded writer path checks apply;
    - the module must parse and define a test;
    - markers must name existing requirements and criteria in range;
    - pytest must be imported when used.
    It also warns when a test has no requirement marker.
  - `POST tests/draft/apply`:
    - rejected unless the file still has the previewed sha (409);
    - writes through `_store_files`, with kind `test`, origin `developer-edit`, and requirement ids taken from the markers;
    - records `test_added` / `test_edited` with snapshots;
    - marks the tests phase stale.
    The developer then runs the tests. Application code can never be written on this path.
  - `POST tests/targeted {criteria}`: builds a request text that names the criteria and opens the **existing** Change Studio `tests` change. There is no second generation pipeline.
- **`changes.py` `_analyze_tests`** (small insertion):
  - when the request names criteria (`REQ-3#2`) or requirements, only those gaps reach `Tester.improve_tests`;
  - if the selected criteria have no gap, the plan closes without an AI call.

### Frontend (Wingman design kept: same tokens, cards, badges, Drawer, GateDialog, CodeBlock, DiffView)
- **`TestsView.tsx`**:
  - one **stage line** derived from backend state, using the job label, phase, report, currency and proposal. The stages are:
    - no tests yet;
    - writing tests;
    - tests written, not run yet;
    - checking the environment;
    - running;
    - analysing failures;
    - repair proposed;
    - applying;
    - failed;
    - all passed;
    - out of date;
    - passed (result reused).
    It also shows file and test counts, the run's code version, the current code version and the next step.
  - Banners:
    - running: "the results below are from the previous run … shown as history" (dimmed);
    - stale: the currency reason, naming the changed files;
    - reused: the equivalence reason.
  - "Regenerate tests" asks first, listing the files it replaces and saying that files edited by hand are kept.
  - Failure groups:
    - a summary line plus category filter chips;
    - the 5 most important groups first, then "Show all N groups";
    - per group: category, sharing and certainty badges, with evidence on demand;
    - during a run they collapse under "Failure groups of the previous run".
  - Tabs:
    - **Results** (default after a run): the result browser;
    - **Criterion coverage**: the coverage grid;
    - **Test files** (default before a run): the test files list.
- **`testing/ResultsBrowser.tsx`**:
  - outcome filters with counts, search, and a requirement filter;
  - grouped by file, failing files and failing tests first;
  - paged at 60 rows, with tracebacks only on expand.
  - It is visible without opening anything.
- **`testing/CoverageGrid.tsx`**: requirement × acceptance-criterion cells in six separate states (passing / failing / blocked / out of date / not run / no linked test).
  - It has a legend with counts and never merges them into a percentage.
  - A dot marks a link inferred from wording only.
  - Clicking a requirement shows each criterion, its marked tests with outcomes, and the requirement-level state.
  - From there the developer can tick open criteria and choose "Ask the Tester for tests (n)". A gate dialog explains that the request makes one AI call and opens a reviewed change in Changes.
  - "Write a test for this criterion" opens the editor with a template that calls `pytest.fail(...)`, so an unfinished test can never count as passing evidence.
- **`testing/TestFiles.tsx`**: lists the modules with counts, the tests and their markers. "Open" shows a file in the P4 `CodeBlock` viewer, and "Edit this file" opens it for editing.
- **`testing/TestDraftDrawer.tsx`**: the path, a code editor, then "Check and show the diff" (errors, warnings, diff), then "Apply this diff". Apply works only for the exact previewed content.
- `lib/testing.ts`: added `testingStage`, `CERTAINTY`, `SHARING`, `groupSummary`, `CRITERION`, `criterionCounts`, `openCriteria`, `filterCases`, `byFile`, `outcomeCounts` and `testTemplate`, all pure functions with tests.
- `lib/testingApi.ts`: the endpoints above. `types.ts` and `types-v2.ts` gained optional fields only.
- `VerificationView.tsx`: maps the criterion `blocked` state, and the mutation summary now states how many mutants were not judged.

## Tests

| Suite | Result |
|---|---|
| `backend/tests/test_test_authoring.py` (new, 9) | Covers scenario 1 (inventory before a run), scenario 4 (manual add: preview writes nothing, stale sha refused, applied file recorded, run produces evidence, criterion `passed`), the refusal of application code, broken modules and unknown markers, scenario 5/13 (only the selected gap reaches the Tester, a spy on `improve_tests`, only `tests/` files), covered criteria (no AI call), E1 regression (a deployment-only version keeps criterion evidence; a behaviour change makes it stale), criteria `blocked`, and the API. **9 passed.** |
| `backend/tests/test_failures.py` (+3 tests, 1 extended) | The NoneType case is not a test defect; a contract mismatch is only "possible"; the shared-cause wording. **31 passed.** |
| Related suites: `test_test_quality`, `test_verification`, `test_failures`, `test_insights`, `test_observability`, `test_changes` | **72 passed.** |
| Frontend `npm test` (node:test) | **103 passed**, including 4 new P5 tests. |
| `tsc --noEmit` | No errors in P5 files. At the time of the last check, `BlueprintView.tsx` had type errors from another workstream in progress. |
| Browser: `frontend/scripts/p5-testing-check.mjs` (Edge, mock server on copies) | **41/41 checks passed**: scenarios 1, 2, 3, 4, 5/13 and 6, stale explanation, axe (no serious or critical issues) in light and dark on results, coverage and failure groups, and no horizontal scroll at 1440/1280/900. Screenshots are in `docs/ux/p5-testing/`. |

`frontend/scripts/test-diagnosis-check.mjs` (earlier work) was updated to the new wording: "failure groups", and requirement states shown in the coverage view. It was not re-run, because it needs the `library-synth` and `library-badpkg` copies and Docker image builds.

## Risks and limitations
- **Parametrised tests in the inventory**: a parametrised test counts once in the inventory; its variants are only known after a run. The UI says so.
- **Unproven link quality**: a manual or AI test is linked to a criterion only through the developer's or Tester's marker. Wingman checks that the marker names a real criterion, not that the test checks it well (the review is the diff, plus mutation testing).
- **Full-suite runs**: "Run tests" runs the whole suite. There is no single-test run, which keeps one evidence model (one report per code state).
- **Targeted AI tests**: they reuse the Change Studio flow, so review, approval and the verification run happen in Changes, not on the P5 page.
- **Reports without fingerprints**: for reports written before fingerprints existed and with an unchanged code version, a file edited **outside** Wingman is not detected by the currency helper (it returns "current"). Edits made through Wingman mark the phase stale, which the page shows. This needs a small change in `Orchestrator._currency` (main agent's code): compare disk hashes with the manifest when the versions are equal. Reported, not changed.
