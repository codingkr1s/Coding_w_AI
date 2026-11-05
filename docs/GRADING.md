# Grading evidence (C1-C7) and verification status

Status vocabulary: **Implemented** (code exists) / **Unit-tested** / **Integration-tested** (real components, mock LLM) /
**Runtime-verified** (observed running, outside the test suite) / **Not verified** / **Blocked**.
Nothing below has been run against a real LLM or a real Docker daemon unless it says so (see "Not verified").

## Verification summary (what was actually executed)

| Item | Status | Evidence |
|---|---|---|
| Backend test suite | 129 passed, 11 skipped (3 PlantUML server, 7 live Gemini, 1 symlink on Windows); see docs/VALIDATION_REPORT.md | `cd backend && python -m pytest` in a clean venv, last run on this branch |
| Frontend | typecheck + production build pass | `cd frontend && npm run build` |
| P1-P7 over HTTP (mock LLM, local-unsandboxed runner) | Integration-tested | `backend/tests/test_e2e_http.py` |
| Mutation demo (defect -> failing test -> diagnosis -> fix -> green) | Integration-tested | `test_lifecycle.py::test_mutation_is_detected_diagnosed_fixed_and_rerun_green`; `showcases/results/01-task-manager-mock.md` |
| Docker sandbox, container build and start | **Not verified, blocked**: Docker daemon not running on the development machine | command line asserted in `test_codetools.py::test_docker_test_command_is_locked_down` |
| Real LLM runs (Anthropic, Gemini) | **Not verified**: no API spend was authorised | `scripts/run_showcase.py` is ready |
| UI in a browser | **Not verified**: browser extension not connected | typecheck/build only |
| Showcases 2 and 3 | **Not run** | scenarios in `showcases/` |

## C1 Phases beyond coding
- Implemented: P1 requirements, P2 design, P3 refinement, P4 code, P5 tests, P6 deployment, P7 maintenance, each with an agent, a UI workspace and an approval gate (`lifecycle.py`, `orchestrator.py`, `frontend/src/components/*View.tsx`).
- Verify: `test_e2e_http.py`; demo guide `docs/DEMO.md`.
- Limits: P6 container verification needs Docker; all real-LLM quality is unmeasured.

## C2 Alignment under change
- Requirement -> design: stale marking + propagation (`orchestrator._propagate`, `_mark_stale`).
- Design -> code/tests/deploy: staleness, drift scan, "update code from design" proposal with diff and explicit apply (`lifecycle._reconcile`, `_apply_proposal`).
- Code -> design: AST comparison and deterministic design update (`tools/drift.py: compare_design_code, apply_code_to_design`), hash manifest detects hand edits (`tools/codewriter.py`).
- Impact preview before changing (`tools/codetrace.py: impact`), change history with before/after id sets (`changes.jsonl`, Maintenance tab).
- Verify: `test_lifecycle.py` (drift, reconcile, change request, impact), `test_codetools.py` (each drift kind).
- Limits: structural drift only (classes, methods, parameters, bases, enum values); behaviour inside method bodies is not compared. Requirement edits after code exists are propagated through the design but test regeneration is a manual step. `design_to_code` quality depends on the LLM (mock returns no files).

## C3 Usability
- Phase rail with statuses (incl. failed/blocked), approval buttons, override with recorded reason, live activity, diff previews before any overwrite, Windows start script (`start.ps1`), explicit unavailable states instead of fake success.
- Limits: not checked in a browser in this session; accessibility basics only (labels, aria-expanded).

## C4 Agent architecture and documentation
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
- Enforced: code must match the design (AST conformance with one repair round, blocking deviations gate approval), tests must tag requirements and every functional requirement must have one, deployment files pass static checks, optional real build.
- Limits: the quality of LLM-written code and tests is **unmeasured**. The reference TaskFlow code used by the mock is hand-written.
