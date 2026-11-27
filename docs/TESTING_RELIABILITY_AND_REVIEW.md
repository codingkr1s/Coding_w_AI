# Trustworthy tests, safe repairs and the AI design re-review

This document follows a real TaskFlow run that went wrong:

1. 55 tests ran; 43 passed and 12 failed.
2. The Tester misread the evidence and proposed a repair. It was applied, and the next run was worse: 36 passed and 19 failed.
3. Further repairs removed `OutputFormatter`, so pytest could no longer import a test module.
4. The UI then reported "1 of 1 tests did not pass", and "Open affected code" opened the test instead of
   `taskflow/services.py`.

These are the changes and the reasons for them.

## 1. Test collection is not test failure

pytest reports a test module it cannot import as **one** error entry, and by default it then stops the whole session.
Wingman now handles that case as follows:

- **Runs every importable module.** Tests run with `--continue-on-collection-errors`, so one unimportable module no
  longer stops the rest (`tools/sandbox.py`). Each test's captured output is kept (`-o junit_logging=all`).
- **Counts the error separately.** `models.code.is_collection_error` recognises the entry. `TestAnalysis.summary` reports:
  - `collection_errors`: the number of modules that could not be imported;
  - `total` and `executed`: the tests that actually ran;
  - `previous_collected` and `previous_version`: the last earlier run that collected tests. This is history, not the
    current suite.
- **Says so in the headline.** It reads "Test collection failed …", never "1 of 1 tests did not pass". P5 shows "Modules
  not collected" as a statistic of its own.
- **Never claims a requirement as verified or untested.** When collection failed, a requirement without results is
  `blocked_infrastructure`: its tests may be in the module that did not load.

## 2. Where to look

`FailureGroup.locations` lists, by role, only files that exist in the project. Paths are never built from traceback text.

| Role | Meaning | Example |
|---|---|---|
| `observed` | where the failure surfaced (for a collection error: the importing test module) | `tests/unit/test_formatter.py` |
| `expected_source` | the module that should provide a missing symbol, or a missing project module | `taskflow/services.py` (`OutputFormatter`) |
| `raising` | the application frame that raised | |

These cover `cannot import name`, `module … has no attribute`, a missing project module, and application frames.

P5 shows one button per location: "Open the importing test", "Open the source module", "Open the raising code".
"Open affected code" prefers the expected source module.

## 3. Diagnosis: code defect, test defect, or ambiguity

- **Deterministic hint (`failures.layout_hint`).** When the asserted text is in the output but not in the part the test
  checked, the group gets a hint: for example, `pending` is printed on another line than the title the test looks at.
  The certainty becomes "possible". The hint is an observation, not a verdict.
- **More evidence for the Tester.** It now gets:
  - the source of the failing tests;
  - the deterministic groups with their hints and locations;
  - the requirements, the design contract and the source files.

  It classifies the failure as one of: `code_defect`, `test_defect`, `requirement_ambiguity`, `collection_error`,
  `environment`, `design_inconsistency`, `multiple_causes` or `insufficient_evidence`. Each cause lists the expected
  result, the actual result, what the requirement says, the reasoning and a confidence.
- **The requirement decides.** If the acceptance criterion prescribes the one-line layout, it is a code defect;
  otherwise the test is too strict.
- **Scope.** A code repair may change source files only. A test correction may change test files only. Anything else the
  model returns is dropped from the proposal and listed as such.
- **Several causes, one kind of change per proposal.** With `multiple_causes` the scope comes from the causes the Tester
  classified as code or test defects and from the files it actually proposed (`diagnosis_scope`). A code repair and a
  test correction are never combined. When the model proposes both, the more confident cause wins (code on a tie) and
  the rest is set aside. The proposal is validated against the tests of that cause only. It names the failure groups
  it leaves open (`open_groups`), and every proposal without a file says why (`note`).
- **One group at a time instead of repeating.** The Tester can be asked about a single failure group
  (`POST /tests/diagnose` with `group_keys`). Two kinds of request are not sent again for the same groups and the same
  code version, because the evidence is unchanged:
  - one that already has an open proposal;
  - one that already ended without a file.

  The developer is pointed to the narrower question instead. A rejected proposal does not block a new diagnosis.

## 4. Repairs are validated before they can be applied

`tools/repair_validation.py` handles each proposal in three steps. The project directory is only copied, never written.

1. **Static checks** (no run): syntax; public symbols the change removes while other files use them; tests removed;
   tests that lose requirement markers; tests with fewer assertions (a note, since a justified test correction may do
   that); files outside the scope.
2. **The test suite on a temporary copy**, in the existing sandbox. That is Docker, or the unsandboxed runner only when
   explicitly allowed. It covers collection, imports and start-up as the tests exercise them.
3. **Comparison with the baseline**, test by test. The baseline is the latest run, and only if it is valid for the current
   code by content.

| Outcome | Meaning | Normal apply |
|---|---|---|
| Validated improvement | at least one failing test passes; nothing regressed, disappeared or got skipped | yes |
| No demonstrated improvement | nothing better, nothing worse | no |
| Regression detected | a passing test fails, is skipped or is missing, or a blocking static finding | no |
| Tests cannot be collected | the candidate makes a module unimportable, or does not compile | no |
| Validation blocked | no sandbox, or the run did not finish: unverified | no |
| Evidence not comparable | no run for the current code | no |

