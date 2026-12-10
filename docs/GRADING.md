# Grading evidence (C1-C7) and verification status

> **Historical document (21 to 22 Nov 2026).** It records what was verified at that time. Statements such as "Real LLM runs P3-P7, showcases 1-3: Not verified" were true then and are superseded: the three final showcases were built with a real model afterwards (`../showcases/README.md`). Test counts here are old. Current evidence: [`../README.md`](../README.md) and [`evidence/`](evidence/). Index: [`README.md`](README.md).


Status vocabulary: **Implemented** (code exists) / **Unit-tested** / **Integration-tested** (real components, mock LLM) /
**Runtime-verified** (observed running, outside the test suite) / **Not verified** / **Blocked**.
Real-model (Gemini) evidence exists only for P1-P2 (three local projects); everything else uses the mock LLM.

## Verification summary (what was actually executed, 2026-11-21)

| Item | Status | Evidence |
|---|---|---|
| Backend test suite | see `docs/WINGMAN_2_STATUS.md` for the latest numbers (7 live Gemini tests skipped by design, 1 symlink test on Windows) | `cd backend && python -m pytest` |
| Frontend | typecheck, production build, 46 logic tests pass | `cd frontend && npm run build && npm test` |
| P1-P7 over HTTP (mock LLM) | Integration-tested | `backend/tests/test_e2e_http.py` |
| Change Studio: requirement, design, code-drift and bug changes; conflicts; restore; repair | Integration-tested | `backend/tests/test_changes.py` |
| Verification Engine: requirement evidence, fitness, mutation testing | Integration-tested (mutants run in Docker when available) | `backend/tests/test_verification.py` |
| Docker sandbox: isolation probes, timeout, memory limit, container build + health probe | **Runtime-verified** (Docker 28.5.1) | `backend/tests/test_docker_integration.py` |
| UI in a browser (Change Studio, Blueprint, Verification, Evidence, Activity, dark mode, 900 px) | **Runtime-verified** on the mock server, 36/36 checks | `frontend/scripts/wingman2-smoke.mjs` |
| Showcase 1, mock | full run incl. bug via Change Studio, mutation testing, real container | `showcases/results/01-task-manager-mock.md` |
| Real LLM runs P3-P7, showcases 1-3 | **Not verified**: waiting for an explicit budget approval | `scripts/run_showcase.py` (budget-guarded) |

## C1 Phases beyond coding
- Implemented: P1 requirements, P2 design, P3 refinement, P4 code, P5 tests, P6 deployment, P7 maintenance, each with an agent, a UI workspace and an approval gate (`lifecycle.py`, `orchestrator.py`, `frontend/src/components/*View.tsx`).
- Verify: `test_e2e_http.py`; demo guide `docs/DEMO.md`.
- Limits: P6 container verification needs Docker; all real-LLM quality is unmeasured.

## C2 Alignment under change
- **Wingman 2.0:** one ChangePlan flow for requirement, design, code-drift and bug changes: impact from the trace graph (confirmed / direct / inferred), two approvals (plan, code diff), optimistic version and file-hash checks, snapshot + restore, verification against the new versions (tests + structure). `changes.py`, Change Studio, `test_changes.py`.
- Requirement -> design: stale marking + propagation (`orchestrator._propagate`, `_mark_stale`).
- Design -> code/tests/deploy: staleness, drift scan, "update code from design" proposal with diff and explicit apply (`lifecycle._reconcile`, `_apply_proposal`).
- Code -> design: AST comparison and deterministic design update (`tools/drift.py: compare_design_code, apply_code_to_design`), hash manifest detects hand edits (`tools/codewriter.py`).
- Impact preview before changing (`tools/codetrace.py: impact`), change history with before/after id sets (`changes.jsonl`, Maintenance tab).
- Verify: `test_lifecycle.py` (drift, reconcile, change request, impact), `test_codetools.py` (each drift kind).
- Limits: structural drift only (classes, methods, parameters, bases, enum values); behaviour inside method bodies is not compared. Requirement edits after code exists are propagated through the design but test regeneration is a manual step. `design_to_code` quality depends on the LLM (mock returns no files).

