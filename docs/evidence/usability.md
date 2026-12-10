# Usability evidence (criterion C3)

No external user study was run, and none is claimed. This page lists what the repository can show about usability,
with the file that shows it. All browser results below are **RECORDED** from earlier runs (21 to 24 Nov 2026, local
server in mock mode, Edge/Chromium via `puppeteer-core`, no AI calls). They were **not re-run** for this document, and the
UI has changed since: treat the counts as historical.

## Developer journey and where each step lives in the UI

| Step | UI | What the developer controls | Evidence |
|---|---|---|---|
| Create a project | Home | Idea text, optional clarifying questions (max. 2 rounds, defaults can be accepted) | `docs/redesign/README.md`, screenshots `docs/redesign/after-clarification.png` |
| Review requirements | Requirements | Edit inline or by chat, see provenance, review rounds, approve | `docs/redesign/requirements-experience.md`, `docs/redesign/after-requirements.png`; check script `frontend/scripts/browser-smoke.mjs` (43/43 on 21 Nov) |
| Review UML | Design | One model, five rendered views, "why?" and alternatives in the chat, Reviewer findings tab | `docs/ux/design-review/`, `docs/ux/after/1440-light-design.png` |
| Inspect code | Code | Code viewer with trace tags and requirement chips, deviations list, in-app edit tracked as drift, guarded writer, approval with blockers only by override with a reason | `docs/ux/after/1440-light-code.png` |
| Run tests | Tests | Run, failure groups, diagnosis with diff, apply or reject, mutation testing | `docs/ux/p5-testing/`, `frontend/scripts/p5-testing-check.mjs`, `test-diagnosis-check.mjs` |
| Deployment | Deploy | Generated files, static checks, build and start, "Verified" only after build, start and health answer; diagnosis of failures | `docs/ux/deploy/`, `frontend/scripts/deploy-check.mjs` |
| Run & Preview | Run & Preview | Start the generated app in its own container and open it | `docs/RUN_PREVIEW_VALIDATION.md`, `frontend/scripts/run-preview-check.mjs` |
| Maintenance | Change Studio, Maintenance | Free-text request, impact preview, plan approval, code-diff approval, restore, drift scan with a direction choice | `docs/ux/changes-blueprint/`, `docs/final/changes-blueprint.md` |
| Trace and evidence | Blueprint, Trace, Evidence, Verification, Activity | Requirement → use case → class → code → test, "why verified", agent activity with cost | `docs/ux/final-evidence/`, `docs/final/evidence-activity-fallback.md` |

The concrete end-to-end journeys are best inspected with the three showcases, which can be imported without any LLM
call (`showcases/README.md`).

## Measured usability properties (RECORDED in `docs/UX_VALIDATION_REPORT.md`, 21 Nov 2026)

- Accessibility: axe-core, WCAG 2.0/2.1/2.2 A and AA, 13 views in light and dark: 26/26 without violations (the first run
  found serious contrast violations in 22 of 26; they were fixed).
- Keyboard: skip link, focus after navigation, drawer focus trap, Escape returning focus: 6/6; assistant operable by
  keyboard.
- At most one primary button per view; no horizontal scrolling at 900 px width in all 13 views.
- Mock output is labelled "Simulated AI (mock)" so that canned data cannot be mistaken for AI results.
- Unavailable states are shown explicitly instead of fake success (for example: Docker not running, tests not run,
  deployment not verified). The "Verified" badge appears only after a real container check.
- Error handling recorded in `docs/quality-audit/REPORT.md` (26 Nov): failed saves no longer discard the user's input, and an
  HTTP 404 on one action no longer replaces the whole workspace with "Project not found" (both were defects before the fix).

## What this does not show

- No real users: the checks are scripted. `docs/GRADE_PLAN.md` proposed a small user test with the SUS questionnaire; no
  results are in the repository.
- Some real model steps take up to about 108 s; the UI shows live activity, but a fully live demo needs patience or an
  imported showcase.
- Frontend logic tests: 155/155 pass (EXECUTED 9 Dec 2026, `cd frontend && npm test`).

To re-run the mock browser journey: start the server in mock mode (`.\start.ps1 -Mock`, or `WINGMAN_LLM=mock` with a
scratch `WINGMAN_WORKSPACE`), `npm i --no-save puppeteer-core` in `frontend/`, then follow the header of
`frontend/scripts/browser-smoke.mjs`. The scripts refuse to run unless the server is in mock mode.
