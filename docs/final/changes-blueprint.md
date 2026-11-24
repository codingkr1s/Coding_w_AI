# Change Studio, Living Blueprint and version comparison: audit and status

Workstreams H (Change Studio), B9 (verification wording after an edit), F (Living Blueprint) and G (version
comparison). The evidence comes from the real Sports Booking Manager, read only. These were inspected:
- `maintenance/changes/CH-1.json` and `CH-2.json`;
- `.wingman/history.jsonl` and the design history v3–v5.

All checks ran on mock models and on a copy in the scratchpad. No LLM call was made.

## Audit: root causes (established from the recorded data)

| # | Observed | Root cause | Status |
|---|---|---|---|
| H1 | CH-2 ("Staff must not be able to cancel … less than 24 hours … reject … with a clear error message") was suggested as a text **edit**. | `change_intent.EDIT_RE` matches "error message", and the edit rule ran before any behaviour check. The stored `intent_reason` says so verbatim. | Fixed. |
| H2/F3 | CH-2 impact: 16 classes, 3 components, **10 files** and 85 "possibly affected", but only 4 files were written. The six deployment files were listed as **direct**. | `codetrace.add_code_to_trace` links every deployment file to each component it deploys (`deploys`). `impact()` walked through components, actors and files as if they were ordinary nodes. Reaching a component therefore reached every class and every deployment file. `_plan_impact` then turned all non-inferred files into `affected_files`. | Fixed (new plans). The recorded CH-2 impact is history and is not recomputed. |
| F1 | REQ-1 "Register a customer" listed booking classes and `.dockerignore` as its implementation. | The frontend `requirementPath` took everything reachable within 4 links. The path ran REQ-1 → Customer → component Domain → all classes, and Domain → deploy files. | Fixed. |
| H3 | "Nothing is applied without your approval" vs "Requirements and design are applied …". | Real two-gate contract: approving the plan writes **approved** requirement v2 and design v5 (`_write_proposals`); the code diff is gate 2. Rejecting at gate 2 left them applied (mixed state). The documented way out ("restore the change") was **impossible**: `ALLOWED["rejected"]` did not contain `restored`, so `_move` raised. | Fixed. |
| H4 | The CH-2 diff mostly showed `[wingman: … REQ-25]` annotation edits. | No classification of the edits. models.py and repositories.py only gained traceability tags; services.py and controllers.py carry the behaviour. | Fixed: categorised with the AST and grouped. |
| B9/H8 | CH-1: "The tests pass (72)" next to "0 linked tests run after the change". | The tests did run (72 passed, code v7). The "0" was `tests_to_run`: tests linked to affected requirements, which is empty for an edit. The card labelled it "run after the change". | Fixed wording. A comment-only edit now reuses still-valid evidence instead of re-running. |
| H7 | "Show impact in the Blueprint" for a comment edit opened the full graph. | The button was shown whenever `impact` was non-empty. The edit seeded the impact from the file node, which reaches every class in it. | Fixed. |
| G | v3→v4 showed red/green JSON of sequence steps. | `compare_versions` returned raw before/after models only. | Fixed: semantic summary, raw data under "Technical details". |

## What was changed

**Intent (H1)**, `tools/change_intent.py`:
- `BEHAVIOUR_RE` detects rules: modal verbs, reject/prevent, limits with numbers and units.
- If such a rule accompanies an edit keyword that is not a pure text operation ("error message", "label"), the request is a requirement change.
- Comment, typo, rename and docstring edits stay edits, and the rule then sits in the payload.
- Each intent gets a finer `category`: text-only, documentation, refactor, bug fix, feature/requirement, architecture, test improvement, reconciliation. It is returned by `/changes/suggest`.
- An explicitly chosen kind is kept (`create_change` only classifies on "auto"), and the suggestion is recorded in `intent_reason`.

**Impact (H2/F1/F4)**:
- `tools/codetrace.impact`: `HUB_TYPES = {requirement, component, actor, file}` are reached but never crossed unless they are seeds. `deploys` edges are only followed from a deployment file.
- `_plan_impact`: deployment files are never modification targets. Seeds the proposal edits are `confirmed`, not "direct".
- `frontend/src/lib/graph.ts` `reach()` mirrors this.

**Scope and outcome (H2/H8)**:
- New `tools/change_scope.py`:
  - `categorize()`: behaviour / structure / metadata / comments / tests / config / docs, using the AST and docstring-stripped symbol bodies;
  - `scope()`: files modified / to review / direct dependencies / possible indirect impact, bounded;
  - `outcome()`: verified by tests / evidence reused / checked on disk / behaviour unverified / partially verified / stale / failed;
  - `boundary_hints()`.
- `ChangeMixin.change_extras()` adds `scope`, `categories`, `trivial`, `show_blueprint`, `outcome` and `gates` to `GET /changes/{id}`. Legacy plans are categorised against their snapshot.

