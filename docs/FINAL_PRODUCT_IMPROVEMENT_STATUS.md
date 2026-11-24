# Final product improvement: status

What exists after this work. Audit and root causes: `FINAL_PRODUCT_IMPROVEMENT_PLAN.md`. Evidence: `FINAL_PRODUCT_VALIDATION.md`.

Per-stream details:
- `docs/final/testing.md`: B, E
- `docs/final/changes-blueprint.md`: H, F, G, B9
- `docs/final/evidence-activity-fallback.md`: A, I, J, K

No new top-level navigation item was added. All UI changes reuse the existing tokens and components: Card, Badge, Banner, GateDialog, Modal, CodeBlock and DiffView. One global token changed: the light-mode green was darkened, because the old value failed WCAG contrast (4.15:1).

## D. Evidence identity (foundation for P5, Verification, Blueprint, Evidence, Changes)

- **Content, not number.** `tools/evidence.py` and `Orchestrator._currency` decide whether evidence is still valid by content:
  - Test and mutation runs store a fingerprint: the semantic hash per file, deployment files excluded, Python files by syntax tree.
  - Each run is `current`, `equivalent` (reused, with the reason) or `stale` (with the changed files).
  - Unknown history counts as stale.
  - Legacy runs are compared through the recorded manifests, and hand edits outside Wingman are detected.
- **Exposure.** The result is exposed as `TestAnalysis.currency`, `verification.tests.currency` and `verification.mutation.currency`. P5, Evidence and Change Studio use it in their wording: "tests not re-run … still applies" and "reused, not re-run".

## C. Deployment (P6)

- **Status.** `deploy_status()` derives the stage and the real outcome, e.g. "Image built. Application startup failed.". The stage is stale when any file changed since the validation.
- **Diagnosis.** It is deterministic, built from the check output plus a runtime probe of the image, with confidence levels. Repairs are targeted Dockerfile diffs, and the process stays non-root.
- **Repair flow.** Diagnose → review (files, why, no AI, tests not re-run) → gate dialog → apply → rebuild → verify. The repair history is kept.
- **CLI checks.** Command-line apps are checked with the smoke command, persistence across two containers and rejection of invalid arguments. Web services keep the HTTP health check.
- **Files.** The deployment files are clickable: highlighted, with path and copy, and editable with a diff review before saving. Editing a deployment file only makes the deployment stale.
- **New API:**
  - `GET /deploy` now includes `status`;
  - `POST /api/projects/{id}/deploy/repair/{repair_id}`.

## B, E. Testing and acceptance criteria (Specialist A)

- **Stage line.** P5 shows a stage line with the next step, plus banners for a running run (results shown as history), stale results (changed files named) and reused results.
- **Tabs and components:**
  - Results: a browser shown by default, with filters, search, a requirement filter, file grouping and paging;
  - Criterion coverage: a grid with six separate states, a legend and no merged percentage;
  - Test files: opened in the P4 viewer.
- **Failure groups.** Groups carry a sharing level (shared / probably shared / individual) and a certainty (confirmed / likely / possible / unclear). The unsupported "test uses the application wrongly" claim became "possible", with both readings named.
- **Writing tests.** Manual tests go through a validate → exact diff → apply flow, which only writes if the file is unchanged since the diff. Targeted AI tests go through the existing Change Studio "tests" change, with only the selected criteria.
- **0/57 criteria.** The root cause was the version-number staleness from D. The markers were fine.

## H, F, G, B9. Changes, Blueprint, comparisons (Specialist C)

- **Classification.** A request that states a rule is a requirement change, even if it mentions an error message. An explicit kind chosen by the user is kept.
- **Impact.** Hubs are reached but never crossed, and deployment files are never modification targets.
- **Scope buckets:** modified / to review / direct dependencies / possible indirect.
- **Diffs.** Each file change is categorised as behaviour, structure, metadata, comments, tests, config or docs.
- **Gates.** Both gates and "Authoritative now" are shown explicitly. Rejecting the code restores requirements and design by default; keeping them is an explicit choice that marks the code stale.
- **Requirement path.** Three tiers: direct, supporting, indirect.
- **Change overlay.** It focuses on the change (31 of 231 nodes for CH-2) and has a Fit button.
- **Matrix.** Filters were added.
- **Comparisons.** Design comparisons are deterministic sentences, with raw JSON under "Technical details".
- **Boundary tests.** For numeric rules the Tester is asked to test just inside, exactly at and just outside the limit.

## I, J, K, A. Evidence, Activity, Assistant, fallback (Specialist E)

- **Evidence tiles.** Each tile has a definition, a scope and denominator, a version, a validity and a working link. Architecture checks open with what they expect, what they found and the next action. Showcase results are separated from the project.
- **Activity.** Each operation shows its completion and its result separately, so a failed deployment never gets a green tick. Spend is labelled by scope: project spend vs the API key's daily limit vs Wingman limits. Clearing the cache needs a confirmation dialog.
- **Assistant.** Explain-only questions appear per screen, and only when there is evidence.
- **Fallback.** It is off by default, with the options never / ask first ("Allow once") / automatic per project.
  - It is eligible only for an outage, invalid output after repair, an unsupported response mode, or a rate limit on a *different* provider.
  - It is never used for the budget, the spending limit, auth or configuration errors, or refusals.
  - Before each use, its capabilities are checked: structured output, context window and output limit.
  - It uses the same schemas and budget as the primary, its own cache keys, and full attribution.
- **Default chain.** It is unchanged (DeepSeek through OpenRouter).

## Remaining limitations

- **Fallback:**
  - It was never exercised against a real Gemini or DeepSeek endpoint (mock tests only).
  - Its input size is estimated at chars/4.
  - After "Allow once" the developer has to start the step again.
- **Changes:**
  - Stored changes CH-1 and CH-2 keep their old impact lists (CH-2 still shows 85); only new analyses use the precise scope.
  - Docstring-only edits still require a test run; only edits with an identical syntax tree reuse evidence.
- **Tests:**
  - There is no single-test run: "Run tests" runs the whole suite.
  - Targeted AI tests are reviewed in Changes, not in P5.
- **Deployment:**
  - The deployment probe needs `sh` and `stat` in the image; without them the diagnosis is not "confirmed" and no repair is offered.
  - Web apps with relative data paths are not repaired automatically.
- **Full Graph.** Without a focus or an overlay it is still dense for large projects.
- **Operation results.** Only deployment, test, mutation and preflight operations get an explicit result. Results derived for older operations are coarse.
- **Unverified checks:**
  - `test-diagnosis-check.mjs` was updated but not re-run (it needs extra library copies and image builds).
  - Responsive checks covered 1440, 1280 and 900 px only.
