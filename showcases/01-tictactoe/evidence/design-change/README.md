# Tic-Tac-Toe: a design-driven maintenance change (CH-5)

A second maintenance case for showcase 1, run in Wingman's Change Studio on a copy of the project (`showcase.py clone`). It starts
from the final state of the showcase (requirements v5, design v8, code v10, 86 passing tests) and ends with the status `completed`.
The snapshot in [`../../project/`](../../project/) is the state **before** this change; the records of the change are in
[`records/`](records/) and are unmodified copies of Wingman's own files.

## Design decision

The design says `PageRenderer` *reads state from* `Game`. But `Game` offered no public way to read a board cell, so
`PageRenderer.render_page` reached through `Game` into its private board: `game._board.cell_at(row, col)`
([`records/02-initial-services.py.txt`](records/02-initial-services.py.txt)). The design could not express what the code did, and the
renderer depended on `Game`'s internal structure. The change gives `Game` a public read-only query `cell_at(row, col) -> str | None`
that delegates to its `Board`, and lets `PageRenderer` use only that. It is a structural (encapsulation) decision, not a new
requirement, and it must not change behaviour.

Success criteria, fixed before the change:

1. Design: `Game` gains `cell_at`; `PageRenderer` depends on `Game` only.
2. Code: only `models.py` (new method) and `services.py` (use it) change; no `game._board` access remains outside `models.py`.
3. Wingman's verification: tests pass, 0 structural differences, deployment validated, status `completed`.
4. Independent: the application's own suite passes outside Wingman, and the rendered pages are identical before and after.

## Workflow in Wingman