**Verification (B9/H6)**:
- A comment-only edit whose previous run is still valid by content (`Orchestrator._currency`, from the main agent's `tools/evidence.py`) is **not re-run**.
- `Verification.evidence = "reused"` and `evidence_note` says why. `tests_ran` stays false, so no execution is fabricated.
- Otherwise `evidence = "executed"`.
- Wording everywhere: "The tests ran after the change: N passed" vs "Tests not re-run: … the previous run (N passed, code vX) still applies".

**Approval contract (H3)**:
- `reject_change(…, keep_applied=False)`. At the code gate of a requirement/design change, rejecting **restores** what gate 1 wrote by default.
- `keep_applied=True` keeps them on purpose and marks the code **stale**.
- `rejected → restored` is allowed.
- Restore no longer marks unchanged code for re-testing. Code/tests phases that the design write marked stale return to approved when they were approved and unchanged.
- The UI shows Gate 1 / Gate 2 / "Authoritative now".

**Boundary tests (H5)**: `Tester.write_tests_for` adds a "Boundary cases to cover" block, derived deterministically from numeric limits in the target requirements. It asks for:
- just inside the limit, exactly at it, and just outside it;
- the rejection message;
- no state change on rejection;
- unchanged behaviour outside the rule.

**Version comparison (G)**: new `tools/design_changes.py`. `design_changes` and `requirement_changes` produce field-by-field sentences:
- attribute types;
- method added/removed/signature/description/requirements;
- sequence steps changed/added/removed (difflib over rendered steps);
- relationships, decisions, components, criteria.

They are returned as `changes` by `/compare`. On the real v4→v5 the result reads, for example: "Changed class BookingService · method added: validate_cancellation_window(start: datetime) -> None · method cancel_booking requirements: +REQ-25".

**Frontend**:
- `ChangeStudioView.tsx`:
  - scope buckets, approval gates and grouped diffs (behaviour first; metadata/comments collapsed when other changes exist);
  - outcome line and honest test metrics;
  - two reject choices at gate 2;
  - compact impact for trivial edits, with no Blueprint button;
  - theme-aware status chips.
- `lib/changeflow.ts`: actions and wording.
- `BlueprintView.tsx`:
  - requirement path in three tiers (direct, supporting dependencies, indirectly connected);
  - change overlay focused by default ("Only this change", optional "possibly affected"), plus a Fit button;
  - matrix filters (missing implementation links, no passing evidence, failing, stale, structural inconsistencies, affected by CH-n) and compact test names;
  - semantic compare with "Technical details".
- `DesignView.tsx`: revisions show the semantic summary.
- `CodeBlock.tsx`: diffs are keyboard-focusable.
- `index.css`: the light `--success` was darkened from #047857 to #036648, because it fell to 4.15:1 on tinted rows.

## Tests

Backend (mock models, real artefacts, writer, AST, pytest, snapshots):
- New `tests/test_change_scope.py` (10):
  - edit categories;
  - hubs and deployment files in the impact;
  - a requirement change never targets deployment files;
  - rejecting at the code gate restores requirements and design (and leaves the code phase not stale);
  - keep-applied is explicit, marks the code stale and stays restorable;
  - a comment edit reuses evidence, has no impact and no Blueprint button;
  - a comment edit after a behaviour change runs the tests;
  - boundary hints from the real REQ-25 text;
  - semantic design and requirement comparison.
- `tests/test_change_intent.py`:
  - added: 7 parametrised classification cases (the real CH-2 text word for word) and a test that an explicit kind is preserved;
  - updated to the reuse contract: 2 comment-edit tests (formerly they expected a fresh run).
- `tests/test_integration_scenarios.py`, scenario 10: all views agree on the **reused** run (it had expected a run on the new version).

Results of the last runs:
- Before the last small edits: test_change_scope, test_change_intent, test_insights, test_integration_scenarios and test_agent_tools gave 66 passed, 2 failed. One failure was scenario 10, since updated. The other was `test_agent_tools.py::test_the_tester_chooses_tools_and_writes_nothing`, which asserts "distinct cause" in the failure summary from `tools/failures.py`. That file is being changed by the testing workstream, not by this one.
- Final run: test_change_scope, test_change_intent, test_changes, test_insights and test_integration_scenarios: **71 passed, 0 failed**.

Frontend:
- `node --test src/lib/*.test.ts`: 103 passed, including 2 new graph tests (hubs and tiered path) and the updated changeflow wording.
- `src/lib/deploy.test.ts` (deployment workstream, in progress) fails to load.
- `tsc --noEmit`: clean.

Browser: `frontend/scripts/changes-blueprint-check.mjs` ran on a mock server with a copy of the Sports Booking Manager, at 1440, 1280 and 900 px, with axe in light and dark. Result: all checks pass. Screenshots are in `docs/ux/changes-blueprint/`. The checks cover:
- CH-1: no Blueprint button, "nothing to trace", "Comments / formatting", no "0 linked tests run" wording.
- CH-2:
  - scope buckets: the 4 code files are modified, with no deployment file;
  - behaviour grouped first, both gates shown;
  - the focused Blueprint shows 31 of 231 nodes.
- REQ-1 path: no deployment file and no Booking class as implementation; supporting/indirect tiers shown.
- Matrix: "affected by CH-2" filters 25 → 1 rows.
- Compare v4→v5: in words, with raw JSON closed.
- No horizontal scroll.

## Limitations

- Recorded plans (CH-1, CH-2) keep their stored impact lists; only new analyses use the hub-aware impact. Their buckets and categories are computed on read. CH-2's "possible indirect impact" therefore still shows the old 85.
- `categorize` is syntactic. A body change counts as "behaviour" even when it is behaviour-preserving. Docstring-only changes count as "metadata" and still trigger a test run; only identical-AST edits reuse evidence.
- Boundary hints only recognise numeric limits written in the requirement text ("less than 24 hours"). They are hints to the Tester; whether the generated tests cover them is visible only after the run.
- The Full Graph is still a column layout. Without a change overlay or focus, large projects still show many nodes (the existing "pick a requirement" hint remains).
- `keep_applied` leaves the code stale by design. Implementing the kept design then needs a new change ("Reconcile code and design").
