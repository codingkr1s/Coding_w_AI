# Wingman 2.0 – Implementation status

> **Historical status report (23 Nov 2026).** Test counts and "not verified" items describe that date (for example "Backend 159 passed / 9 skipped"; the backend suite has since grown to about 640 tests). Current state: [`../README.md`](../README.md), [`evidence/test-quality.md`](evidence/test-quality.md). Index: [`README.md`](README.md).


What Wingman 2.0 added, how it was verified, and the results of the first real-model run.
Rule during development: no paid LLM calls without explicit approval.

## Baseline (before Wingman 2.0, 2026-11-21)
Backend 159 passed / 9 skipped; frontend 34/34; `tsc` clean; Docker 28.5.1, image `wingman-sandbox:1` present.

## Done

### Stage 1 – Foundation
- [x] **Budget manager** `llm/budget.py`: `BudgetLimits` (calls per operation, calls per project, tokens, USD), checked
      BEFORE every provider request including retries (`CallScope.check`), `BudgetExceededError` → operation `budget`,
      phase `failed`, chat message. Defaults in `config/models.toml [budget]` can be overridden, per project in
      `ProjectMeta.budget` (API `GET/PUT /budget`).
- [x] **LLM cache** per project (`.wingman/llm-cache/`), key = SHA-256(version, agent, task, model chain, effort,
      system prompt, messages, schema). Only validated results are stored. `fresh` operations do not read from the cache.
      Hits appear as an `llm` event with `status: cached` and count towards `meta.cost.cached`. API `POST /llm-cache/clear`.
- [x] **Operations**: every background job has an `op` id; all events carry it; `operation` events
      (started/completed/failed/budget with the number of calls).
- [x] **D1** Design approval is blocked while the review has errors; an override with a reason is logged.
- [x] **D4** `unrequested_changes` also reports unexpected changes (strict naming rule), not only deletions.
- [x] **D5** LLM review only when the design actually changed; the re-check after an auto-fix is rule-based.
- [x] **D6** A developer revision receives only the requirements of the affected classes.
- [x] **Bug fix (pre-existing)**: the store wrote files as cp1252 (Windows) → crash on "→" and similar characters. Now
      UTF-8 with a cp1252 read fallback.

### Stage 2 – ChangePlan (backend)
- [x] `models/change.py` (status state machine `ALLOWED`, snapshot, verification, impact, CodeChange with `base_sha`).
- [x] `changes.py` `ChangeMixin`: kinds requirement / design / code / bug; analysis → approval → targeted code diff →
      approval → write via `_store_files` → verification (tests + drift) → completed / verification_failed; `restore`,
      `repair` (≤2 rounds), version-conflict check (artefacts and file hash), `partial` on partial failure.
- [x] After design approval, the chat creates a ChangePlan instead of changing the design directly (D8).
- [x] API: `/changes` (list/create/get/analyze/approve/approve-code/reject/restore/repair), `/budget`, `/llm-cache/clear`.
- [x] Tests `tests/test_changes.py` (15).

### Stage 5 – Verification (backend)
- [x] `tools/verification.py`: requirement matrix (verified/failing/stale/not_run/unverified/n/a, "thin"), fitness
      checks F1–F10 (parsing, classes, methods, signatures, inheritance, layer boundaries, imports, entry point,
      deployment version, manual edits).
- [x] `tools/mutation.py` + `verify.py`: bounded mutation testing (own AST mutator, 6 operators, 10 mutants by
      default, 60 s, sandbox runner); refuses to run without a green test run on the current code.
- [x] `DeployReport.code_version`; API `GET /verification`, `POST /verification/mutation`.
- [x] Tests `tests/test_verification.py` (6).

### Stages 4/8 – Read models (backend)
- [x] `insights.py`: `GET /blueprint` (status per node from persisted state), `GET /compare` (element and relationship
      diff between two versions), `GET /evidence` (measured values only; mock and real kept separate; showcase
      results). Tests `test_insights.py` (5).

### Stages 3/4/6/9 – Frontend
- [x] Change Studio (`ChangeStudioView.tsx`): stepper, headline "what is happening / do I need to act", risks, impact
      (confirmed/direct/inferred), requirement/design/code diffs, verification (tests / structure / behaviour shown
      separately), timeline, approval dialogs, restore/repair/re-analyse; pre-filled from Verification/Maintenance/Chat.
- [x] Living Blueprint 2.0 (`BlueprintView.tsx`, React Flow 12.3.6, lazy-loaded): column layout, status as icon + text,
      focus, search, impact overlay (selection or ChangePlan), details with rationale, legend, version comparison, matrix.
