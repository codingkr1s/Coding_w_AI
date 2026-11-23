# Engineering intelligence: validation

Date: 23 Nov 2026. **No real model call was made** (cost: $0). Every AI answer came from the mock provider or a scripted fake provider. The real Library project was only read; all runs used copies.

## Automated results

| Suite | Result |
|---|---|
| Backend pytest (full, incl. Docker tests) | 320 passed, 8 skipped (Docker tests included) |
| Frontend `npm test` | 93 / 93 |
| TypeScript `tsc --noEmit` | 0 errors |
| Production build (`vite build`) | ok |
| `scripts/engineering-check.mjs` (failure next action, agent tool events; 1440/1280/900 px; axe light and dark) | 16 / 16 |
| `scripts/test-diagnosis-check.mjs` (root causes, preflight, real environment build, failed build, partial run, green run) | 29 / 29 |
| `scripts/ux-workflow-check.mjs` (earlier UX scenarios, regression) | 73 / 73 |
| `scripts/browser-smoke.mjs`, `scripts/wingman2-smoke.mjs` | 43 / 43, 44 / 44 |

New backend tests in this round:
- `test_agent_tools.py`: registry, permissions, validation, limits; Scenario 7 with a scripted model.
- `test_reliability.py`: classification of 8 failure types; Scenarios 8 and 9; duplicate jobs.
- `test_integration_scenarios.py`: Scenarios 4, 5 and 10.
- `test_failures.py`: timeout as a cause.

The first full run found two test fakes with the old `Architect.revise` signature; they were updated (no assertion was weakened).

## Scenarios

| # | Scenario | Evidence |
|---|---|---|
| 1 | Shared dependency failure | `test_failures.py` (recorded Library report, 55 tests → 1 cause); real Docker build in `test_a_project_environment_really_provides_jinja2…`; browser check |
| 2 | Independent defects | `test_mixed_environment_and_assertion…`, `test_assertion_failures_are_never_merged…` |
| 3 | Requirement change | `test_changes.py::test_approved_requirement_change_is_applied_verified_and_restorable` |
| 4 | Design modification | `test_integration_scenarios.py::test_a_design_change_is_a_reviewed_plan…` (unrelated classes byte-identical) |
| 5 | Manual signature drift | `…::test_a_changed_signature_is_drift…` (detected, three options, code never overwritten, design updated on approval) |
| 6 | "Add a comment saying this is a test" | `test_change_intent.py`, browser check |
| 7 | Agent tool selection | `test_agent_tools.py::test_the_tester_chooses_tools_and_writes_nothing`. With a **scripted** model: tools chosen, results fed back, malformed call refused, nothing written, events recorded as model-selected |
| 8 | Budget exhaustion | `test_reliability.py::test_budget_exhaustion…`: stops, nothing half-written, classified failure, retry re-uses 2 cached calls |
| 9 | Interrupted operation | `…::test_an_interrupted_job…`, `…::test_a_second_launch_while_busy_is_refused`; browser reload during generation (workflow check) |
| 10 | Cross-feature consistency | `…::test_after_an_applied_edit_all_views_agree…`. This test found and fixed the parametrised-test mismatch in the Blueprint |

## Real-model validation

Done on 23 Nov 2026 with DeepSeek: 15 requests, $0.00275, all three agents. See `REAL_AGENT_TOOL_VALIDATION.md`.
Still open with the real model: the fixes made after that run (`read_file` with `symbol`, labelled trace results, the
phase-aware failure summary).
