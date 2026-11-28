# Tic-Tac-Toe model benchmark

## Research question

How much does the underlying LLM affect software engineering outcomes within Wingman?

## Experimental setup

| | |
|---|---|
| Specification | one Tic-Tac-Toe specification for all models, given verbatim ([`prompts/initial-prompt.txt`](prompts/initial-prompt.txt)) |
| Workflow | the same Wingman engineering workflow P1–P7: requirements, UML design and refinement, code, tests and repair, deployment, maintenance |
| Operator policy | the same rules for clarifying answers, design refinement, repairs and approvals, frozen before the first run ([`experiment-protocol.md`](experiment-protocol.md)) |
| Maintenance | the same change request for all models: add a move counter ([`prompts/maintenance-request.txt`](prompts/maintenance-request.txt)) |
| Quality judgement | an independent black-box acceptance suite with 16 checks, identical for all models. It plays the deployed game in a real browser: 12 gameplay checks, 4 move-counter checks ([`independent-acceptance-tests.md`](independent-acceptance-tests.md)) |
| Runs | one exploratory run per model, sequential, each in an isolated Wingman instance |

## Models

| Model | Model id | Provider route |
|---|---|---|
| DeepSeek V4.1 Flash | `deepseek/deepseek-v4.1-flash-1017` | OpenRouter |
| Gemini 3 Flash | `gemini-3-flash-preview` | Google Gemini API (direct) |
| Gemini 3.1 Pro Preview | `gemini-3.1-pro-preview` | Google Gemini API (direct) |

In every run, all seven Wingman agents used that run's model only, with no fallback.

## Results

| Metric | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Independent acceptance tests | 16/16 | 12/16 | 12/16 |
| P1–P7 duration | 20.3 min | 22.1 min | 43.1 min |
| Total LLM cost | $0.11 | $0.58 | $1.63 |
| AI repair attempts | 1 | 24 | 0 |
| Move-counter functionality | Works | Not visible | Not visible |

- **Acceptance:** gameplay passed 12/12 for all three applications. For both Gemini applications, the four
  move-counter checks could not execute because no counter is displayed; they count as not executable, not as
  failed.
- **Gemini Pro repairs:** its 0 repair attempts reflect a generated test suite that never completed (one test calls
  an endless loop). It is not evidence that no repair was needed.
- **Data:** [`results.json`](results.json) and [`results.csv`](results.csv) (identical content). Slide version:
  [`presentation-table.md`](presentation-table.md).

**Method note.** The final independent acceptance results were obtained by revalidating the original, unchanged
generated applications after correcting a shared WSGI deployment compatibility issue in Wingman. No applications
were regenerated and no additional model calls were made. Duration, cost and repair attempts come from the original
generation runs (Wingman `e9ba763`); the acceptance validation ran on Wingman `52de990`.

## Key findings

- **Functional correctness.** All three applications play Tic-Tac-Toe correctly: turns, invalid moves, all win lines,
  draw and restart (12/12 each).
- **Maintenance.** Only DeepSeek's change made the move counter visible and correct (4/4). Both Gemini changes
  updated the counter in the backend only. Wingman's impact analysis did not reach the file that renders their page,
  so the counter never appears.
- **Duration.** DeepSeek and Gemini Flash took about the same time (20–22 min). Gemini Pro took about twice as long
  (43 min).
- **Cost.** Gemini Pro cost 14× as much as DeepSeek and 2.8× as much as Gemini Flash, without a better result.
- **Repair attempts.**
  - DeepSeek needed one validated repair.
  - Gemini Flash made 24 attempts without a single usable candidate. Its edits quoted code that does not exist, and
    Wingman's deterministic edit check refused every one.
  - Gemini Pro could not be repaired at all (see above).
- **Architecture complexity.**

  | | UML classes | Stack |
  |---|---|---|
  | DeepSeek | 4 | Flask, server-rendered forms |
  | Gemini Flash | 4 | FastAPI + JavaScript |
  | Gemini Pro | 8 | FastAPI + JavaScript, a session store and a background cleanup thread |

  The more expensive model designed more, not better. Its background thread is what made its own test suite hang.
