# Tic-Tac-Toe model benchmark

## Research question

How much does the underlying LLM affect software engineering outcomes within Wingman?

## Experimental setup

| | |
|---|---|
| Specification | one Tic-Tac-Toe specification for all models, given verbatim ([`prompts/initial-prompt.txt`](prompts/initial-prompt.txt)) |
| Workflow | the same Wingman engineering workflow P1–P7: requirements, UML design and refinement, code, tests and repair, deployment, maintenance |
| Operator policy | the same rules for clarifying answers, design refinement, repairs and approvals, frozen before the first run ([`experiment-protocol.md`](experiment-protocol.md)) |
| Maintenance | the same change request for all models: add a visible move counter ([`prompts/maintenance-request-p7.txt`](prompts/maintenance-request-p7.txt)) |
| Quality judgement | an independent black-box acceptance suite with 16 checks, identical for all models. It plays the deployed game in a real browser: 12 gameplay checks, 4 move-counter checks ([`independent-acceptance-tests.md`](independent-acceptance-tests.md)) |
| Runs | one exploratory run per model, sequential, each in an isolated Wingman instance |

**Two stages.**
1. **P1–P6** (requirements to deployment) come from the original generation runs on Wingman `e9ba763`.
2. **P7** (maintenance) was re-evaluated on Wingman `7d9f1a2`, after fixing a Wingman limitation that had hidden the
   counter in both Gemini applications ([`p7-reevaluation/root-cause.md`](p7-reevaluation/root-cause.md)).

   Each model's project was restored, with Wingman's own restore, to its authentic saved state immediately before the
   original maintenance request. The restore was checked file by file against the recorded hashes. Then the same
   request ran under the same operator policy, with the same model.

No application was regenerated.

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

- **Costs and durations.** They come from Wingman's own counters. Total LLM cost is P1–P6 plus P7, since P7 started
  from exactly the state P1–P6 ended in.
- **Durations are listed per stage.** The two stages ran in separate sessions on different Wingman versions.
- **Gemini Pro repairs.** Its 0 repair attempts reflect a generated test suite that never completes (one test calls an
  endless loop, unchanged since P5). The protocol's one repair session found no results to work on. Because no test
  ran, Wingman marked its maintenance change as unverified. The independent checks pass.
- **No extra model calls.** The restore and the gate steps before P7 made 0 model calls, and so did the acceptance
  runs.
- **Data.** [`results.json`](results.json) and [`results.csv`](results.csv) (identical content). Slide version:
  [`presentation-table.md`](presentation-table.md).

**Method note.** The final results come from a targeted maintenance re-evaluation. A Wingman maintenance limitation
was corrected first. Each model then started again from its authentic pre-maintenance state. The original
applications were not regenerated. P1–P6 values come from the original runs (Wingman `e9ba763`). P7 and the final
acceptance tests ran on Wingman `7d9f1a2`.

## Key findings

- **Functional correctness.** All three applications play Tic-Tac-Toe correctly: turns, invalid moves, all win lines,
  draw and restart (12/12 each).
- **Maintenance.** With the platform limitation removed, all three models implemented a visible, correct move counter
  (4/4 each). Each also added a requirement, and Wingman's Tester wrote tests for it.
- **Duration.**
  - DeepSeek and Gemini Flash took similar time for P1–P6 (16–17 min).
  - Gemini Pro took about twice as long (35 min).
  - In P7, DeepSeek was the fastest (4 min against 7 and 9).
- **Cost.** Gemini Pro cost 15× as much as DeepSeek and 2.9× as much as Gemini Flash in total, for the same result.
- **Test quality differed more than the delivered software.**
  - DeepSeek's own suite passed completely (70/70).
  - Gemini Flash's suite still carries its original defect (tests send JSON where the API expects query parameters); its one
    P7 repair fixed 1 of the 6 affected tests.
  - Gemini Pro's suite never finishes.

  Only the independent black-box checks measured whether the software works.
- **Architecture complexity.**

  | | UML classes | Stack |
  |---|---|---|
  | DeepSeek | 4 | Flask, server-rendered forms |
  | Gemini Flash | 4 | FastAPI + JavaScript |
  | Gemini Pro | 8 | FastAPI + JavaScript, a session store and a background cleanup thread |

  The more expensive model designed more, not better. Its background thread is what made its own test suite hang.

## What the original maintenance run showed

In the original P7 (Wingman `e9ba763`), only DeepSeek's counter became visible. The Gemini changes updated the
backend only, so their four move-counter checks could not execute.

The cause was Wingman, not the models. The request was classified as a design change because of "Keep the existing
architecture", so no requirement and no test were created. The impact analysis also followed design classes only, so
the page, rendered from a string in `main.py`, was never given to the Developer. DeepSeek succeeded only because its
page happened to live in a design class its Architect had changed.

The fix (Wingman `7d9f1a2`) includes the page, controllers and routes in the impact of every user-visible change,
and makes verification fail when the page is left unchanged. Details and evidence:
[`p7-reevaluation/root-cause.md`](p7-reevaluation/root-cause.md). The original P7 evidence remains in
`runs/<model>/` and in the Git history.

## Follow-up: Gemini Pro's generated test suite (not part of the measurements)

After the benchmark, Gemini Pro's hanging test suite was investigated separately. The details are in
[`runs/gemini-pro/followup-test-repair/README.md`](runs/gemini-pro/followup-test-repair/README.md).

**Cause.** One generated test calls `SessionCleanupTask.run()`, a background loop that is endless by design.
Wingman's runner (before `4538332`) then killed the whole run without any result, so the AI repair could not start.

