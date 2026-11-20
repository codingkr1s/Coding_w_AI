# Requirements Experience 2.0 (P1)

The Requirements phase is now a guided process instead of a dashboard. The P1-P7 phase navigation is unchanged; the
four steps below are the internal flow of P1 and are derived from the stored workflow state (`frontend/src/lib/reqflow.ts`),
never from made-up progress.

| Step | Shown when | Source of truth |
|---|---|---|
| 1 Understand your idea | the Analyst is reading the description | no clarification round yet |
| 2 Clarify details | questions are open (marked "not needed" when none were asked) | `pending_questions`, `clarifications.json` |
| 3 Review requirements | a document exists and is not approved, or approval was reopened | phase status `review` |
| 4 Approve and continue | approved | phase status `approved` |

## What changed on the page

* **Header:** "What should your application do?", one sentence that fits the state, the status, the four steps and
  exactly one primary action (Approve requirements, later Continue to Design). No competing buttons.
* **Summary:** two lines of text, who it is for, a priority count. The long text, roles, assumptions and out-of-scope
  list are behind "More about this project".
* **Groups instead of 10-30 REQ cards:** requirements appear as topics (see "Grouping" below). A row shows only a
  title, a priority dot and the number of criteria. Opening a row shows the detail; "All requirements" always goes back.
* **Level 3 is on request:** "Technical details" shows id, kind, version, the clarification question and answer a
  requirement came from, linked design/code/tests, the Living Blueprint link and recent changes of that requirement.
* **Agent panel:** closed by default on the Requirements page, because the page already shows everything. A saved
  choice always wins. "Improve with AI" opens it on the requirement. Routine system notices are folded into one
  expandable line; the full history stays in the panel and under Activity & history.

## When to use the UI and when to ask the AI

| You want to | Use | AI call? | What you get |
|---|---|---|---|
| Rename, reword, change a criterion, add or delete a requirement | **Edit manually** / Add requirement / Delete | no | saved immediately, versioned |
| Change a priority | the Priority control on the requirement | no | saved immediately |
| Understand a requirement | Improve with AI > Explain | yes, 1 | an explanation in the panel, nothing changes |
| Find missing details | Improve with AI > Check for missing details | yes, 1 | a list of gaps, nothing changes |
| Get a better wording | Improve with AI > Suggest a clearer version | yes, 1 | a **proposal** you accept or reject |
| See the consequences of a change | Improve with AI > What would change if I modify this? | yes, 1 | an assessment (labelled as inferred), nothing changes |
| Something bigger or open-ended | agent panel (type a request) | yes, 1-2 | an answer, or a **proposal** if you asked for a change |
| Read everything once for problems | Review > Review requirements with AI | yes, 1 | findings, each with an optional proposed fix |

Quick checks (missing criteria, no "must", wording) are computed from the text, instantly and without AI. They sit
next to the AI review under "Review" and are labelled as such.

## AI never edits silently

Every AI route is read-only. A change comes back as a **suggestion** (`docs/suggestions.json`): the proposed document,
a rationale, the diff and the requirements version it was made against. Nothing changes until "Accept change". Accepting
goes through the normal edit path (`Orchestrator.edit_requirements`), so versioning, history, "approval reopened" and
"design out of date" behave exactly as for a manual edit. A suggestion made against an older version is reported as
`outdated` and cannot be applied.

This also changes one older behaviour: a change requested in the chat (for example "add a CSV export") used to be
applied directly. It is now a proposal as well. The one exception is the explicit Maintenance "change request" command (P7): it is a
deliberate command, shows its impact before anything is propagated, reopens the approval and keeps applying directly.

The AI review (`docs/ai_review.json`) is explicit and honest about its state: *not reviewed* (no stored result) is
never shown as "no issues"; *in progress*, *failed* (with the error), *issues found* and *no issues found* are separate
states; a review of an older version is flagged as out of date. Opening or navigating the page makes no AI call.

## Approval

"Approve requirements" opens a dialog with the number of requirements per priority, whether quick-check hints or AI
findings are still open, the assumptions the person accepts, and what happens next (the Architect creates the design).
After approval the header says "Approved as version N" and offers Continue to Design; while the Architect works it
says so. Changing approved requirements asks once, and the dialog states the real consequence for this project (the
design is marked out of date, nothing is deleted).

## Grouping (no LLM, no new data)

`frontend/src/lib/groups.ts` is deterministic. Functional requirements are grouped by the words their titles share;
words that mostly start a title with different continuations ("Add X", "Add Y") are treated as verbs and used only as
a last resort; non-functional requirements form "Quality & constraints" (their stored type); the rest is "Other
requirements". If that does not give at least two real topics and a small remainder, the page shows one plain list
instead of a misleading grouping. The function is tested to always return a partition: every requirement exactly once.
Grouping is display-only and does not touch the traceability.

## API changes (all additive)

| Endpoint | Change |
|---|---|
| `POST /api/projects/{id}/chat` | optional `context: {requirement_id: "REQ-n"}`. The Analyst receives that requirement in full (`### Requirement in focus`). Free-text changes are proposals. |
| `GET  /api/projects/{id}/requirements` | adds `suggestions[]` (with computed `outdated`) and `ai_review` (null = not reviewed) |
| `POST /api/projects/{id}/requirements/assist` | `{action: explain\|check\|suggest\|impact, requirement_id, text?}`, 202 |
| `POST /api/projects/{id}/requirements/review` | starts the AI review, 202 |
| `POST /api/projects/{id}/requirements/suggestions/{sid}/accept\|reject` | resolves a proposal; 409 if resolved or outdated |
| `POST /api/projects/{id}/requirements/review/issues/{iid}/accept\|dismiss` | resolves a finding; 409 if resolved or not applicable |

Existing endpoints and stored artefacts are unchanged. Tests: `backend/tests/test_requirements_ux.py`.

## Screenshots

| | |
|---|---|
| `requirements/01-clarify.png` | step 2: one question, visible default, no chat competing |
| `requirements/expense-1-overview.png` | ExpenseTracker (reopened scratch copy): header, summary, topics |
| `requirements/expense-2-group-open.png` | a topic opened |
| `requirements/expense-3-detail.png` | one requirement with technical details |
| `requirements/expense-4-ai-menu.png` | Improve with AI: each entry says what it returns |
| `requirements/05-suggestion.png` | the assistant on a requirement, with a proposal waiting |
| `requirements/07-review-findings.png` | quick checks next to the AI review |
| `requirements/08-approve-dialog.png` | approval dialog |
| `requirements/10-reopen.png` | changing approved requirements |
| `requirements/12-dark.png`, `14-mobile-detail.png` | dark theme, phone width |

The AI answers in these screenshots come from the mock provider (labelled "(mock)"); no Gemini call was made.

## Known limitations

* Grouping is by title words, so it can be coarse ("Expense", "CSV") and falls back to a plain list for projects such as
  a single-entity to-do app. Meaningful names would need a stored grouping from the Analyst (a schema change).
* "What would change if I modify this?" is the Analyst's reading of the document; it does not use the design trace.
* The review checks the document, not the code. Findings that propose a change cover one requirement each.
* Accepting a suggestion in the agent panel does not show the "reopen approval" dialog; the card states the consequence
  instead.
* German UI text is not provided; the interface is in English like the rest of Wingman.
