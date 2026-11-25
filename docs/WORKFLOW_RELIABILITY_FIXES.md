# Workflow reliability fixes: design → code → tests

What changed after the Sports Booking Manager incident (25 Nov 2026), why, and where. The tests that cover it are
listed at the end.

## 1. Root causes we confirmed

The evidence comes from `workspace/sports-booking-manager/.wingman`: events, history, testruns 6–10, proposals 1–6,
and CH-3/CH-4.

| # | Root cause | Effect in the incident |
|---|---|---|
| R1 | A design revised with "Ask the Architect" (`_fix_design_issues`) is saved directly. `_approve("design")` then only marked the code stale. It created no tracked change and pointed to "the Maintenance tab". | Changes was empty and Maintenance showed nothing actionable. The user regenerated the whole application (8/8 files). |
| R2 | `_approve` did not rescan drift. Maintenance kept drift v22 ("0 items, in sync") from design v6, so the "Resolve as tracked change" button stayed hidden. | A stale "in sync" was shown for design v7. |
| R3 | `write_entrypoint` wired `__main__.py` from the design skeleton only. The controllers call had already generated `CliController.__init__(db_path)`, and `__main__` called `CliController(customer, court, booking)`. The AST conformance check passed; no start check existed. | Every CLI call crashed: 59/75 failures, then 92/120 (51 and 84 direct `TypeError`, 8 downstream). |
| R4 | A full regeneration overwrote an accepted repair: `__main__.py` came from Tester proposal 2, which had fixed the same defect class. | A repaired defect came back. |
| R5 | Every assertion failure was its own failure group, even when all of them contained the same crash of the application process. | 59 "independent" failures. "Regenerate tests" looked plausible. |
| R6 | Full test regeneration overwrote same-named files and left the others in place. | 120 tests, about 45 of them duplicates of kept files. |
| R7 | "Verified by tests" meant only that the regression suite passed. | CH-4 added `get_active_booking_count` and nothing tests it. |

The CH-4 path (Change Studio → `_propose_code` → gate 2) worked correctly. The fixes route the Architecture path into it
instead of building a second mechanism.

## 2. Before: Architecture approval vs. Change Studio

- **Change Studio (CH-4):** `create_change` → `_analyze_design` → gate 1 writes the approved design → `_propose_code`
  (affected modules only) → gate 2 (`_apply_change_code`: version, file SHA and snapshot checks) → `_verify_change`.
- **Architecture (incident):** `_fix_design_issues` → `_save_design` → `_approve` → `code=stale`. Nothing else
  happened. The UI offered "Changes" (empty) or "Regenerate".

## 3. After: the unified continuation (`changes.py`)

When `_approve("design")` runs and code exists that was built from another design version,
`_continue_after_design_approval` does one of three things:

- **Same version:** nothing changes; the code is current.
- **Same content under a new number:** the manifest records the new design version (`project.put`, no new code
  version). The code stays current.
- **Different content:** `_continue_design` creates or reuses ONE ChangePlan.
  - Fields: `kind="design"`, `source="design_approval"`, `design_from`/`design_to`, `proposed_design=None`. The
    approved design is authoritative and is never proposed again.
  - `_analyze_continuation` runs without AI:
    - `design_diff(design_from, design_to)`, which also detects changed method descriptions and decisions;
    - `_plan_impact` from that diff;
    - files of removed classes from the old module map;
    - the AST drift against the approved design.
  - `resolution_options` are `propose_code` and `keep_code`.
  - Gate 1, "Request the code proposal", writes nothing:
    - `propose_code` → `_propose_code`, one Developer call;
    - `keep_code` → `_keep_code`, accepted only when the structure matches.
  - Gate 2 is the unchanged `_apply_change_code`, followed by `_verify_change`.
  - Rejecting it keeps the approved design; the code stays out of date (`update_required`). The update can be
    created again from the Code page with `POST /changes/continue-design` (no AI).

**Idempotency**

- The same transition (same `design_to`, `design_from` and code version) reuses the open plan without re-analysing
  it. Repeated approval clicks, refreshes and retried requests therefore create nothing new.
- A newer approved design re-analyses the same plan. A diff that was already proposed is discarded with a recorded
  step, never moved to another version.
- `_set_code_changes` records `code_design_version`. `_apply_change_code` refuses (status `conflict`) when the design
  changed after the diff was made.