A count that only improves because tests were deleted, skipped or became uncollectable is never an improvement.

The proposal records:
- `base_hashes`: the files the diff was made against;
- `validation`: with its own code version and fingerprint.

`Apply` is refused, by the API (409) and by the job, in these cases:
- a file changed since the proposal was made;
- the validation belongs to an older code version;
- the outcome is not an improvement.

The only exception is a written override reason (at least 10 characters in the UI). It is recorded in the change log and
does not make the tests green; they run again after applying.

Diagnosis and validation are automatic. Validation makes no AI call, but it runs the tests. "Validate again" re-runs it.
The repair-attempt limit (3) is unchanged.

## 5. History and recovery

- Every proposal is a version of the `proposal` artefact. `GET /repairs` lists them, newest first, each with:
  - its status (`proposed`, `validating`, `validated`, `applied`, `rejected` or `superseded`);
  - its validation outcome and any override.
- Applying stores the files before the repair (`before`) and their hashes afterwards (`applied_hashes`).
- **Restore** (`POST /repairs/{id}/restore`) puts back `before`, but only if the files are unchanged since. If newer work
  exists it refuses and names the files. A restore:
  - creates a new code version;
  - marks tests and deployment stale;
  - records a change;
  - re-scans drift.
- Repairs applied before this change have no `before` snapshot. Use the P4 file history or the Change Studio for them.

## 6. AI design re-review (P2–P3, Review & refine)

- `ReviewReport.ai_design_version` and `ai_reviewed_at` record which design version the AI review examined.
- Rule checks always run on the current design. Revisions without a new AI review carry the AI findings forward,
  labelled for their version.
- The Review tab shows "AI review based on design vX; current design vY" and a **Re-run AI review** button, marked as one
  AI call that uses the budget. It is disabled while the agents work, which prevents double requests, and when the
  budget blocks AI calls.

`POST /design/rereview` makes one reviewer call. The call includes the earlier AI findings, and the reviewer gives an
explicit verdict for each one (`still_open`, `resolved` or `uncertain`). `tools/review_reconcile.py` then decides:

| Result | When |
|---|---|
| still open | reported again (same category and elements, or a near-identical message); keeps its id, so no duplicate |
| new | only in the new review |
| superseded | every design element it names is gone from the current design |
| resolved | the reviewer's explicit re-check says resolved; labelled as an AI judgement |
| uncertain | not reported again, without a resolved verdict, elements still present; an error is shown as a warning |

- **Never "fixed" by omission.** A finding that is simply not reported again is never considered fixed.
- **Closed findings stay visible.** Resolved and superseded findings appear under "Closed by AI re-reviews".
- **Design changes during a review.** If the design changes while a review runs, the result stays a review of the
  version it examined, and the UI offers a fresh one.
- **Failures change nothing.** A failed call (provider or budget) leaves the previous review untouched.

The re-review never changes:
- the design;
- its approval or phases;
- the code;
- the Change Studio.

To fix an approved design, use the tracked Change Studio path.

## 7. Assistant

The Assistant reads the same state (see `docs/ASSISTANT.md`):

- **Collection failures** are stated as such ("not failed tests and not the size of the suite"), with the previous count
  as history.
- **Locations and hints** are labelled as observations.
- **The repair proposal** is shown with its status, validation outcome, regressions and static findings, and with "a
  proposal is not a fix".
- **The design review's freshness** is included (AI review of vX versus current vY), together with what the last
  re-review closed.

## Tests

| Area | Where | What it covers |
|---|---|---|
| Repair safety | `backend/tests/test_repair_safety.py` | The TaskFlow sequence on a real miniature app with a real pytest suite. Stage 1: baseline and layout hint. Stage 2: regression. Stage 3: `OutputFormatter` removed means collection failed, and one collection error is one module. Stage 4: a test correction is validated. Stage 5: a code fix is a validated improvement. Plus: syntax, deleted or unmarked tests, scope, no baseline, no sandbox, and the Wingman workflow (blocked apply, dropped test edits, apply then restore, restore refusing newer work, stale base). |
| Re-review | `backend/tests/test_design_rereview.py` | Version stamp, superseded, kept id, uncertain, resolved verdict, no duplicates, approved design unchanged, concurrent revision, failed call, budget, no design. |
| Assistant | `backend/tests/test_assistant.py` | Collection failure with the source module; stale AI review. |
| Frontend | `frontend/src/lib/repairs.test.ts` | Collection lead, location actions, apply only after a validated improvement, review freshness. |

## Limits

- **Validation runs the full suite.** On a large suite this takes as long as a normal run. There is no targeted-only mode.
- **Only what the tests exercise.** The comparison sees only what the tests exercise. A repair can still be wrong where no
  test looks.
- **Re-review quality depends on the model.** Its `resolved` verdict is a judgement. Uncertain findings need a human.
- **Older repairs have no restore.** Repairs applied before this change have no stored `before` state.
