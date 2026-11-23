# Design QA: validation, self-repair and grouped review

As of 2026-11-23. No real DeepSeek request was made during this work: all runs used the mock provider, recorded
artefacts and copies of the real project.

## A. Root cause

The 11 errors, 6 warnings and 5 notes reported for `LibraryManager` go back to **one** fault, not eleven.

| Version | Origin | `actors` | Rule errors |
|---|---|---|---|
| Design v1 | `architect.design` (DeepSeek) | `[Librarian]` | 0 |
| Design v2 | `architect.revise` in the auto-fix (DeepSeek) | `[]` | 11 |

- The AI review of v1 found 3 content errors (recalculation of copies, error handling, menu size). The automatic fix
  sent them to the Architect.
- Its answer (`architect.revise`, traceable in the project's LLM cache) literally contained `"actors": []`.
- All 11 use cases and 6 sequence diagrams still name "Librarian". This produced 11 errors
  ("UC-n names the actor 'Librarian' …") and 6 warnings ("SEQ-n has the participant 'Librarian' …").
- Nothing else was removed: the v1 → v2 comparison shows only `actors` as deleted. The three real fixes
  (7 new error classes, SEQ-6, DD-6/DD-7) are correct in v2.

The validator was not wrong. The rule reported a real problem. Contributing causes:

- **Contradiction in the prompt:** `architect_design.md` said "Actors are … never classes or job titles". "Librarian"
  is a job title and at the same time the only user role in the requirements.
- **No completeness rule:** `architect_revise.md` did not require unchanged lists to be returned in full. An empty list,
  however, deletes its contents.

The 5 notes ("UC-n realizes a must requirement but has no sequence diagram") are a known trade-off, not an error. The
prompt allows at most 5 sequence diagrams, and the project has 11 use cases with must requirements.

The 5 AI warnings (L-4 to L-8) are genuine content findings, for example PEP 604 types versus the Python 3.9
requirement. They have their own causes and stay visible individually.

## B. Why the Architect → Reviewer loop failed

1. **Only one round:** after the fix, only the rule check ran. It found the new errors, but there was no second round
   and no comparison with v1.
2. **No regression protection:** `unrequested_changes` existed but was not called in the auto-fix loop. The
   disappearance of `actor:Librarian` went unnoticed.
3. **Feedback per finding instead of per cause:** with eleven identical errors, the Architect would have received
   eleven lines.
4. **Silence on AI errors:** AI findings with severity "error" were removed without comment after the fix. Whether they
   were actually resolved was never checked.

## C. Structural validation

- **Cause key:** every rule finding now carries `rule` and `subject`, e.g. `undefined-actor` / `Librarian`. All 25
  rules are tagged; the fields are optional and backward compatible. Older reports, such as the real LibraryManager
  report, are matched via their message texts. A test makes sure both ways produce the same groups.
- **`group_findings`** groups:
  - reference errors by subject (the same broken name);
  - gaps by rule (e.g. "5 use cases without a sequence diagram");
  - participant warnings in sequence diagrams that name an undefined actor, under that actor's group;
  - AI findings stay one item each.
- The rules themselves were not weakened. Still checked:
  - actors, use cases, classes, methods in sequences, relationships, components, connectors, deployment;
  - requirement coverage, duplicates, naming conventions.
- The review view re-checks the current model on every load, without AI. Counts and groups are therefore correct
  immediately after a repair.

## D. Deterministic repair

There are four kinds of repair, each with a justification ("evidence"), a change preview and the elements it touches.

**Automatic (`safe`)**, only on a freshly generated, not yet approved design, and logged:

| Repair | Condition | Example |
|---|---|---|
| Normalise spelling | exactly one defined name matches up to case, spaces, `-`, `_` | `librarian` → `Librarian`, `TaskRepo` vs `taskrepo`, `addTask()` → `add_task()` |
| Restore an actor | the previous version defined it, references still exist, the change note does not mention it | the LibraryManager case |
| Remove identical duplicates | all copies have identical content | duplicated use case |

**Suggestion only** (needs a click plus confirmation, never applied automatically):

- Create an actor from a user role in the requirements (no previous version). Wingman assumes it is a human.
- Restore a class or component from the previous version. The removal may have been intended.
- Restore an actor when the change note mentions it.

**Deliberately not repaired:**

- An actor without evidence, e.g. "Clock": otherwise Wingman would be inventing architecture.
- Ambiguous spellings (two matching names).
- Duplicates with different content.
- All AI findings.

**Checking every repair (`verify_repairs`):**

- The targeted groups must disappear.
- No new blocking problems may appear.
- `design_diff` may only show the announced elements.

If any check fails, nothing is applied. Every repair creates a new design version; the old one stays in the history.
Approval gates stay unchanged: a repair to an approved design sets it back to "review".

**Improved loop (`_review`):**

1. The rule check groups the findings. One line per cause goes to the Architect, with the affected elements and the
   instruction "return all other elements unchanged".
2. After the revision, Wingman safely repairs whatever the previous version provides evidence for, then the rule check
   runs again.
3. Unrequested deletions and newly introduced errors are reported in the chat.
4. At most 2 AI revisions. If the blocking causes are the same as before the last attempt, Wingman does not ask again.

**Prompts** (1–2 lines each):

- "Librarian" and "Customer" are explicitly valid actors; the user roles from the requirements are used.
- Every referenced name must be defined exactly.
- Revisions return all lists in full; an empty list deletes.

## E. User interface

Without any AI call, the review view is now structured as follows:

- **Reviewer header:** "11 blocking findings from 1 root cause. Normal approval is blocked until they are resolved."
  and "27 findings grouped into 7 problems by cause."
- **One card per cause:**
  - title ("Undefined actor: Librarian"), number of findings and origin (rule or AI);
  - a plain explanation ("11 use cases and 6 sequence diagrams refer to the role 'Librarian', but the role is
    missing …");
  - expandable: affected elements as links and technical details (the original messages).
- **Actions, only when they actually work:**
  - "Apply safe repair" (green, "no AI call") with a preview, the evidence and a note about the new version;
  - "Review suggested fix" for suggestions: first a preview, then a confirmation checkbox, then "Apply this fix";
  - "Ask the Architect to fix": one AI call for this cause only; the result is checked again. If the budget is used up
    (project limit or the provider's daily budget), the button is disabled and states the reason.
  - Several safe repairs can be applied together.
- **Progress and result:** while work is running, the card shows whether an AI call is in progress. Afterwards,
  "Last fix: …" shows what was applied, what is resolved and what remains open. The texts come from the server and
  are not made up.
- **Overview:** the next step reads "The design has 11 blocking issues from 1 root cause", and the button
  "Resolve design issues" leads straight to the review.
- **Deliberately left out:** there is no "Defer issue" action. Without being stored in the backend it would only be
  cosmetic.

## F. Approval

- **With blockers:**
  - main button "Resolve design issues", plus a red note "Approval is blocked: … The code would be generated from an
    inconsistent design."
  - "Approve with override…" is now only an unobtrusive secondary button.
  - The dialog lists the causes with counts instead of eleven identical lines, and names the risk (the design becomes
    the contract for the code).
  - It requires a reason of at least 5 characters. The button is labelled "Override and approve".
- **Backend still strict:** an approval without a reason is rejected (test); an approval with a reason is logged as
  "override" in `changes.jsonl` (test).
- **Without blockers**, "Approve design" is the main button again.

## G. Test results

| Check | Result |
|---|---|
| Backend pytest (full suite) | 242 passed, 8 skipped (previously 218 + 8), 0 failed |
| of which new: `tests/test_design_quality.py` | 24 passed |
| Frontend unit tests (`npm test`) | 65/65 passed (4 of them new or extended) |
| TypeScript (`tsc --noEmit`) | clean |
| Production build (`npm run build`) | successful |
| `scripts/design-review-check.mjs` (new, browser, copy of LibraryManager) | 17/17 passed, including axe light/dark with no serious violations |
| `scripts/wingman2-smoke.mjs` | 44/44 |
| `scripts/browser-smoke.mjs` | 1st run 42/43, 2nd run 43/43 |

On the first run of `browser-smoke.mjs`: the failing check was "the Living Blueprint still renders". The script waits
a fixed 1.8 s for the lazily loaded Blueprint view; that part was not changed.

The new backend tests cover:

- grouping (the real case and old reports);
- safe restoration while keeping all other elements;
- suggestion instead of automatic repair without history and when the removal is mentioned;
- no evidence means no repair;
- spelling variants for actor, class and method; ambiguous cases;
- two missing actors; removed class; duplicates;
- rejection of repairs that change more than announced;
- loop: one call with repair, no repeat on the same error, a second round only for new errors;
- API: groups and repair including versioning;
- approval without and with override;
- targeted fix and budget stop without any change.

Screenshots: `docs/ux/design-review/01–04`.

## H. Cost

- **No cost from repair and grouping:** the repair layer, the grouping and the re-check on load run without an LLM.
- **No second AI call in the LibraryManager case:** the restoration happens without AI.
- **No repeats for unchanged errors:** identical blocking causes do not trigger a second request.
- **Shorter feedback to the Architect:** one line per cause instead of per finding.
- **Targeted fix:** sends only the selected causes. The re-check afterwards is rule-based; no second AI review follows.
- **Budget:** the budget manager and cache are unchanged. When the budget is used up, the AI fix is disabled in
  advance. If a limit is still reached, nothing changes (test), and the deterministic repairs remain available.
- **Cache:** the prompt changes alter the cache key of the Architect tasks. An exactly repeated earlier run would
  therefore not serve these two calls from the cache.

## I. LibraryManager re-processed

The real project was **not** changed. The checksums of `design/model.json` and `design/review.json` match the
manifest, the history still has 2 design versions, and the last change comes from the DeepSeek run at 08:20.
Testing used copies: fixtures in `backend/tests/fixtures/actor_loss` and a throwaway copy for the browser.

Opening the project with the new code, the review shows 7 groups instead of 27 individual cards. One of them blocks
("Undefined actor: Librarian") and offers the safe repair "Restore the actor 'Librarian'". One click creates v3:

- only `actor:Librarian` is added;
- 0 blocking errors; the AI warnings remain;
- "Approve design" is the main button again.

If the same DeepSeek answer arrived in the auto-fix loop today, Wingman would restore the actor before saving
(tested with exactly this answer) and report it in the chat. The click was not applied in the real project; that is
left to the developer.

## J. Open points

- **Real DeepSeek run:** not yet checked whether the sharpened prompts keep the actor list reliably in future. That
  needs a real run (requires approval). The repair path catches the fault regardless.
- **Developer changes via chat:** `_revise_design` still does not repair automatically, so the developer decides.
  The repair is, however, immediately available in the Review tab.
- **AI findings after a fix:** they are not re-checked automatically, because that would cost another AI review. They
  stay visible as "not re-checked" warnings.
- **Sequence diagram limit:** the trade-off "at most 5 diagrams" versus "every must requirement" is not resolved, only
  grouped honestly as a note.
- **No "Defer":** see E.
- **Restart needed:** the grouped view needs the new backend; without `quality` it shows the stored findings as a
  plain list. After a backend restart, everything is there.