- A full regeneration, or a change that updates the code, closes open continuations as "Superseded"
  (`_close_continuations`).
- Design changes made in the Change Studio (CH-4 style) never create a continuation, because they do not go through
  `_approve`.

## 4. How an incremental code update is triggered

1. Approve the design in Architecture. No AI call and no file write happen. Chat, Architecture, Code and Maintenance
   show "Design vX approved · code update pending (CH-n)" with **Update affected code**. The button opens exactly that
   plan (`sessionStorage wingman-open-change`).
2. In Changes, choose **Request a focused code proposal (1 AI call)** (with a confirmation dialog), or **Keep the code
   as it is**.
3. Review the diff and apply it. Tests, the start check, drift and deployment revalidation run afterwards.

## 5. Existing tests are kept

- Code changes, whether by continuation, Change Studio or repair, never write tests. A test re-run is the default.
  New tests are written only for added requirements (`tests_to_write`), or on request through Criterion coverage or
  a `tests` change.
- **Full regeneration (`_generate_tests`)** first sorts every recorded test file into one of three groups
  (`_test_fates`):
  - `generated`: replaced by the new suite, or retired;
  - `hand_edited`: kept, and never overwritten;
  - `change_test` (`test_ch_N.py`): kept.
- Generated files the new suite no longer contains are moved to
  `maintenance/retired-tests/code-v<N>/` (restorable) and removed from `app/` and the manifest. Two suites never run
  side by side.
- The tester message and the `regeneration` payload list what was added, replaced, retained and retired. They also
  list tests per requirement before and after, requirements with fewer or no tests, and kept change tests that are
  probable duplicates (shown, not deleted).
- `GET /tests/regenerate-preview` feeds the confirmation dialog. When the last run failed, the dialog advises
  diagnosis first. While failures exist the button is de-emphasised.
- **Failure grouping (`tools/failures.py`):** an assertion whose message embeds a Python traceback of the application
  process (`CompletedProcess(...)`) is grouped by that exception as `app-crash:<type>:<message>`, category
  `application`, action `diagnose_code`.
  - The headline says "one application crash explains N of them".
  - On the historical testruns 7 and 8 this turns 59 and 92 failures into 1 shared cause (51/84 tests) plus the 8
    downstream failures.

## 6. Entry-point compatibility (`tools/wiring.py`, `tools/smoke.py`)

- **Real signatures:** `write_entrypoint(..., implemented, notes)` receives `interface_summary` of the generated
  layers (constructors and public functions/methods with parameters) and the Developer's info notes. Where these
  differ from the design skeleton, the generated code wins.
- **Static call check (`check_calls`):** looks for calls between project modules that cannot bind to the generated
  signature: too many positional arguments, a missing required argument, or an unknown keyword.
  - Skipped as undecidable: `*args`/`**kwargs`, decorated classes (dataclasses), non-project bases, and attribute
    calls on objects.
  - After generation there is one targeted repair round, `dev.revise` on the calling file only. Remaining issues
    become blocking deviations `wiring:<file>:<line>`, which block approval.
  - `_scan_drift` recomputes them from the current files, so a later fix clears them.
- **Start check:** runs after a full generation and after every applied code diff of kind design, requirement, code
  or bug.
  - CLI: `python -m <pkg> --help`. ASGI: import the configured `module:app`. Other application types are
    `not_checked`, never a pass.
  - Runs in the Docker sandbox: `--network none`, `--cap-drop ALL`, read-only root, uid 65534, memory/CPU/pid
    limits, 30 s, argv without a shell, temporary copy without `tests/`.
  - The unsandboxed local runner is used only with the explicit `WINGMAN_ALLOW_UNSANDBOXED=1`, the same as for
    tests.
  - Categories:

    | Category | Meaning | Effect |
    |---|---|---|
    | `application` | traceback in the project's own code | blocks |
    | `dependency` | third-party import missing | environment |
    | `timeout` | did not finish in time | inconclusive |
    | `sandbox` | Docker not available | environment, not checked |

  - The result is stored as `CodeManifest.smoke` and on `Verification.smoke`.
