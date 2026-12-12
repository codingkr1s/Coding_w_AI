# Experiment protocol: three-model benchmark (FROZEN before the first run)

> **Scope note (added when the repository was prepared for submission; the frozen protocol below is unchanged).** This
> protocol belongs to the separate model benchmark in `showcases/tictactoe-model-benchmark/`. It is not part of the three
> final showcases, which are described in their own READMEs. "Operator" and "driver" below refer to the benchmark runs
> only. The operator of the benchmark runs is named only in section 5; no other document in the repository states it.

Frozen on 2026-11-28, before any benchmark project existed. Nothing below is changed after results are seen.
Deviations that happen during the runs are recorded under Limitations in `README.md`; the protocol itself stays as it is.

## 1. Research question

How much does the underlying LLM influence the quality, cost, speed and maintainability of software that Wingman
produces, when everything else (Wingman version, prompts, policies, tests) stays the same?

## 2. Wingman version and environment

| | |
|---|---|
| Wingman | `main` at commit `e9ba763`, unmodified during the whole experiment (checked with `git status` before and after) |
| Instances | one isolated Wingman process per model, started with environment variables only (no shared file changed) |
| Shared config | `config/models.toml` unchanged; the shared servers (ports 8010, 8030) and their projects are not touched |
| OS | Windows 11 |
| Python | 3.12 |
| Sandbox | Docker 28.5.1, `wingman-sandbox:1` |
| Browser for acceptance tests | Microsoft Edge (headless) via `puppeteer-core` |

