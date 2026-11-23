# Wingman UX redesign – Validation report

As of 2026-11-21. All runs against a local server with `WINGMAN_LLM=mock` and a throwaway workspace.
**0 real AI requests, 0 USD.** Every check script aborts if the server is not running in mock mode. Browser:
Microsoft Edge (Chromium) headless via `puppeteer-core`.

## 1. Results at a glance

| Check | Result |
|---|---|
| Frontend unit tests (`npm test`, including the new `presentation`, `intent` and graph-ordering tests) | 62/62 passed |
| TypeScript (`tsc --noEmit`) and production build (`vite build`) | clean |
| Browser journey Wingman 2.0 (`scripts/wingman2-smoke.mjs`) | 44/44 passed |
| Browser journey Requirements (`scripts/browser-smoke.mjs`) | 43/43 passed |
| axe-core, WCAG 2.0/2.1/2.2 A + AA, 13 views × light/dark (`scripts/ux-a11y.mjs`) | 26/26 without violations (first run: 22 of 26 with serious violations) |
| Keyboard: skip link, focus after navigation, drawer focus trap, Escape + focus return | 6/6 |
| Assistant by keyboard (open, close, focus returns, overlay < 1280 px with focus trap) | passed |
| Primary buttons per view (1440 and 900 px) | at most 1 per view (after fixing the Maintenance view) |
| Horizontal page scrolling at 900 px, all 13 views | 0 px |
| Backend (`pytest`, full suite) | 218 passed, 8 skipped (Docker/network-dependent), 0 failed |

## 2. Acceptance criteria from the strategy

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Overview is the default; every phase reachable in one click | met | `useHashRoute` (default `overview`), "Build" navigation |
| 2 | At most one primary button per screen | met | automatic count across all 13 views, see 1. Exception: a view in which a Maintenance proposal **and** drift are open at the same time can show two; this state did not occur in the run |
| 3 | "Working" only while a job runs; never "Ready" together with "In progress" | met | `presentation.test.ts` |
| 4 | Assistant closed by default, keyboard-operable, focus returns, no suggestions for completed steps | met | keyboard check; 0 suggestions containing "approve/generate" |
| 5 | Code blockers in exactly one summary + explorer; approval with blockers only via override | met | screenshot `after/1440-light-code.png`, the approval dialog requires a reason |
| 6 | Change Studio starts with free text, no AI on open; categories reachable | met | smoke: "request classified as a requirement change", "recognised as a bug report" |
| 7 | Blueprint starts with a requirement path; full graph reachable; nodes selectable by keyboard | met / partial | path and graph checked by the smoke test; keyboard selection implemented via `onSelectionChange` but **not checked automatically** |
| 8 | Mock artefacts are labelled as simulated | met | header "Simulated AI (mock)", Overview note, Code banner, issue drawer, Evidence badge |
| 9 | axe: 0 critical/serious violations, light and dark | met | 26/26 |
| 10 | No horizontal scrolling at 900 px; 1440/1280/900 checked | met | measurement and screenshots |
| 11 | All features reachable, backend green, no real LLM calls | met | smoke suites, pytest, mock lock |

## 3. Bugs found and fixed during validation
1. **Contrast** (axe, serious): the warning colour `#b45309` on tinted surfaces was 4.26–4.45:1, now `#92400e`. The
   dark-mode accent `#7b70f2` with white text gave 3.85:1, now `#8f86ff` with dark text (≈ 6.5:1).
   Line numbers in code: 2.38:1 → token `slate-500`.
2. **Invalid definition list** in Verification (`dl > div > div > dt`) → valid structure.
3. **Scrollable area not focusable** (Evidence) → content container made focusable.
4. **Skip link left the project view**: `href="#…"` clashed with the hash routing. The link now sets focus via script.
5. **Focus after navigation** did not reach views with a lazily loaded heading. It now retries for up to about one
   second; on the first load there is deliberately no focus change, so the skip link stays the first stop.
6. **Overview recommended "Review code" despite a blocker**: the blocker count was only loaded once code already
   existed (`useRemote` did not react to that state). `useRemote` now takes an additional key.
7. **Intent detection**: "…is accepted, but it must be rejected" was not recognised as a bug (the smoke test failed).
   The rule was extended and is covered by a test.
8. **Two primary buttons** in Maintenance → "Request a change" becomes secondary while drift needs resolving.

## 4. Before / after
`docs/ux/before/` (11 images, old state) and `docs/ux/after/` (15 images: 1440 light/dark, 900, assistant open).
The most important pairs:

| View | before | after |
|---|---|---|
| Entry | `before/requirements.png` (phase 1 as the start, chat open) | `after/1440-light-overview.png` |
| Code | `before/code.png` (banner + list, "Approve code" primary, `__init__.py`) | `after/1440-light-code.png` |
| Changes | `before/change-studio-new.png` (5 categories first) | `after/1440-light-changes.png` |
| Blueprint | `before/blueprint.png` (full graph) | `after/1440-light-blueprint.png`, `after/1440-dark-blueprint.png` |
| Verification | `before/verify.png` (everything stacked) | `after/1440-light-verify.png` |
| Narrow window | — | `after/900-light-overview.png`, `after/900-light-code.png` |

## 5. Backend
`pytest` over the full suite: **218 passed, 8 skipped, 0 failed** (299 s). The only backend change in this phase
concerns `lifecycle.py` (file elements from the AST, a single drift scan as the only source). `test_lifecycle` and
`test_changes` were green immediately afterwards (37 passed).

## 6. Limits of this validation (honest)
- No test with a real screen reader (NVDA/JAWS/VoiceOver). Only axe rules and keyboard flows were checked.
- axe is known to find only part of the WCAG problems. Understandability, the order of announcements and target sizes
  in the dense graph cannot be fully checked by machine.
- All screens show mock artefacts, so the content comes from the TaskFlow fixture. The real showcase was not changed
  or regenerated for navigation.
- No user study. The assessment of understandability is based on heuristics (NN/g, Carbon, WCAG), not on
  measurements with people.
- Keyboard selection in the full graph is implemented but not checked automatically.
- `puppeteer-core` and `axe-core` are only installed with `--no-save`. To use the check scripts, install them locally
  (see the script headers).

## 7. Reproduce
```bash
# Backend (mock, throwaway workspace)
cd backend && WINGMAN_LLM=mock WINGMAN_WORKSPACE=<scratch> .venv/bin/python -m uvicorn wingman.main:app --port 8023
# (on Windows: .venv/Scripts/python.exe)
# Frontend
cd frontend && npm run build && npm test && npm i --no-save puppeteer-core axe-core
BASE=http://127.0.0.1:8023/ WORKSPACE=<scratch> SHOTS=<dir> node scripts/ux-shots.mjs
BASE=http://127.0.0.1:8023/ PROJECT=<id from ux-shots> node scripts/ux-a11y.mjs
BASE=http://127.0.0.1:8023/ WORKSPACE=<scratch> node scripts/wingman2-smoke.mjs
BASE=http://127.0.0.1:8023/ node scripts/browser-smoke.mjs
```