## C3 Usability
- **Wingman 2.0:** one approval dialog for every gate (what happens, what changes, verified / not verified, undo), Change Studio stepper with a plain-language headline, Blueprint statuses with icon + text, cross-phase navigation with a pending-approval badge; browser journey 36/36.
- Phase rail with statuses (incl. failed/blocked), approval buttons, override with recorded reason, live activity, diff previews before any overwrite, Windows start script (`start.ps1`), explicit unavailable states instead of fake success.
- Limits: not checked in a browser in this session; accessibility basics only (labels, aria-expanded).

## C4 Agent architecture and documentation
- **Wingman 2.0:** agents collaborate per change only as needed (requirement change: Analyst + Architect, rule-based review, deterministic impact, Developer on affected modules, Tester for new requirements); every step is on the plan timeline and in the Activity inspector (grouped by operation, with tools, cache hits and cost); LLM budget and cache in `llm/budget.py`. `docs/architecture.md` section "Wingman 2.0".
- Agents: Coordinator, Analyst, Architect, Reviewer, Developer (`engineer`), Tester, DevOps; the Maintainer is a role implemented by deterministic tools plus the Developer (no separate LLM agent). Blackboard communication, per-agent model chains (`config/models.toml`).
- Controlled tools: `ProjectTools` (read_file, list_files, symbols; bounded to 4 steps; logged) used by the Tester's diagnosis. No shell access for agents.
- Documentation: `docs/architecture.md`.
- Limits: tool use is a JSON-action loop through the router, not native function calling or MCP; workflows are still orchestrator-controlled, not dynamically planned.

## C5 Developer <-> generated code
- Code viewer with trace tags, element/requirement chips opening the trace drawer, in-app editing that is tracked as drift, guarded writer (no silent overwrite), requirement -> UML -> code symbol -> test links (`tools/codetrace.py`, Trace tab).
- Verify: `test_lifecycle.py::test_trace_links_requirements_to_uml_to_code_and_tests`, `test_codetools.py` writer tests.
- Limits: symbol matching is by name (the design is the contract for names); no go-to-definition from diagrams into the file.

## C6 End-to-end showcases and scalability
- Scenarios for three sizes, runner that records what really happened (`showcases/`, `scripts/run_showcase.py`).
- Evidence now: one **mock** run of showcase 1 (`showcases/results/01-task-manager-mock.md`), which proves pipeline mechanics only: the mock always answers with the canned TaskFlow project.
- Missing: real runs of all three, container verification, scaling data. Do not present the mock run as a real result.

## C7 Quality of generated artefacts
- **Wingman 2.0:** requirement-level evidence (verified only by passing tests on the current code), architecture fitness F1-F10, bounded mutation testing (mock showcase: 5 of 6 injected defects caught, Docker). Real-model quality is still unmeasured.
- Enforced: code must match the design (AST conformance with one repair round, blocking deviations gate approval), tests must tag requirements and every functional requirement must have one, deployment files pass static checks, optional real build.
- Limits: the quality of LLM-written code and tests is **unmeasured**. The reference TaskFlow code used by the mock is hand-written.

## Real-model evidence (DeepSeek via OpenRouter, 2026-11-21)

Showcase 1 ran end to end on the university model: P1-P7, a bug report through the Change Studio and a requirement change
propagated to design, code and tests; 23 model calls, 0.074 USD, 0 schema repairs. Details and the phase-by-phase table:
`docs/WINGMAN_2_STATUS.md` ("Echter Lauf"), `showcases/results/01-task-manager-real.md`, artefacts in
`showcases/runs/01-task-manager-real/`. Measured weakness: mutation score 3/6 (CLI entry point and exit code untested).
Showcases 2 and 3 have not been run with the real model yet.

## Verification gap closed at system level (2026-11-21)

Test quality is now analysed deterministically per acceptance criterion and at the application's real boundary (CLI process,
exit codes, persistence across runs; HTTP status codes), surviving mutants carry their location, affected requirements and a
reason, equivalent survivors can be reviewed out with a recorded reason, and every change revalidates an existing deployment.
Evidence: `backend/wingman/tools/testquality.py`, `tests/test_test_quality.py`, `docs/WINGMAN_2_STATUS.md` (root-cause table),
`showcases/runs/01-task-manager-real/reevaluation.json` (deployment now validated for the code after CH-2; the showcase's
own test gaps are identified but not yet closed, which needs one model call).
