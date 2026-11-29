# Tic-Tac-Toe model benchmark: final report

## Question

Does the choice of AI model change the result when Wingman builds software?

## What we did

We gave Wingman the same task three times, once per model: build a simple Tic-Tac-Toe web game for two players, and
later add a move counter. Everything else stayed the same: the task text, the Wingman workflow, the rules for
answering questions and approving steps, and the tests at the end.

At the end, an independent test suite played each finished game in a real browser. It has 16 checks:
- 12 for the game itself: turns, invalid moves, all winning lines, a draw, restart;
- 4 for the move counter: it starts at 0, counts valid moves, ignores invalid ones, and resets.

## How Wingman works

Wingman is a multi-agent tool. Seven agents work on one project, and each phase ends with an approval.

| Phase | What happens | Agent |
|---|---|---|
| P1 Requirements | asks clarifying questions, writes the requirements | Analyst |
| P2 Design | creates the UML model: use cases, classes, sequences, components | Architect |
| P3 Refinement | checks the design with rules and an AI review, then improves it | Reviewer, Architect |
| P4 Code | generates the code from the approved design | Engineer |
| P5 Tests | writes tests, runs them in a Docker sandbox, repairs failures with AI | Tester |
| P6 Deployment | creates Docker files and checks that the app starts | DevOps |
| P7 Maintenance | turns a change request into new requirements, design, code and tests | all of them, in the Change Studio |

A Coordinator agent routes chat messages to the right agent. Every result is versioned, and nothing is applied
without approval.

In each run, all agents used the same model.

## Models

| Model | Model id | Route |
|---|---|---|
| DeepSeek V4.1 Flash | `deepseek/deepseek-v4.1-flash-1017` | OpenRouter |
| Gemini 3 Flash | `gemini-3-flash-preview` | Google Gemini API |
| Gemini 3.1 Pro Preview | `gemini-3.1-pro-preview` | Google Gemini API |

## Results

| Metric | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Independent acceptance tests | 16/16 | 16/16 | 16/16 |
| Gameplay checks | 12/12 | 12/12 | 12/12 |
| Maintenance checks | 4/4 | 4/4 | 4/4 |
| Maintenance outcome | PASS | PASS | PASS |
| P1–P6 duration | 15.9 min | 17.0 min | 34.9 min |
| P7 maintenance duration | 3.9 min | 6.8 min | 8.9 min |
| P7 LLM cost | $0.02 | $0.18 | $0.43 |
| Total LLM cost | $0.12 | $0.64 | $1.86 |
| P7 AI repair attempts | 0 | 3 | 0 |
| Generated tests after P7 | 70/70 | 9/14 | timed out |

**Method.** One run per model. P1–P6 ran on Wingman `e9ba763`. We then corrected a problem in Wingman's maintenance
workflow: user-visible changes did not always reach the page. After that, P7 was repeated in the same way for all three
models (Wingman `7d9f1a2`), starting from the exact state where P1–P6 had ended. No game was generated again.

## What we learned

- **All three models built a working game.** Every game passed all 12 gameplay checks and all 4 move-counter checks.
- **The cheapest model was also the fastest.** DeepSeek cost $0.12 in total, Gemini Pro $1.86, about 15 times more,
  for the same result.
- **The most expensive model built the most complex design.** Gemini Pro designed 8 classes and a background thread.
  DeepSeek and Gemini Flash used 4 classes each.
- **The models' own tests were weaker than their apps.**
  - DeepSeek's tests all passed.
  - Gemini Flash's tests sent data in the wrong format.
  - One of Gemini Pro's tests called an endless loop, so its suite never finished.

  Only the independent browser tests showed reliably whether the software works.

**Takeaway:** In this experiment, a higher model price did not buy a better result.

## Limitations

- One run per model. These are observations, not statistically proven results.
- DeepSeek ran through OpenRouter, the Gemini models directly through Google, because our OpenRouter key blocks
  Google models.
- `gemini-3-pro-preview` no longer existed, so we used its successor `gemini-3.1-pro-preview`.
- Durations include Docker builds and test runs.
- For the repeated P7, the maintenance request was worded more precisely (`prompts/maintenance-request.txt`), the
  same for all three models. The protocol still shows the first wording.

## Files

| Path | Content |
|---|---|
| `presentation-table.md` | the table for the slide |
| `results.json`, `results.csv` | all numbers per model (same content) |
| `experiment-protocol.md` | the rules we fixed before the first run |
| `independent-acceptance-tests.md` | the 16 browser checks |
| `prompts/` | the task text, the maintenance request, the design-refinement text |
| `config/` | the model setting per run (one model, no fallback) |
| `evidence/compat-check.json` | check that all three models work with Wingman's data formats |
| `runs/<model>/project/` | the complete Wingman project: requirements, UML, code, tests, history |
| `runs/<model>/generation-timeline.jsonl`, `maintenance-timeline.jsonl` | every step with time and cost |
| `runs/<model>/acceptance.json` | the results of the 16 browser checks |
| `runs/<model>/restore-check.json` | proof that P7 started from the exact state after P6 |
| `scripts/` | the browser test suite (`acceptance.cjs`), result collection (`collect.py`), consistency check (`check_consistency.py`) |