- **Independent versus generated tests.** The models' own test suites said little about the delivered software.

  | | Generated tests | Independent tests |
  |---|---|---|
  | DeepSeek | 60/60 | 16/16 |
  | Gemini Flash | 3/9 (tests sent JSON where the API expects query parameters) | 12/16 |
  | Gemini Pro | timed out | 12/16 |

  Only the independent black-box checks of the deployed application measured whether the software works.

## Limitations

- **One run per model.** These are exploratory observations, not statistically significant results. LLM output is
  non-deterministic.
- **Provider routes.**
  - DeepSeek ran through OpenRouter.
  - The Gemini models ran directly through Google, because the project's OpenRouter key blocks Google models.
  - The provider adapters translate Wingman's reasoning-effort setting differently.
- **Model substitution.** `gemini-3-pro-preview` was no longer available. Its successor in the same Pro line,
  `gemini-3.1-pro-preview`, was used.
- **Wingman's limits apply to every model.** Two of them shaped this result:
  - the maintenance change was classified as a design change, so no requirement and no tests were added for the
    counter;
  - the impact analysis does not reach UI markup embedded in `main.py`.
- **Operator policy.** It excluded human diagnosis by design, so failures a person could have pointed out quickly
  stayed unrepaired.
- **Measured durations** include Docker builds and sandbox runs. Gemini Flash's duration includes about 2.5 minutes
  spent correcting the acceptance harness's click handling (expectations unchanged).

## Reproduction and evidence

| Path | Content |
|---|---|
| [`experiment-protocol.md`](experiment-protocol.md) | frozen protocol: inputs, operator policy, measurement definitions |
| [`independent-acceptance-tests.md`](independent-acceptance-tests.md), [`scripts/acceptance.cjs`](scripts/acceptance.cjs) | acceptance suite A1–A16 |
| [`config/`](config/) | per-run copies of Wingman's models file (one model per run) |
| [`prompts/`](prompts/) | initial prompt, maintenance request, design-refinement text |
| [`evidence/compat-check.json`](evidence/compat-check.json) | structured-output compatibility of the three models with Wingman's schemas |
| [`evidence/app-hashes.json`](evidence/app-hashes.json) | SHA-256 of every generated application and test file (unchanged during validation) |
| `runs/<model>/timeline.jsonl` | every operator step of the generation run, with time, phase and Wingman's cost and call counter |
| `runs/<model>/clarification-decisions.json`, `answers-round*.json`, `design-*-report.txt` | clarifying answers and design review per run |
| `runs/<model>/deployment-validation.json` | deployment validation of the generated application, Run & Preview start, LLM call counter, file hashes |
| `runs/<model>/acceptance.json`, `acceptance-output.txt`, `runtime-logs.json` | independent acceptance results and the application's server log |
| `runs/<model>/project-export/` | the complete Wingman project, as below |
| [`scripts/`](scripts/) | operator driver (`bench.py`), deployment validation (`validate_deployment.py`), result collection (`collect.py`), consistency check (`check_consistency.py`) |

What `runs/<model>/project-export/` contains:

| Path | Content |
|---|---|
| `docs/requirements.json` | approved requirements |
| `design/` | UML model and diagrams |
| `app/` | generated application and tests |
| `maintenance/changes/CH-1.json` | maintenance change: impact, diffs, verification |
| `.wingman/history/` | every artefact version |
| `.wingman/chat.jsonl` | chat with every agent |
| `.wingman/events.jsonl` | LLM call log |

Project ids: `benchmark-tictactoe-deepseek`, `benchmark-tictactoe-gemini-flash`, `benchmark-tictactoe-gemini-pro`.

**To inspect or rerun the acceptance check of a generated application:**
1. Copy `runs/<model>/project-export` into an empty Wingman workspace.
2. Start Wingman with `WINGMAN_WORKSPACE=<that folder>` on port 8051.
3. Run `python scripts/validate_deployment.py <model>` (no LLM call).

To regenerate the results files from the evidence, run `python scripts/collect.py`, then
`python scripts/check_consistency.py`.
