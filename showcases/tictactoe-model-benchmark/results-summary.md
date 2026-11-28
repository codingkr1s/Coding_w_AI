# Results: How Much Does the Model Matter?

This is an exploratory benchmark: one run per model, same Wingman (`e9ba763`), same prompt, same frozen operator
policy and the same independent black-box acceptance suite. All numbers come from recorded evidence
([`results.json`](results.json), [`results.csv`](results.csv), `runs/<model>/timeline.jsonl`).

## Slide table

| Metric | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro ¹ |
|---|---|---|---|
| Independent tests (after maintenance) | **0 / 16** ² | **12 / 16** ³ | **12 / 16** ³ |
| Time to working app | **not reached** ⁴ | **16.8 min** ⁵ | **34.6 min** |
| LLM cost (whole P1–P7) | **$0.11** | **$0.58** | **$1.63** |
| Repair attempts | **1** | **24** | **0** ⁶ |
| Maintenance | **FAIL** ² | **FAIL** ³ | **FAIL** ³ |

Footnotes:

1. `gemini-3-pro-preview` no longer exists (absent from OpenRouter and the Gemini API on 2026-11-28). By the user's
   decision, its successor in the same Pro line, `gemini-3.1-pro-preview`, was used.
2. The deployed image does not start, so all 16 checks were **not executable**. DeepSeek generated a Flask (WSGI) app,
   which Wingman's DevOps agent started with `uvicorn` as ASGI. Wingman's deployment schema only knows `asgi`/`cli`
   and offers no repair. *Supplementary, not counted:* the same image started with Flask's own server passes
   **16/16**, including the move counter (A13–A16).
3. Gameplay A1–A12 passes 12/12 before and after maintenance. The counter is tracked in the backend but **never
   displayed**: the change touched only `models.py`/`services.py`, while the UI lives in `main.py`. So A13–A16 could
   not run. FAIL under the frozen definition (applied, required behaviour not achieved).
4. The deployment failed at 15.6 min (see 2). The fully green Wingman-generated suite (60/60) did not detect it.
5. 14.3 min to the first acceptance result; the remaining 2.5 min were spent fixing a mechanical defect in the
   acceptance harness (stale element handles on JavaScript-rendered boards). No expectation changed, and all runs were
   re-executed with the fixed harness.
6. The generated suite never produced a result: a unit test calls `SessionCleanupTask.run()`, an endless loop, so
   every run hit the 120 s timeout. "Fix failing tests with AI" cannot start without a single test result.

## Green strip (takeaway)

> **A 14× more expensive model did not produce better software: the two Gemini games, and DeepSeek's when run outside its broken deployment, played correctly, and all three maintenance changes failed. The bottlenecks were gaps in Wingman's workflow, not model intelligence.**

Shorter alternative:

> **14× the price, same result: every model built a correct game, and every model failed the same maintenance step.**

## Setup in one paragraph

Each model ran the full Wingman lifecycle P1–P7 once, in its own isolated Wingman instance. The instances shared
one code version (`e9ba763`) and were configured by environment variable only, with no shared file changed. All
seven agents of a run used exactly one model, with no fallback. Every run received the identical prompt, clarifying
answers by fixed rules, and the same frozen operator policy (one design refinement at most; repairs only through
"Fix failing tests with AI", stopping after a session without a validated improvement; no human diagnosis). The
maintenance request was identical. Quality was judged by a fixed black-box acceptance suite (16 checks) that plays
the deployed game in a real browser (headless Edge).

## Exact model versions

