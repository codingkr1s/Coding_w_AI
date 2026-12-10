# Wingman documentation index

Start with the [root README](../README.md). This index points to the current documents first and marks historical
ones as such. **Historical** means: true when it was written, kept unchanged as evidence, possibly superseded since.
Dates are 2026.

## Current, written for reviewers

| Topic | Document |
|---|---|
| Architecture, design decisions | [architecture.md](architecture.md) (the first agent table lists the original four agents; the P4-P7 section covers Developer, Tester and DevOps; see also the agent page below) |
| Agents, tool permissions, recorded tool use | [evidence/agent-architecture.md](evidence/agent-architecture.md) |
| Maintenance and consistency (C2) | [evidence/maintenance-evaluation.md](evidence/maintenance-evaluation.md) |
| Design-driven change, completed end to end (C2) | [Tic-Tac-Toe CH-5](../showcases/01-tictactoe/evidence/design-change/README.md) |
| Test quality, injected defect, suite status (C7) | [evidence/test-quality.md](evidence/test-quality.md) |
| Usability evidence (C3) | [evidence/usability.md](evidence/usability.md) |
| Showcases (C6) | [../showcases/README.md](../showcases/README.md) |
| 12-minute demo script | [DEMO.md](DEMO.md) |
| Development log, AI tools used | [LOG.md](LOG.md) |

## By theme

1. **System architecture.** [architecture.md](architecture.md); implementation: `backend/wingman/` (see the layout in the root README).
2. **Agent design and tool permissions.** [evidence/agent-architecture.md](evidence/agent-architecture.md); code: `backend/wingman/agents/`, `backend/wingman/tools/registry.py`; real-model tool validation: [REAL_AGENT_TOOL_VALIDATION.md](REAL_AGENT_TOOL_VALIDATION.md) with raw data in [validation/](validation/) (23 Nov, historical).
3. **Orchestration and approval gates.** [architecture.md](architecture.md) (state machine, hand-offs); `backend/wingman/orchestrator.py`, `lifecycle.py`.
4. **P1-P7 workflow.** Root README table; [DEMO.md](DEMO.md); phase-specific reports: [redesign/requirements-experience.md](redesign/requirements-experience.md) (P1), [TESTING_RELIABILITY_AND_REVIEW.md](TESTING_RELIABILITY_AND_REVIEW.md) and [TEST_DIAGNOSIS_REPORT.md](TEST_DIAGNOSIS_REPORT.md) (P5), [RUN_PREVIEW_IMPLEMENTATION.md](RUN_PREVIEW_IMPLEMENTATION.md), [RUN_PREVIEW_SECURITY.md](RUN_PREVIEW_SECURITY.md) and [RUN_PREVIEW_VALIDATION.md](RUN_PREVIEW_VALIDATION.md) (P6 preview).
5. **Testing and quality assurance.** [evidence/test-quality.md](evidence/test-quality.md); [final/testing.md](final/testing.md); [quality-audit/REPORT.md](quality-audit/REPORT.md) (26 Nov audit: 60 suspected problems, 45 confirmed and fixed, 14 open; historical); [BROWSER_CHECKLIST.md](BROWSER_CHECKLIST.md).
6. **Maintenance and consistency.** [evidence/maintenance-evaluation.md](evidence/maintenance-evaluation.md); [final/changes-blueprint.md](final/changes-blueprint.md); [WORKFLOW_RELIABILITY_FIXES.md](WORKFLOW_RELIABILITY_FIXES.md), [WORKFLOW_AUDIT_FIXES.md](WORKFLOW_AUDIT_FIXES.md) (historical).
7. **Showcase evidence.** [../showcases/README.md](../showcases/README.md) and each showcase's `README.md` and `evidence/` folder.
8. **Benchmark experiments.** [../showcases/tictactoe-model-benchmark/README.md](../showcases/tictactoe-model-benchmark/README.md): one Tic-Tac-Toe task, three models, 16 independent browser checks; exploratory, one run per model.
9. **Usability.** [evidence/usability.md](evidence/usability.md); [UX_VALIDATION_REPORT.md](UX_VALIDATION_REPORT.md), [DESIGN_QA_REPORT.md](DESIGN_QA_REPORT.md), [UX_REDESIGN_STRATEGY.md](UX_REDESIGN_STRATEGY.md), screenshots in [ux/](ux/) and [redesign/](redesign/).

## Historical development reports

Written during development, each describing the state at its date. Numbers in them (test counts, "not verified", plans
for later work) are **not** the final state; the current figures are in the root README and the evidence pages.

- Plans and status: [GRADING.md](GRADING.md) (21 Nov; criteria mapping, superseded where it says the real-model showcases were not run), [GRADE_PLAN.md](GRADE_PLAN.md) (23 Nov; internal plan, several items done or dropped), [WINGMAN_2_STATUS.md](WINGMAN_2_STATUS.md) (23 Nov), [ENGINEERING_INTELLIGENCE_PLAN.md](ENGINEERING_INTELLIGENCE_PLAN.md), [ENGINEERING_INTELLIGENCE_STATUS.md](ENGINEERING_INTELLIGENCE_STATUS.md), [ENGINEERING_INTELLIGENCE_VALIDATION.md](ENGINEERING_INTELLIGENCE_VALIDATION.md), [FINAL_PRODUCT_IMPROVEMENT_PLAN.md](FINAL_PRODUCT_IMPROVEMENT_PLAN.md), [FINAL_PRODUCT_IMPROVEMENT_STATUS.md](FINAL_PRODUCT_IMPROVEMENT_STATUS.md), [FINAL_PRODUCT_VALIDATION.md](FINAL_PRODUCT_VALIDATION.md), [UX_WORKFLOW_REFINEMENT_PLAN.md](UX_WORKFLOW_REFINEMENT_PLAN.md), [VALIDATION_REPORT.md](VALIDATION_REPORT.md), [ASSISTANT.md](ASSISTANT.md).
- Earlier showcase material: [../showcases/results/](../showcases/results/) and [../showcases/runs/01-task-manager-real/](../showcases/runs/01-task-manager-real/) (a first, command-line "Task Manager" run on the real model, 21 Nov, and a mock run), the scenario files `showcases/0*.json`. These predate the three final showcases and are not part of them. The deliberate-bug demonstration of that run is `runs/01-task-manager-real/maintenance/changes/CH-1.json`.
- The Tic-Tac-Toe project that existed before the final showcase is kept in the Git history of `showcases/` before commit `e6ebf97`.