**Fix.** Wingman now stops a single test after 30 s and keeps partial results. With that, the unchanged suite completes
and shows 2 more test defects that the hang had hidden. Gemini Pro repaired 2 of the 3 test defects through Wingman's
repair workflow; no production code changed.

| | Before the follow-up | After the follow-up | After the assisted follow-up |
|---|---|---|---|
| Generated suite | times out, no results | completes: 18 passed, 1 failed | completes: 19/19 passed |
| Independent acceptance | 16/16 | 16/16 | 16/16 |
| Additional model cost | | 0.67 USD (14 calls) | 0.14 USD (6 calls) |

**The last failure needed human guidance.** It was a test defect in route discovery: with FastAPI 0.162 the router's
routes are not listed in `app.routes`. Gemini Pro did not resolve it within the protocol's limits.

In an **assisted** step, the developer gave that diagnosis to Gemini Pro through the Change Studio. Gemini Pro then
proposed a minimal test correction, which was approved. Assertions and markers are unchanged, and no application
code changed ([`runs/gemini-pro/assisted-followup/README.md`](runs/gemini-pro/assisted-followup/README.md)).

The benchmark table above reports P7 as measured. Neither follow-up changes any of its values.

## Limitations

- **One run per model.** These are exploratory observations, not statistically significant results. LLM output is
  non-deterministic.
- **Two Wingman versions.**
  - P1–P6 ran on `e9ba763` and P7 on `7d9f1a2`.
  - The fix changes only how maintenance requests are classified, analysed and verified.
  - Total cost combines measurements from both versions.
- **The re-evaluated maintenance request is worded differently** from the original one. It was the same for all
  three models.
- **Provider routes.**
  - DeepSeek ran through OpenRouter.
  - The Gemini models ran directly through Google, because the project's OpenRouter key blocks Google models.
  - The provider adapters translate Wingman's reasoning-effort setting differently.
- **Model substitution.** `gemini-3-pro-preview` was no longer available. Its successor in the same Pro line,
  `gemini-3.1-pro-preview`, was used.
- **Operator policy.** It excluded human diagnosis by design, so failures a person could have pointed out quickly
  stayed unrepaired.
- **Measured durations** include Docker builds and sandbox runs. Gemini Flash's P1–P6 duration includes about 2.5
  minutes spent correcting the acceptance harness's click handling (expectations unchanged).
- **A fourth, weaker model** (`gemini-2.5-flash-lite`) was considered as a baseline. Google refuses it for this API
  key ("no longer available to new users"), so it was not run
  ([`evidence/compat-check-gemini-2.5-flash-lite.json`](evidence/compat-check-gemini-2.5-flash-lite.json)).

## Reproduction and evidence

| Path | Content |
|---|---|
| [`experiment-protocol.md`](experiment-protocol.md) | frozen protocol: inputs, operator policy, measurement definitions |
| [`independent-acceptance-tests.md`](independent-acceptance-tests.md), [`scripts/acceptance.cjs`](scripts/acceptance.cjs) | acceptance suite A1–A16 |
| [`config/`](config/) | per-run copies of Wingman's models file (one model per run); `*-p7.toml` add the P7 spending cap |
| [`prompts/`](prompts/) | initial prompt, maintenance requests (original and re-evaluation), design-refinement text |
| [`evidence/`](evidence/) | structured-output compatibility checks; SHA-256 of the original applications |
| `runs/<model>/timeline.jsonl` | every operator step of the generation run, with time, phase and Wingman's cost and call counter |
| `runs/<model>/clarification-decisions.json`, `answers-round*.json`, `design-*-report.txt` | clarifying answers and design review per run |
| `runs/<model>/acceptance.json`, `deployment-validation.json` | acceptance of the original applications (after the original P7) |
| `runs/<model>/project-export/` | the complete Wingman project after the original P7 |
| [`p7-reevaluation/root-cause.md`](p7-reevaluation/root-cause.md) | why the original maintenance missed the page, and the fix |
| `runs/<model>/p7-reevaluation/restore-check.json` | proof that P7 started from the authentic pre-maintenance state |
| `runs/<model>/p7-reevaluation/timeline.jsonl` | every step of the re-evaluation, with Wingman's cost and call counter |
| `runs/<model>/p7-reevaluation/acceptance.json`, `acceptance-output.txt`, `acceptance-run.json`, `runtime-logs.json` | final independent acceptance results |
| `runs/<model>/p7-reevaluation/project-export/` | the complete Wingman project after the re-evaluated P7 (change CH-2) |
| [`scripts/`](scripts/) | drivers (`bench.py`, `bench_p7.py`), restore check (`verify_restore.py`), acceptance (`validate_deployment.py`, `p7_acceptance.py`), result collection (`collect.py`), consistency check (`check_consistency.py`) |

Project ids: `benchmark-tictactoe-deepseek`, `benchmark-tictactoe-gemini-flash`, `benchmark-tictactoe-gemini-pro`.

**To repeat the P7 re-evaluation of one model** (Wingman `7d9f1a2`; this makes paid model calls):
1. Copy `runs/<model>/project-export` into an empty workspace, without `.wingman/llm-cache`.
2. Start Wingman with `WINGMAN_WORKSPACE=<that folder>` and `WINGMAN_MODELS=config/models-<model>-p7.toml` on the
   port named in `bench_p7.py`.
3. Run `bench_p7.py <model> restore CH-1`, then `verify_restore.py <model>`. Follow with the gate steps and P7 as
   recorded in `runs/<model>/p7-reevaluation/timeline.jsonl`, then `p7_acceptance.py <model>`.

To regenerate the results files from the evidence, run `python scripts/collect.py`, then
`python scripts/check_consistency.py`.