| Run | Model as called | Route |
|---|---|---|
| A | `deepseek/deepseek-v4.1-flash-1017` | OpenRouter |
| B | `gemini-3-flash-preview` | Google Gemini API (Wingman's `gemini` provider) |
| C | `gemini-3.1-pro-preview` | Google Gemini API (Wingman's `gemini` provider) |

The OpenRouter key blocks Google models ("Model blocked by guardrail"), which is why the Gemini runs use the direct
route.

## Main observed differences

| | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Clarification questions (rounds) | 7 (2) | 6 (2) | 3 (1) |
| Requirements (approved) | 19 | 11 | 12 |
| Architecture | Flask + server-rendered HTML forms | FastAPI + REST + JS UI embedded in `main.py` | FastAPI + REST + JS UI, sessions per browser, background cleanup thread |
| UML classes (initial → final) | 4 → 4 | 4 → 4 | 7 → 8 |
| Design refinement (P3 rule) | not needed | 1 (turn switch / draw unspecified) | 1 (turn toggled before the win check) + 1 blocking fix |
| Generated tests, baseline → final | 59/60 → **60/60** | 3/9 → 3/9 | timeout (0 results) |
| AI repair attempts / validated | 1 / 1 | 24 / 0 | 0 / 0 |
| Deployment | **failed** (WSGI under uvicorn) | verified | verified |
| LLM calls / tokens in+out | 22 / 116k + 149k | 61 / 169k + 165k | 25 / 97k + 120k |
| Full P1–P7 duration | 20.3 min | 22.1 min | 43.1 min |

## Most interesting unexpected result

**Wingman's own green tests and the independent result point in opposite directions.**

- DeepSeek had the best self-generated suite (60/60 green after one validated repair). Yet its deployed app does not
  start at all, and nothing in the 60 tests or in the start check noticed.
- Gemini Flash's generated tests were mostly wrong (3/9: they sent JSON where the API takes query parameters), yet its
  game passed every gameplay check.
- Gemini Pro's suite never finished (one test calls an endless loop), yet its game also passed every gameplay check.

Self-generated test results said little about whether the delivered software works. Only the independent,
deployed, black-box check measured that.

A second surprise: DeepSeek was the only model whose maintenance change reached the UI. Its counter was shown and
correct (16/16 in the supplementary run). Both Gemini changes updated only the backend, because Wingman's impact
analysis did not reach the file that renders the page. In all three runs, Wingman classified the change as a design
change, so no requirement and no tests for the counter were created.

## Limitations affecting fairness

- **One run per model.** Exploratory observations only: no variance, no statistical significance. The LLMs are
  non-deterministic, and a second run could differ.
- **Different provider routes.** DeepSeek went through OpenRouter, the Gemini models through Google directly. The
  provider adapters translate Wingman's `effort` setting differently.
- **Model C was substituted** (`gemini-3.1-pro-preview` for the unavailable `gemini-3-pro-preview`).
- **Architecture choices interact with Wingman's limits.** DeepSeek's Flask choice hit the missing WSGI support. The
  Gemini models were offered FastAPI by their own clarifying question and avoided it. That is partly a model
  difference and partly a platform gap.
- **Wingman limitations met by every model:**
  - no WSGI deployment;
  - change intent classified as "design", so no requirement or tests for the counter;
  - the impact analysis misses UI files embedded in `main.py`;
  - "Fix with AI" needs at least one test result.
- **Operator policy.** It forbids human diagnosis. Two of the failures (Gemini Flash's 422s, Gemini Pro's endless-loop
  test) would have been easy for a human to point out. The policy deliberately measures what Wingman plus the model
  achieve alone.
- **Harness.** One mechanical harness fix was made mid-benchmark (documented). All acceptance results were produced
  with the final harness version.
- **Time.** Measured end to end, including Docker builds and sandbox runs (which do not depend on the model), plus
  ~2.5 min of harness fixing in run B. Operator decisions were scripted and immediate.

## What do the results mean? (exploratory)

- **Did the more expensive model produce better software?** Not in this run. Gemini 3.1 Pro cost 14× DeepSeek and
  2.8× Gemini Flash. It produced the same independent result as Flash (12/16) and the most complex design (8 classes
  for Tic-Tac-Toe, plus a session store and a background thread). That complexity is what broke its own test suite.
- **Fewer repairs?** DeepSeek needed one validated repair; Pro needed none possible; Flash spent 24 attempts without a
  single valid candidate. Its edits quoted code that does not exist, which Wingman's deterministic edit check refused.
  That check prevented 24 potentially harmful changes.
- **Was the fastest model the buggiest?** DeepSeek was the cheapest and among the fastest. Its game logic and UI were
  correct (16/16 supplementary), but its deployment configuration was not.
- **Did the UML differ meaningfully?** Yes: 4 / 4 / 8 classes. The more capable model designed more, not better, for
  this problem size.
- **Did the model influence maintenance?** All three failed the frozen criterion, for platform reasons in all three
  cases. DeepSeek was the only one to update the UI.
- **How much depended on Wingman's deterministic verification?** A lot. The deployment check exposed DeepSeek's
  start failure, the edit check refused Flash's hallucinated edits, and the timeout exposed Pro's hanging test. The
  surviving gaps were in what Wingman does *not* check: the UI after a change, and WSGI deployments.

## Evidence paths

- Protocol: [`experiment-protocol.md`](experiment-protocol.md)
- Acceptance suite: [`independent-acceptance-tests.md`](independent-acceptance-tests.md),
  [`scripts/acceptance.cjs`](scripts/acceptance.cjs)
- Compatibility check: [`evidence/compat-check.json`](evidence/compat-check.json)
- Per run, `runs/<deepseek|gemini-flash|gemini-pro>/`:
  - `timeline.jsonl`: every operator call with its timestamp, phases and cost snapshot
  - `clarification-decisions.json`, `answers-round*.json`
  - `design-*-report.txt`
  - `acceptance-initial.json`, `acceptance-final.json`, and for DeepSeek `acceptance-supplementary-wsgi.json` +
    `adapter.json`
  - `project-export/`: the full Wingman project
    - requirements/design history: `.wingman/history/`
    - chat with every agent: `.wingman/chat.jsonl`
    - LLM call log: `.wingman/events.jsonl`
    - generated app and tests: `app/`
    - Change Studio plan: `maintenance/changes/CH-1.json`
- Aggregates: [`results.json`](results.json), [`results.csv`](results.csv) (computed by
  [`scripts/collect.py`](scripts/collect.py))