- **Repair provenance:** files with `origin == "tester"` that are unchanged on disk are accepted repairs.
  `_generate_code` keeps them unless `replace_repaired` is set, lists them in `manifest.preserved`, and checks the
  calls into the new code against them.
  - `GET /code/regenerate-preview` shows them as "Accepted repairs at risk", with an opt-in to replace them.

## 7. How "stale" and "verified" are determined

- **`alignment_of(project)`**, returned by `GET /api/projects/{id}` and `GET /maintenance`, is the one source for
  every page:
  - `code_state`: `current | update_pending | awaiting_code_approval | update_required | none`. It compares the
    manifest's `design_version` with the approved design version.
  - `pending_change`;
  - `drift.current`: true only when the stored scan compared the current design and code versions
    (`DriftReport.code_version` is new).
  - `smoke`.
- **Drift is rescanned** for every new design version (`_save_design`) and every new code manifest version
  (`_save_manifest`). It is deterministic and needs no AI.
  - `_scan_drift` reports Maintenance as "review" when the code was built from an older design, even if the structure
    matches.
  - The UI shows "Scan required" for a scan of other versions and never shows an old "in sync".
- **Verification:**
  - `_verify_change` records `new_symbols` (public classes, methods and functions the change added, from AST
    before/after) and `untested_symbols` (those no test file names).
  - `outcome` returns the new state `regression_passed` ("Regression passed · new behaviour untested") instead of
    "Verified by tests".
  - A name match is a weak signal; its absence is a reliable one.
  - A failed start check fails verification.

## 8. Safety and approval boundaries (unchanged or tightened)

- No source file is written before gate 2. Approving a design makes no AI call and writes no file. The Developer is
  called only after an explicit request.
- Version checks (requirements, design, code) at gate 1, version and per-file SHA checks at gate 2, and the new
  design-version check at gate 2.
- Snapshot and restore are unchanged. Rejecting a continuation never deletes the approved design.
- Guarded writer, path validation, sandbox limits, the origin guard and secret isolation are untouched.
- Network loss: `api.request` turns a fetch failure into "Wingman did not answer … reload to see the current state
  before repeating". The SSE stream reloads the project state on every (re)connect. Approvals are idempotent: the
  status precondition plus `BusyError`.

## 9. Remaining limitations

- Behaviour inside methods is still only evidenced by tests. `keep_code` checks structure, not behaviour.
- The wiring check is static. Calls through attributes (`self.service.do(x)`), dynamic factories and `*args` are not
  checked. The start check covers only CLI `--help` and ASGI import, not request handling or interactive input.
- "Untested symbol" is a name search in test files. It cannot prove that a test exercises the behaviour, only that
  nothing names it.
- Repair protection covers Tester-origin files. Files changed by tracked design changes (`maintainer`) are regenerated
  from the design, which already contains those changes. Pure code edits made through an `edit` change are not
  protected unless they were made by hand (hand edits are conflicts as before).
- Retired tests are restorable from `maintenance/retired-tests/`, but not with a one-click button.
- With the mock provider the Developer returns no diff, so the browser check ends at the honest "no change proposed"
  state. The diff gate itself is covered by backend tests with a deterministic fake Developer.

## 10. Regression tests

- `backend/tests/test_workflow_reliability.py` (26 tests) covers:
  - one continuation per approval, including repeats and a newer design;
  - two gates and a one-file diff with all other hashes unchanged;
  - rejecting a continuation, `keep_code`, restart persistence, and supersession by regeneration;
  - no continuation for Change Studio changes;
  - current drift, and old drift not shown as current;
  - static wiring: the exact incident fixture, plus keywords, missing and undecidable cases;
  - generation blocked by incompatible wiring, and a repair round that fixes it;
  - the start check: supported types, categories, sandbox flags, and a crashing CLI on the local runner;
  - an accepted repair kept or replaced on request;
  - 59 failures reduced to one shared cause;
  - test regeneration retiring old files, keeping change tests and reporting duplicates;
  - code changes that do not touch tests, and a diff refused for another design version;
  - the HTTP flow including the 422 validation.
- Frontend:
  - `src/lib/alignment.test.ts`;
  - additions to `src/lib/changeflow.test.ts`;
  - browser check `scripts/workflow-reliability-check.mjs` (approve in Architecture → banner → change → proposal gate
    → Code/Maintenance/Tests states). It covers 1440/1280/900 px, light and dark, axe, and keyboard focus/Escape, on
    a mock-mode server.