- [x] Verification and Evidence views, Activity inspector (grouped by operation) + budget panel, `GateDialog` for
      design/code/tests/deploy (replaces `window.prompt`), "Across phases" navigation with an approval badge and hint banner.
- [x] Logic tests `graph.test.ts`, `changeflow.test.ts` (12). Browser run `frontend/scripts/wingman2-smoke.mjs`:
      **36/36** (mock server, Docker sandbox, headless Edge).
- [x] Fixed: the chat button "Open code/tests" always went to Requirements.

### Stage 8 – Showcase runner
- [x] `scripts/run_showcase.py`: bug via ChangePlan, mutation testing, maintenance change as a ChangePlan (including
      repair), verification snapshot, model configuration, budget limits for real runs (`--max-usd`, `--max-calls`),
      visible overrides.

## Latest verification state (2026-11-21)
- Backend: **187 passed, 8 skipped, 0 failed** (7 live Gemini tests disabled on purpose, 1 symlink test on Windows);
  the Docker tests ran.
- Frontend: `tsc` clean, build OK, **46/46** logic tests; browser run **36/36**.
- Mock showcase 1 (`showcases/results/01-task-manager-mock.md`): bug via Change Studio → completed; mutation 5/6
  (Docker); container built and started; maintenance change → verification_failed (the mock developer returns no code;
  2 structural deviations reported honestly).
- Own regression found and fixed during the work: the `run_tests` timeout bound its default at definition time (the
  Docker timeout test failed).

### OpenRouter / DeepSeek (2026-11-21)
- [x] New `llm/openrouter_provider.py`: error classification following the OpenRouter docs (402 / budget 403 = limit
      reached, never retried, no fallback; 401/403 auth; 408/429/5xx transient with `Retry-After`), errors inside a
      200 body, strict `response_format: json_schema` + `provider.require_parameters`, reasoning-effort mapping with
      `exclude`, usage including the reported cost, `key_info()` reads the daily budget without inference.
      `OPENROUTER_BASE_URL` from `.env`.
- [x] Router: `ProviderQuotaError` stops immediately (operation status `quota`); `Retry-After` (max. 30 s) is respected.
- [x] `config/models.toml`: all agents → `openrouter:deepseek/deepseek-v4.1-flash-1017`, no fallback; budget 150 calls / 3 USD.
- [x] UI: provider daily budget in the budget panel; status "provider budget used up" in the inspector.
- [x] Tests `test_openrouter_provider.py` (19, recorded and sanitised responses), `test_config_defaults.py` updated.
- [x] Found by the real run and fixed: the health check reported "passed" for CLI apps (now "skipped", with a test); the
      verification tile counted non-functional requirements in the total ("15 / 11"); the long model id overflowed its column.

## Real run: showcase 1 with DeepSeek (2026-11-21)

Model: `openrouter:deepseek/deepseek-v4.1-flash-1017` (set by the university), no fallback.
Results: `showcases/results/01-task-manager-real.{json,md}`, all artefacts: `showcases/runs/01-task-manager-real/`.

| Phase | Result | Evidence |
|---|---|---|
| P1 | success | 2 rounds of clarifying questions, 14 requirements (later 15) with acceptance criteria, every answer schema-valid on the first attempt |
| P2 | success | DesignModel v1: 9 classes, 5 use cases, 4 sequences, 4 components, 6 decisions; the review found a blocking error → 1 Architect revision → rule-based checks green; diagrams rendered |
| P3 | success | Chat change "design decision: SQLite instead of in-memory" → DD-9; no unexpected changes or deletions; approved without override |
| P4 | success | 4 layers + entry point (`wingman_task_cli`, 949 lines), 0 blocking deviations, deviations reported openly as "info" |
| P5 | success | 67 generated tests green in Docker; every functional requirement linked |
| P5 bug | success | deliberate defect reproduced (2 tests red), diagnosis correct (`mark_done` without a None check), diff applied, 67/67 green |
| P5 mutation | partial | 3 of 6 mutants detected: the tests do not check the CLI entry point (`__main__`) or the exit code |
| P6 | success | image built, container `list` → exit 0 ("No open tasks"); correctly marked as out of date after the changes |
| P7 | success | CH-2 priority: REQ-15 new, REQ-1/REQ-4 changed, design v4 (+Priority, +DD-10), 4 modules changed in a targeted way, tests for REQ-15 added, 92/92 green, 0 structural deviations |

