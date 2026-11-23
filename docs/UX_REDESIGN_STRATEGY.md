# Wingman UX redesign – Strategy

As of 2026-11-21. Basis: four read-only research subagents (UX research, audit of the existing frontend, design
system/architecture, accessibility) and the observed problems A–I. The official `frontend-design` skill was **not
installed** in this environment and was not used; its principles (a clear aesthetic direction, its own identity,
restraint) were applied by hand.

## 1. Problems (verified in the code)

| # | Problem | Cause in the code |
|---|---|---|
| A | Everything visible at once | 7 phases + 5 cross-cutting entries at the same level (`PhaseRail.tsx`), chat fixed at 380 px and opened automatically from 1280 px (`Workspace.tsx`), up to two banners stacked |
| B | "Ready to generate code" + badge "In progress" | the backend writes `active` both for "agent is working" **and** "ready/waiting"; the UI maps `active` → "In progress"; only `attentionFor` tells them apart, via a regex on the note text |
| C | Outdated chat | suggestion chips hard-coded (`ChatPanel.tsx:39-45`), ignore the view and approval status ("Approve the design" after approval); header always says "Waiting for you"; grouping swallows action buttons; "developer" (human) vs. "engineer" (AI developer) looks like duplication |
| D | Deviations shown in 7+ places | rail note, NextStep, banner, list, dialog, chat, drift counts; two sources (frozen `manifest.deviations` vs. the current drift scan) contradict each other |
| E | "Approve code" primary despite blockers | primary button independent of blockers; the dialog lists blockers under "Verified" |
| F | Change Studio asks for the category first | 5-card choice before the text field |
| G | Blueprint graph unreadable | all nodes/edges, no crossing reduction, `fitView` shrinks everything |
| H | Inconsistent density | 5 different container widths, internal grading codes ("C2 · C5") in headings, the code view opens `__init__.py` |
| I | Mock code looks real | the mock returns TaskFlow for every idea; a fallback attributes the design classes to it; the header shows the server mode instead of where the artefacts came from |

## 2. Research basis (excerpt; sources in the subagent report)
- Progressive disclosure, at most two levels, "summary first, evidence on demand" (NN/g).
- A small status vocabulary, never colour alone, lifecycle status kept separate from check results (Carbon, GitHub Checks).
- Confirmations only for real consequences; buttons name the outcome (NN/g Confirmation Dialogs).
- Assistant: one entry point, says what it sees, suggestions that fit the page, not permanently open (NN/g AI chatbots, HAX).
- Large graphs: "Search, show context, expand on demand" (van Ham & Perer; Nx Project Graph).
- WCAG 2.2 AA: 2.4.11 focus not obscured, 2.5.8 target size, 4.1.3 status messages, 1.4.1 use of colour, contrast.

## 3. Decision: one direction
**"Calm precision"**: neutral surfaces, one violet accent, Inter + JetBrains Mono, few clear states.
One question per page: *What needs me right now?*

### Information architecture
```
Project
  Overview            ← new entry point (default view)
Build                 ← the seven required phases, compact with status (icon + text for screen readers)
  P1 Requirements · P2 Design · P3 Refinement · P4 Code · P5 Tests · P6 Deployment · P7 Maintenance
Explore
  Changes · Living Blueprint · Verification
Insights
  Evidence · Activity & budget
```
Assistant: closed by default, one button in the header; docked from 1280 px, below that an overlay with a focus trap.

### Presentation layer (deterministic, `src/lib/presentation.ts`)
The single place that derives, from `ProjectMeta` + `busy` + the running job + loaded data:
- **Display status per phase** (one vocabulary): Not started · Ready to start · Working · Needs your input ·
  Needs your review · Approved · Out of date · Failed · Blocked. "Working" only when a job of this phase is running.
- **Next action** (one), priority: running → error/blocked → pending changes → input needed → review →
  out of date → ready → done.
- **Assistant suggestions** per view and state; never an approval for something already approved, never "Generate"
  for something already done.
- **Origin of artefacts** (mock/real) from the stored LLM events.

## 4. Screen by screen
| View | New |
|---|---|
| Overview | project description, phase timeline, **one** next-action card, "Needs attention", verification line, artefact tiles, links to Blueprint/Changes |
| Code | header with status + summary; **one** problem line ("4 blocking deviations" → "Review issues"), problem explorer as a drawer (grouped, with a jump to the file); primary action "Review issues" when there are blockers, approval then only secondary as "Approve with override…"; mock notice |
| Change Studio | "What would you like to change?" – one text field, examples, deterministic classification as an editable chip, categories under "Advanced"; flow *Understand → Impact → Review → Apply → Verify*; impact first as one sentence |
| Living Blueprint | default: **requirement path** (list on the left, one path requirement → use case → class → code → tests, four answers at the top); full graph as a second mode with crossing reduction and muted edges; matrix stays |
| Verification | headline + six properties, details in tabs (Requirements · Test strength · Architecture) |
| Requirements/Design/Tests/Deploy/Maintenance | consistent page header without internal codes, one primary action, same width |
| Assistant | says which context it sees; suggestions that fit the view; "This phase" / "Full history"; note that sending triggers an AI request |

## 5. Design system
Semantic tokens (`--color-fg`, `fg-muted`, `success/warning/danger/info` with light/dark) alongside the existing slate
inversion (gradual migration, no big bang); contrast of small grey text increased; 2 px accent focus ring;
`prefers-reduced-motion` also for JS scrolling and pulsing. Components: `PageHeader`, `NextActionCard`, `StatusBadge`
(the only vocabulary), `IssueSummary` + `IssueDrawer`, `Drawer`, `Disclosure`, `EmptyState`.

## 6. Implementation plan
1. Presentation layer + tests. 2. Shell (navigation, Overview, assistant). 3. Code, Change Studio, Blueprint.
4. Remaining views. 5. Tokens/accessibility. 6. Browser validation (puppeteer-core + axe-core, neither as a project
dependency), before/after screenshots. 7. Stabilisation.

## 7. Acceptance criteria (checkable)
1. Overview is the default; each of the 7 phases is reachable in one click.
2. No screen shows more than **one** primary button.
3. A phase shows "Working" only while its job runs; "Ready to start" never together with "In progress".
4. The assistant is closed by default; opens/closes by keyboard, focus returns; never suggests completed steps.
5. Code: blockers appear in exactly one summary + explorer; approval with blockers only via override with a reason.
6. Change Studio starts with free text, no AI request on opening; categories still reachable.
7. Blueprint starts with a requirement path; full graph reachable; nodes selectable by keyboard.
8. Mock artefacts are visibly marked as simulated.
9. axe (wcag2a/aa, 21aa, 22aa): 0 critical/serious violations on the main views, light and dark.
10. No horizontal scrollbar at 900 px; views checked at 1440/1280/900.
11. All previous features reachable; backend tests still green; no real LLM calls in tests.
