# Workflow audit fixes (B1–B10)

The user-workflow audit (25 Nov 2026) compared alternative entry points for the same intent and found ten defects:
1 high (P1), 7 medium (P2), 2 low (P3). This document records the root causes, the fixes and their tests. It follows
on from `WORKFLOW_RELIABILITY_FIXES.md`, which covers the Architecture → Change Studio continuation.

## Shared root cause behind B1 and B2: code provenance moved on every manifest save

`_save_manifest` used to set `design_version` and `requirements_version` on every new code version. A test fix, a
deployment repair, a test file or a declared dependency therefore made code built from an older design count as
"current", and erased the requirements baseline. Two consequences:

- After a P1 requirements change, the code update had no requirements baseline left to diff against.
- A stale continuation could not be detected.

**Fix:** `_save_manifest(..., implements_design=False)` advances the provenance only when the operation makes the code
implement the current design. That is true for:

- code generation;
- an applied change of kind `requirement`, `design` or `code`;
- `keep_code`;
- code → design re-baselining;
- a direct "Update code from design", and only when no structural difference remains.

All other saves keep the provenance. Old manifests stay readable; the field semantics are unchanged.

## Findings, causes and fixes

| # | Prio | Root cause | Fix | Files |
|---|---|---|---|---|
| B1 | P1 | `_analyze_continuation` computed only `design_diff`; `_plan_impact` derives `tests_to_write` from `requirements_diff["added"]` | The continuation diffs the requirements from the code's baseline (`manifest.requirements_version`, which now only moves when code implements a design) to the approved version, across any number of intermediate revisions. The result feeds the existing `_plan_impact`: added requirements become `tests_to_write`, written at the code gate by `_write_change_tests` (one Tester call, a new file; existing tests untouched). Changed and removed requirements are reported as risks. A requirements-only change (same design content) still opens the update. `keep_code` also writes the tests for new requirements. | `lifecycle.py`, `changes.py` |
| B2 | P2 | `_apply_proposal` (Maintenance → Advanced → "Update code from design") never closed the open continuation | After a direct `sync_code`, `_close_continuations(require_structure=True)` closes a continuation only when the code now implements its design and no structural difference remains. Otherwise the plan stays open with the step "Partly resolved elsewhere". The record names the resolving path and code version; unrelated plans are untouched. | `lifecycle.py`, `changes.py` |
| B3 | P2 | Restore writes the old design content under a new version number, while the restored manifest still points at the old number | `_rebase_equivalent_design` records the restored number when the content (design, and the requirements baseline) is identical; history is kept. Restore also refuses when a file the change wrote was edited afterwards (`_changed_since_applied`), and patches only the touched manifest entries when later code versions exist. | `changes.py` |
| B4 | P2 | The Code page fell back to "Re-run the tests…" while a revised design waited for approval | `codeNextStep` (`lib/alignment.ts`) uses `alignment.design_in_review`. Before approval the page shows "Approve revised design" and opens Architecture. After approval it shows "Update affected code" (tracked update). With current code and stale evidence it shows "Review current test and deployment evidence". | `CodeView.tsx`, `lib/alignment.ts` |
| B5 | P2 | A gate-2 diff of an older design stayed "awaiting approval" next to the new continuation | `_supersede_competing` marks such plans `conflict` with step "Superseded by CH-n" and the reason. This covers gate-2 diffs whose `code_design_version` is stale, and gate-1 design or requirement plans on an older design. The diff is kept and the version and SHA checks stay. The UI shows the badge "Superseded", not an actionable state. | `changes.py`, `lib/changeflow.ts` |
| B6 | P2 | `help_subcommands` only understood `{a,b}`; the SBM CLI (since v12) uses metavars (`entity`, `action`) | The parser also reads a section such as "positional arguments:" with a subparser line followed by deeper-indented choices. It takes only names the help prints and only safe tokens; an ordinary positional argument is not a subcommand. | `runtime.py` |
| B7 | P2 | Groups were ordered by category, so one secondary `OperationalError` ("environment") outranked 84 tests behind one crash | `_rank` puts true blockers first: a stopped run, collection errors, and environment or setup problems that hit at least a quarter of the failures. Otherwise the cause that explains the most tests leads. The backend headline and the frontend lead say "One application crash explains N of them" and point to the Tester's diagnosis. | `tools/failures.py`, `lib/testing.ts` |
| B8 | P2 | Approving P6 without a container start showed plain "Approved" | `deploy_status` returns `verified` (built, started and answered, for the current files) and `approved`; `alignment.deployment` carries both. The approval note and chat say "Configuration approved; NOT verified". The display status is `approved_unverified` ("Approved · not verified"), the P6 headline is "Configuration approved, deployment not verified: …", and the next action is "Verify the deployment". Approval stays possible; verification is never implied. | `lifecycle.py`, `changes.py`, `lib/presentation.ts`, `lib/deploy.ts`, `StatusBadge.tsx`, `Workspace.tsx` |
| B9 | P3 | The Code page's loading state had no heading, so focus fell to `<body>` | The loading state renders the page header (h1), which keeps its identity when the files arrive. | `CodeView.tsx` |
| B10 | P3 | The ASGI smoke command was displayed as `python -c 'import pkg.mod:app'` (invalid) | `display_command` shows exactly the argv that runs, shell-quoted (`python -c 'import importlib; m = importlib.import_module("taskflow.main"); getattr(m, "app")'`). Execution is unchanged. | `tools/smoke.py` |

Also fixed during browser validation, outside the B1–B10 list:

- `CodeBlock` `<pre aria-label>` had no role (axe `aria-prohibited-attr`). It is now `role="region"`.

## State-machine decisions

- No new ChangePlan statuses. "Superseded" is a recorded step on `conflict` or `rejected`; the frontend shows the badge
  "Superseded".
- The deployment phase keeps its stored statuses. "Approved · not verified" is a display status derived from evidence,
  so every consumer of `meta.phases` keeps working.
- Gate semantics are unchanged.
  - A continuation's first gate writes nothing.
  - The code gate writes the diff and, for new requirements, one new test file.
  - Restore never overwrites work that is newer than the change it undoes.

## Existing projects

All new fields are optional (`ChangePlan`, `CodeManifest`, `DriftReport` and the API read models). Historical plans
(CH-1 to CH-4) and manifests load unchanged. For old manifests, `requirements_version` is taken as the requirements
baseline.

## Tests

- Backend: `tests/test_audit_fixes.py` (19 tests, B1–B8, B10), with mock LLM and deterministic fakes for the Developer
  diff and the Tester's targeted file.
- Frontend unit tests: `alignment.test.ts` (B4), `changeflow.test.ts` (B5), `testing.test.ts` (B7),
  `deploy.test.ts` and `presentation.test.ts` (B8).
- Browser: `scripts/audit-fixes-check.mjs` (B4, B7, B8, plus axe) and the existing checks. The B9 heading focus is
  covered by `ux-a11y.mjs`; Run & Preview (B6) by `run-preview-check.mjs`.
- `run-preview-check.mjs` now accepts the metavar the program prints for `--slot-minutes` (`MINUTES` in the v11 CLI,
  `SLOT_MINUTES` since v12). The check still requires the usage line; only the fixture's wording changed.

## Remaining limitations

- B5 is covered by backend and unit tests. The browser path to a gate-2 diff needs a Developer that returns a diff,
  which the mock provider does not.
- B6 recognises argparse layouts (braces, metavar sections). Other CLI frameworks (click, typer) still get `--help`
  only.
- Restore refuses rather than merges when newer edits exist; the developer resolves that by hand.