Usage: 23 model calls, 170,498 input / 137,696 output tokens, **0.0738 USD** (as reported by OpenRouter), 0 retries,
0 schema repairs, 0 budget interruptions, 0 cache hits (every request was new), run time 608 s.

### Closing the verification gap (2026-11-21, no LLM call)
Causes of the 6 original mutants (real task-manager run):
- M1 `argv is None`→`is not None` (`__main__.main`) and M6 `or`→`and` (`resolve_db_path`): **real gap** – no test
  starts the program (`python -m wingman_task_cli`); the entry point and the DB path variable are never executed.
- M2 `raise SystemExit(2)`→`pass` (`parser.error`): **equivalent with respect to the specification** – checked
  empirically: an unknown command still exits with 2, a missing argument with 1 instead of 2; REQ-12 only requires "non-zero".
- M3–M5 detected. REQ-13: "no third-party package" is deterministic (fitness check F7); "clean Python 3.9" cannot be
  checked in the 3.12 sandbox.
Root cause in the system: the Tester knew neither the entry point nor the environment variables, and verification
treated "linked to a REQ" as if it meant "criterion checked".

Implemented (generic, not showcase-specific):
- [x] `tools/testquality.py`: criterion coverage (marker `@pytest.mark.criterion("REQ-n", k)`, otherwise a wording-based
      match flagged as "inferred"), status passed/failed/not_run/stale/no_test; entry-point evidence (CLI as a process,
      exit codes, output, error paths, persistence across two runs; API: HTTP client, status codes, 4xx); prioritised gaps.
- [x] `pyast`: `criterion_markers`, `test_facts` (AST, follows local helpers and fixtures).
- [x] Tester: new prompt (categories, tests at the entry point, markers), entry-point facts added to the context
      deterministically (`python -m <pkg>`, environment variables read); `improve_tests` + prompt `tester_improve.md`.
- [x] ChangePlan kind `tests` ("Close these gaps"): gap analysis without AI → 1 Tester call → new test file as a diff →
      approval → tests → mutation score measured again.
- [x] Mutation: function and affected requirements per mutant, hint for survivors (never executed / not checked),
      mutants that do not compile = `invalid`, developer verdict "equivalent" (with a reason, excluded from the score).
- [x] Deployment: every change automatically re-validates an existing deployment (no LLM); static checks are recomputed
      against the current code on every validation.
- [x] Verification view: headline + six separate properties (tests / linked / criteria / mutants / structure /
      deployment), test-quality card, criteria per requirement, survivors with a jump into the code and a verdict.
- [x] Tests: `test_test_quality.py` (10, scenarios CLI / service / HTTP API, regression against the real artefacts),
      `verdict.test.ts` (4). Backend **218 passed, 8 skipped**; frontend **50/50**; browser **39/39**.

Re-evaluation of the real showcase (`scripts/reevaluate_showcase.py`, 0 model calls;
`showcases/runs/01-task-manager-real/reevaluation.json`):

| | before | after |
|---|---|---|
| Tests | 92/92 | 92/92 (Docker, code v6) |
| Mutation (same sample of 6) | 3/6 (code v4) | 3/6 (code v6) – now with a cause per survivor |
| Mutation (sample of 12) | – | 7/12; 3 survivors in the never-executed entry point, 1 equivalent (M2), 1 in `Database.connect` (= REQ-14#1 without a test) |
| Acceptance criteria | not measured | 34/43 with a green test, all matched by wording only; 9 without a test |
| Entry point | not measured | never executed (gap "high") |
| Deployment | out of date (code v3) | **validated for code v6** (build + start + `list`) |
| Drift | 0 | 0 |

The showcase's own test gaps are still open: closing them needs 1 DeepSeek call ("Close these gaps"), approval pending.

## Open
- [ ] **Real runs of all three showcases** with the university model (only showcase 1 has run so far).
- [ ] Browser check of the older P4–P6 views beyond the smoke test (manual, `docs/BROWSER_CHECKLIST.md`).

## Decisions
- Own AST mutator instead of mutmut (the sandbox has no network and fixed packages; mutmut writes in place and brings
  its own driver).
- The change flow uses only the rule-based design review (LLM review on request) → 2 LLM calls to analyse a
  requirement change.
- Approving a plan = approving the requirements and the design; code is only written after a separate diff approval.
- Verification: tests green AND 0 structural deviations → completed; otherwise verification_failed. Without tests:
  completed with "unverified".
