# Root cause: why the move counter never appeared in the Gemini applications

Evidence: `runs/<model>/project-export/maintenance/changes/CH-1.json` (plan, impact, steps, code changes) and
`.wingman/events.jsonl` (the Developer's activity line names the files it received). Code references are to Wingman
`26faf01`, before the fix.

## 1. The functional change was classified as a design change

The maintenance request was submitted with kind `auto`. `classify()` in `backend/wingman/tools/change_intent.py`
checks the request against fixed patterns in order. Nothing matched until `DESIGN_RE`, which found "architecture" in
the sentence *"Keep the existing architecture and functionality."* (and "UML design" in *"Analyze the impact on
requirements, UML design, code, and tests"*). Every CH-1 records this:

> intent_reason: Suggested by Wingman: the request is about the structure of the software ("architecture").

Those sentences say what to **keep** and how to **proceed**. They do not say what changes. The rule (*"must start
at zero, increase by one …"*) and the feature (*"Add a move counter … Display …"*) were ignored.

## 2. Consequence: no requirement, so no test

A design change skips the Analyst (`_analyze_design` sends the request to the Architect only), so
`requirements_diff` stayed empty. `tests_to_write` contains only **added functional requirements**, so it stayed
empty too (`tests_to_write: []`, `tests_written: false` in all three plans). All three Architects noted this
themselves, for example Gemini Flash: *"A new functional requirement (e.g., REQ-12) for move tracking should be added
to the SRS"*. Nothing acted on it.

## 3. main.py was outside the impact analysis

`_plan_impact` derives the files to change from the classes the Architect's design diff **changed** (`confirmed`),
mapped through `module_map(design)`. Classes that are only linked (`direct`, `inferred`) are listed but not
changed.

| Run | Where the page is rendered | Classes the design diff changed | Files given to the Developer |
|---|---|---|---|
| DeepSeek | `controllers.py`, class `BoardController` (HTML string) | BoardController, Game, GameService | controllers.py, models.py, services.py |
| Gemini Flash | `main.py`, function `create_app.read_root` (HTML+JS string); JSON from `GameController` | Game, GameService | models.py, services.py |
| Gemini Pro | `main.py`, module-level HTML string; JSON from `GameController` | GameService, GameSession | models.py, services.py |

`main.py` contains no design class, so no design element can ever map to it. In Gemini Flash the JSON controller
(`GameController`) was only `direct`, so it was not changed either: its `get_game_state()` builds the response field by
field and never returned the counter. In Gemini Pro the controller returns the `GameSession` object itself, so the
counter reached the JSON, but the page never read it.

## 4. The Developer's context was incomplete

`_propose_code` passes exactly those files to `Developer.revise`. The events log records:
- DeepSeek: *"Updating tic_tac_toe_web_game/controllers.py, …/models.py, …/services.py"*
- Gemini Flash: *"Updating tic_tac_toe_global_web_app/models.py, …/services.py"*
- Gemini Pro: *"Updating tic_tac_toe_web_game/models.py, …/services.py"*

A file the Developer returns outside this list is dropped (`allowed` filter, risk *"files outside the requested
modules"*). So the Gemini Developers could not have changed the page, even if they had wanted to.

## 5. Platform context, model output, or both?

**Mainly the platform.** The UI was unreachable for both Gemini runs. A model can influence which classes its
Architect changes: DeepSeek's design put the page inside a design class, and its Architect changed that class. So the
model's own architecture decided whether Wingman's class-based impact happened to cover the page. Under equal
platform conditions the outcome was not a fair measure of the models' maintenance ability.

## 6. Verification could not notice

Verification ran the regression suite and compared structure. Nothing checked whether a user-visible change reached
the page. Both Gemini plans ended as `completed` or as failing only because of the old test problems, never because
the counter was invisible.

## 7. The smallest generalizable correction (implemented)

| Where | Change |
|---|---|
| `tools/change_intent.py` | Clauses that keep things unchanged (*keep/preserve the existing …*, *do not change …*) and process clauses (*analyze the impact …*, *ensure … remain consistent*) are removed before structure words are matched. A request that adds behaviour, and whose structure words appear only in such clauses, becomes a **requirement** change. A real structural request stays a design change. |
| `tools/ui_surface.py` (new) | Deterministic (AST) discovery of what renders the page: HTML/JS inside Python strings (with the function that holds it), templates, browser scripts, route files. `user_visible()` detects requests the user should see. |
| `changes.py` `_plan_ui_impact` | For a user-visible requirement or design change, the page files, the controller classes (the data the page reads) and the route files join the impact. If no page file exists, the plan says that the impact may be incomplete. |
| `changes.py` `_propose_code` | The Developer receives these files, the new requirement statements verbatim, and the instruction that the change must be visible. A diff that leaves the page unchanged is flagged before approval. |
| `changes.py` `_verify_change` | `ui_check`: verification fails when a user-visible change left every page file unchanged. |
| `changes.py` `_plan_impact` | A changed functional requirement that no test covers also gets a test, not only an added one. |

Gates are unchanged: the plan and the code diff still need approval, and nothing is applied automatically.

The fix is Wingman commit `7d9f1a2`. Its regression tests are in `backend/tests/test_ui_maintenance.py` (16 tests):
- classification;
- UI discovery inside Python strings;
- backend and frontend impact;
- requirement and test proposals;
- the observable page;
- unchanged existing behaviour;
- a backend-only diff that fails verification;
- the missing-UI warning;
- unchanged rule and edit workflows.