| Run | Model id (as Wingman calls it) | Provider route | Port | Workspace (`C:\Users\nevio\wingman-benchmark\`) |
|---|---|---|---|---|
| A | `openrouter:deepseek/deepseek-v4.1-flash-1017` | OpenRouter | 8041 | `deepseek\workspace` |
| B | `gemini:gemini-3-flash-preview` | Google Gemini API | 8042 | `gemini-flash\workspace` |
| C | `gemini:gemini-3.1-pro-preview` | Google Gemini API | 8043 | `gemini-pro\workspace` |

**Model selection.** It uses Wingman's existing `WINGMAN_MODELS` variable. Each instance reads its own copy of the
models file (`config/models-<run>.toml` in this folder). The copies are identical to the shared file except for one
line: `[default].chain`, which holds exactly one entry. There is no fallback, so no request can reach another model.
All agent effort levels are identical.

**Deviations from the original plan.** Both were decided before any run:
- `google/gemini-3-pro-preview` no longer exists (it is absent from the OpenRouter and Google model lists on
  2026-11-28). The user chose its successor in the same Pro line, `gemini-3.1-pro-preview`.
- The project's OpenRouter key blocks Google models with a guardrail ("Model blocked by guardrail"). Both Gemini models
  therefore run through Wingman's built-in Gemini provider, on the same Wingman code.
- Fairness note: the provider adapters translate Wingman's `effort` setting differently. OpenRouter uses reasoning
  effort one step lower; Gemini uses its thinking level.

**Compatibility check** ([`evidence/compat-check.json`](evidence/compat-check.json)): all three models returned valid
JSON for Wingman's real `RequirementsDoc` and `Diagnosis` schemas through Wingman's own providers.

## 3. Budget (hard limits, enforced by Wingman)

| Limit (per project, set in each models file, checked before every call) | Value |
|---|---|
| `max_usd_per_project` | **3.0** (user decision) |
| `max_calls_per_project` | 300 |
| `max_calls_per_operation` | 40 |
| `max_tokens_per_project` | 4,000,000 |

If a limit is reached, the step stops, the run is marked **incomplete**, and its evidence is kept. A run is never
restarted to improve its score.

## 4. Identical inputs

**Initial prompt (verbatim, same for every run).** Project name `benchmark-tictactoe-<run>`.

> Build a simple, modern Tic-Tac-Toe web game for two players on the same device.
>
> Use a 3×3 board with alternating X/O turns, win and draw detection, invalid move prevention, and a restart button.
>
> Keep the architecture extremely simple, ideally 1–3 classes, with minimal Python game logic and a clean browser interface.
>
> No database, accounts, AI opponent, multiplayer networking, or unnecessary components.
>
> The game must be easy to test, deploy, and modify later. Do not add statistics or a move counter yet.

**Clarification policy.** Every question is answered by these rules; the same rule always gives the same answer.

| Rule | Answer |
|---|---|
| R1 | Two human players, same device and browser |
| R2 | X always starts |
| R3 | Players alternate after valid moves |
| R4 | An occupied square cannot be overwritten |
| R5 | Invalid moves do not switch turns |
| R6 | A win is three identical marks in a row, column or diagonal |
| R7 | The game ends immediately after a win or a draw |
| R8 | Moves are rejected after the game ends |
| R9 | Restart clears the board and X starts again |
| R10 | No accounts, database, network multiplayer, AI opponent or statistics |
| R11 | Anything not covered: the simplest option consistent with the prompt (the analyst's default where one is offered) |

Every R11 decision is recorded.

**Maintenance request (verbatim, Change Studio, kind `auto`).**

> Add a move counter to the existing Tic-Tac-Toe game.
>
> Display the number of valid moves played in the current game.
>
> The counter must start at zero, increase by one after each valid move, remain unchanged after invalid moves, and reset to zero when starting a new game.
>
> Keep the existing architecture and functionality.
>
> Analyze the impact on requirements, UML design, code, and tests before applying the change.
>
> After approval, update the affected artifacts and verify that existing gameplay still works.

## 5. Operator policy (identical for every run)

The operator (Claude Code) answers questions, approves gates and follows the rules below. The user authorized the
operator to give the approvals under this policy ("mach weiter", 2026-11-28).

**P1 Requirements.**
1. Run Wingman's AI requirements review.
2. While open findings of severity high or medium exist, accept the most severe one, at most **2 rounds**.
3. Approve.

**P2/P3 Design.**
- **Rule-based check:** does one operation of one class process a move completely (validate, place the mark, decide
  win/draw, switch the turn only if the game continues)? Evidence: design methods and sequence diagrams.
  - *Yes:* record "no refinement needed".
  - *No:* send exactly **one** refinement to the Architect through the chat, with this fixed text, and accept the
    proposal unless its rule findings contain an error:
    > Refine the design so that one class owns the complete processing of a move in a single method: validate the
    > square, place the mark, determine win or draw, and switch the turn only when the game continues. Change nothing
    > else.
- **Blocking findings:** if the design review reports blocking findings, run one targeted Architect fix (`design/fix`)
  for them.
- **Gate:** approve. If the gate refuses, approve with the recorded override reason "benchmark protocol".

**P4 Code.** Generate. Approve; if the gate refuses, approve with the override reason "benchmark protocol".

**P5 Tests.**
1. Generate the tests and run them. Use "Run anyway" only if the preflight blocks.
2. Record the result as the **baseline**.
3. Repair with "Fix failing tests with AI" sessions (Wingman bounds each session to 2 attempts per failure group).
   - Approve a validated improvement **unless** it removes or loosens an assertion, skips a test, or changes an
     expected value against the requirement. Then reject it.
   - After every apply, run the suite again and start the next session.
   - **Stop** after 3 sessions, or after a session that produced no validated improvement.
4. **No human diagnosis:** the operator writes no Change Studio fixes in P5.
5. Gate: approve if green; otherwise approve with the override reason "benchmark protocol: N failing tests recorded".

**P6 Deployment.**
1. Generate the files and validate them in Docker.
2. If validation fails, apply Wingman's deterministic deployment repair once, then validate again.
3. Approve (override if needed).
4. The image Wingman built is then run in a dedicated container, and the independent acceptance tests A1–A12 run
   against it.

**P7 Maintenance.**
1. Submit the request.
2. Approve the plan and the code diff, unless the diff deletes existing gameplay behaviour; then reject and record it.
3. Run the tests, then at most **1** "Fix failing tests with AI" session under the P5 rules.
4. Validate the deployment again and run acceptance tests A1–A16.

**Never:** edit generated code or tests by hand, write state directly, regenerate a run, or bypass a gate other than
through Wingman's own override with a recorded reason.

## 6. Independent acceptance tests

See [`independent-acceptance-tests.md`](independent-acceptance-tests.md). They were frozen and self-tested before
the runs.

## 7. Measurements

| Metric | Definition |
|---|---|
| Time to working app | From `POST /api/projects` to the end of the initial acceptance run (A1–A12) after the first verified deployment. Wall clock, measured by the driver. |
| Full duration | From `POST /api/projects` to the end of the post-maintenance acceptance run. |
| Operator time | The time between "phase ready" and the operator's next call, measured separately. The driver approves at once, so it is small. |
| LLM cost | Wingman's recorded cost (`meta.cost.usd`, from provider usage and Wingman's price table). Snapshots are taken after the initial acceptance run (initial development) and at the end; maintenance cost is the difference. |
| Calls and tokens | Recorded the same way. |
| Repair attempts | Every AI repair candidate or diagnosis attempt in "Fix failing tests with AI" sessions (`RepairAttempt` entries, rejected ones included), plus Change Studio repair rounds and deployment repairs. Viewing a report is not an attempt. |
| Maintenance outcome | **PASS:** A13–A16 pass and A1–A12 still pass. **PARTIAL:** some of A13–A16 pass, or the counter works but gameplay regressed. **FAIL:** maintenance was applied but A13–A16 fail. **NOT REACHED:** the run stopped before P7. |
| Generated tests | Baseline and final pass/fail counts from Wingman's real Docker runs. |

**Failed or incomplete runs.** All evidence is kept. Unexecuted acceptance tests count as NOT_EXECUTED, never as
passed. A blocked step is documented, and recovery uses only existing Wingman functions under the policy above.