The operator (Claude Code, working through Wingman's web UI) submitted the request, reviewed the plan and the diff, and approved both
in the UI dialogs; these approvals are the operator's, not a human developer's. The reasons are in
[`records/operator-log.txt`](records/operator-log.txt). Model: `openrouter:deepseek/deepseek-v4.1-flash-1017` for all agents.

| # | Step | What happened |
|---|---|---|
| 1 | Inspect | Architecture view, tab *Classes* ([screenshot](screenshots/10-design-classes-before.png)). |
| 2 | Request | Change Studio, *New change* (exact text: [`records/20-change-request-text.txt`](records/20-change-request-text.txt)). Wingman suggested the type **Architecture change** and estimated "about 1 AI call to analyse, 1 more for the code diff". |
| 3 | Impact analysis (1 model call, Architect) | "7 confirmed, 11 direct, 30 inferred"; files in scope `controllers.py`, `main.py`, `models.py`, `services.py`; classes `Game`, `GameController`, `PageRenderer`. Rule check: 0 errors, 1 warning (REQ-22 not addressed by a design element; already present in design v8). Wingman flagged four edits the request did not name: SEQ-1, SEQ-2, components *Web Backend* and *Game Core* ([screenshot](screenshots/30-plan-impact-analysis.png), [record](records/31-CH-5-after-analysis.json)). |
| 4 | Plan approval | The proposed design was compared with design v8: `Game.cell_at` added, the relationship `PageRenderer → Game` relabelled "reads state from (cell_at, status_text, get_move_count)", decision DD-9 added; the four flagged edits are wording changes (SEQ-1 text, a note in SEQ-2, two component descriptions). Approved in the dialog "Approve CH-5?" ([text](records/40-approval-dialog-plan.txt)). Wingman wrote design v9 and re-rendered the diagrams. |
| 5 | Code proposal (3 model calls, Developer) | Changes to **2 of the 4** modules in scope; two of the calls were the Developer's own choices of the read-only tool `read_file` (`services.py`, then `models.py`) ([screenshot](screenshots/50-code-diff-review.png), [record](records/51-CH-5-diff-awaiting-approval.json)). |
| 6 | Diff approval | The diff was checked against the criteria and approved in the dialog "Apply the code change of CH-5?" ([screenshot](screenshots/60-approval-dialog-diff.png), [text](records/60-approval-dialog-diff.txt)). The files were written through the guarded writer. |
| 7 | Verification | Application start passed; tests ran in the Docker sandbox; structure compared with the design; container rebuilt and started. Status **completed** ([screenshot](screenshots/70-verification-result.png)). |

Duration from creation to completion: 148 s. Model calls: 4 (1 Architect, 3 Developer), none cached, 0 repair rounds
(18,982 / 12,097 tokens in/out for the Architect; 1,057 / 77, 2,789 / 41 and 16,256 / 5,691 for the Developer,
[`records/92-events-during-CH-5.jsonl`](records/92-events-during-CH-5.jsonl)). **Cost: 0.01291 USD** (project total 0.29488 → 0.30779 USD).

## Before and after

**UML** ([`records/81-classes-puml-diff.txt`](records/81-classes-puml-diff.txt)):

```
54a55
>   + cell_at(row: int, col: int): str | None
90c91
< C_PageRenderer "1" ..> "1" C_Game : reads state from
---
> C_PageRenderer "1" ..> "1" C_Game : reads state from (cell_at, status_text, get_move_count)
```

Design model v8 → v9 ([before](records/01-initial-design-model.json), [after](records/91-final-design-model.json)): `class:Game` (method
`cell_at`, description, traced requirements), `class:PageRenderer` (descriptions), SEQ-1 (text), SEQ-2 (note added), components
*Web Backend* and *Game Core* (descriptions), decision **DD-9** added.

**Code** ([`records/80-app-diff-before-after.txt`](records/80-app-diff-before-after.txt); code v10 → v11, 2 files):

```
models.py   + def cell_at(self, row: int, col: int) -> str | None:   (returns self._board.cell_at(row, col))
            ~ trace tag of class Game extended by REQ-1, REQ-20, REQ-26
services.py - mark = game._board.cell_at(row, col)
            + mark = game.cell_at(row, col)
```

`controllers.py` and `main.py`, although in the impact scope, were not changed. The tests are unchanged.

## Result

[`records/71-CH-5-final.json`](records/71-CH-5-final.json): kind `design`, status **`completed`**, applied `design v9` and
`code v11 (2 file(s))`, 0 repair rounds. Verification: Docker runner, **86 passed, 0 failed, 0 errors**; **structural differences 0**;
deployment `validated` (image built, application started and answered); smoke start passed; `Game.cell_at` listed as a new symbol, not as
untested. The drift records show 1 difference right after design v9 (the design was ahead of the code) and 0 after code v11
([`records/93-version-history-during-CH-5.jsonl`](records/93-version-history-during-CH-5.jsonl)). Final project state:
[`records/90-final-project-state.json`](records/90-final-project-state.json) (`alignment.drift`: current, structural 0).

## Independent verification

| Check | Result |
|---|---|
| The application's own suite on the new code, outside Wingman and Docker (Flask 3.1.3, pytest 9.2.0) | 86 passed |
| 20 fixed requests (valid, repeated, out-of-range and non-numeric moves, a win, restart, a second game) against the old and the new code: status code and SHA-256 of every page | identical for all 20 ([`before_digest.json`](records/before_digest.json), [`after_digest.json`](records/after_digest.json), script [`play.py`](records/play.py)) |
| `._board` in `services.py`, `controllers.py`, `main.py` | 0 occurrences |
| Mutation of the new method on a temporary copy (`Game.cell_at` returns `None`) | 12 of the 86 tests fail: the suite exercises the new method indirectly |
| The new code in a Wingman Run & Preview container | page served with 9 empty cells; a game played to "X wins" with "Move count: 5", 3 X and 2 O cells rendered through `Game.cell_at` |

## Limitations

- **One change, one model.** It shows that the workflow can complete a design-driven change, not how often it does. A comparable change in
  the BlockWorld showcase (CH-24) ended `verification_failed` for reasons unrelated to the change itself
  ([`docs/evidence/maintenance-evaluation.md`](../../../../docs/evidence/maintenance-evaluation.md)).
- **Small, behaviour-preserving change.** Larger design changes (new classes, moved responsibilities) were not tried.
- **No dedicated unit test for `Game.cell_at`.** It is covered through the page-rendering tests. Identical pages for 20 requests and 86
  passing tests do not prove correctness for every input.
- **Approvals** are the operator's (see above), not a human developer's.
- **Deployment phase:** Wingman validated the deployment files (deploy v6); the P6 phase still shows "review" because that artefact was
  not re-approved.
- **Unrequested design edits:** Wingman flagged four edits it was not asked for; they were judged consistent with the change.
- The snapshot of this showcase (`project/`) was not changed; the mutation results of the showcase were measured on earlier code.

## Relevance for C2 (alignment under change)

- **Design to code:** a change that starts in the UML (a new method on `Game`, a changed dependency) produced a code change in exactly the
  two modules the design implies; UML, design model, code and tests stayed aligned (structure comparison 0 differences before and after).
- **Developer control:** nothing was written before the plan approval; the code stayed unchanged until the second approval of the diff; both
  dialogs list what changes and what is not yet verified.
- **Impact analysis before the change:** requirements, design elements, files and tests in scope were computed from the trace graph and shown
  before approval.
- **Verification and versioning:** tests, structure and deployment ran after the write; design v9, code v11 and the drift records are in the
  version history; a snapshot allows restore.
- **Status:** `completed` was set by Wingman after its own verification and was not edited.

Together with the requirement-driven case (CH-3, CH-4, see the [showcase README](../../README.md#maintenance)) and the code-driven
case in BlockWorld (CH-29, CH-30), all three directions have a recorded example that ends `completed`.
