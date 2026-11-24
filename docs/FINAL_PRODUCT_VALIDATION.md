# Final product improvement: validation

All on 24 Nov 2026, on the integrated working tree (all four workstreams merged). **No real LLM call was made**: every run used mock mode or no model at all.

## Automated tests

| Suite | Result |
|---|---|
| Backend pytest, full suite | **396 passed, 8 skipped, 0 failed** (15 min 43 s). The baseline before this work was 330 passed, 8 skipped. |
| Frontend `npm test` (node:test) | **108 passed, 0 failed** |
| TypeScript `tsc --noEmit` | no errors |
| Production build `vite build` | succeeded (only the existing chunk-size notice) |
| Docker integration | `test_deploy_diagnosis.py::…in_docker` reproduces the SQLite failure and verifies the repair in real Docker. The existing `test_docker_integration.py` passes. |

New backend test files:
- `test_evidence_currency.py` (6)
- `test_deploy_diagnosis.py` (6)
- `test_deploy_repair_flow.py` (2)
- `test_test_authoring.py` (9)
- `test_change_scope.py` (10)
- `test_fallback.py` (17)
- `test_observability.py` (5)

Extended files:
- `test_failures.py`
- `test_change_intent.py` (8 new cases, including the real CH-2 text)

Tests changed to a new contract. No assertion was weakened; each now asserts the stricter, content-based behaviour:
- `test_verification.py`: a version bump alone keeps evidence, while a real code change makes it stale.
- `test_change_intent.py` and `test_integration_scenarios.py`: a comment edit reuses the still-valid run instead of claiming a fresh one, and a separate test covers the case where the tests must run.
- `test_agent_tools.py`: the wording changed from "distinct cause" to "failure group".

## Real project evidence (copies only)

- **Deployment.** `scripts/validate_deploy_repair.py` ran on a copy of the Sports Booking Manager: real Docker, 0 AI calls. Evidence: `docs/validation/deploy-repair-2026-11-24.json`.
  - Before: "Image built. Application startup failed." Cause (confirmed): the database is written to `/srv/app`, which the application user cannot write.
  - After the repair, all checks pass:
    - docker build;
    - `court list` exit 0;
    - a second container sees `reservations.db` in `/data`;
    - `--wingman-invalid-argument` exits 2 without a traceback;
    - the runtime user is still 10001.
  - The original project was not modified: the timestamps of `workspace/sports-booking-manager/app/Dockerfile` and `deploy/report.json` are unchanged, and no Wingman smoke volume was left behind.
- **Stale evidence.** Established from `.wingman/history.jsonl`. Code v5 and v6 were deployment files only, after test run 3 on v4. With content-based currency, that run is "equivalent" (reused).

## Browser validation

All checks ran in Edge through puppeteer-core with axe-core (WCAG 2.2 AA; serious and critical issues fail). They ran against one mock-mode server on the merged build, at 1440, 1280 and 900 px, in light and dark mode. The server's workspace held copies only:
- the Sports Booking Manager;
- a never-run variant;
- a stale variant;
- the Library with its recorded jinja2 run;
- `sbm-copy`.

| Script | Scope | Result |
|---|---|---|
| `deploy-check.mjs` | P6: outcome, files, edit diff, real rebuild, diagnosis, gate, repair, verification | 28/28 |
| `p5-testing-check.mjs` | scenarios 1–6 and 13 | all passed. For the targeted-AI step, the Library copy got one extra criterion without a test, because the current copy has none. |
| `changes-blueprint-check.mjs` | CH-1 compact, CH-2 scopes, diffs and gates, requirement path, matrix filters, comparison sentences | all passed |
| `evidence-activity-check.mjs` | evidence scopes and checks, activity outcomes, budget labels, cache confirmation, fallback offer | all passed |

Screenshots: `docs/ux/deploy/`, `docs/ux/p5-testing/`, `docs/ux/changes-blueprint/`, `docs/ux/final-evidence/`.

**Not re-run after the merge:** `test-diagnosis-check.mjs` (it needs prepared library copies with image builds).

## Quality gates not fully met

- **Real fallback.** It is not verified against a real provider (gate 19 is met for consent and policy, with mocks only).
- **Responsive.** It was not tested below 900 px.
