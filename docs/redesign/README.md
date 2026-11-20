# Frontend redesign: before / after

Screenshots taken with headless Edge (puppeteer-core) against real project data (ExpenseTracker, created with Gemini) and a
free mock-mode project (task-manager with code and tests). No approvals were clicked and no AI call was made while taking them.

| Before | After |
|---|---|
| `before-home.png`: hero text, big form, system status block | `after-dashboard.png`: project dashboard with attention list and progress |
| `before-requirements.png`: long near-identical cards | `after-requirements.png`: overview, searchable list, detail pane |
| (none) | `after-clarification.png`: one question at a time with progress and a review step |
| (none) | `after-blueprint-dark.png`: Living Blueprint in the dark theme (real stored links) |

Reproduce the browser checks: `frontend/scripts/browser-smoke.mjs` (see the header of that file).

The Requirements phase has its own write-up: [requirements-experience.md](requirements-experience.md).
