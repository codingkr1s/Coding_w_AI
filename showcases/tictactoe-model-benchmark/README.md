# Tic-Tac-Toe model benchmark: DeepSeek V4.1 Flash vs Gemini 3 Flash vs Gemini 3.1 Pro

**Question:** Does a more capable or more expensive LLM deliver better software engineering results when the
surrounding workflow (Wingman) stays the same?

**Results and the slide table:** [`results-summary.md`](results-summary.md).

**Post-fix validation:** after the benchmark, Wingman's WSGI deployment defect was fixed (`904e623`, `52de990`). The three ORIGINAL applications were then deployed and tested again, with no regeneration and no LLM calls: [`post-fix-validation/`](post-fix-validation/) (final slide table in [`post-fix-validation/presentation-table.md`](post-fix-validation/presentation-table.md)). The original results in this folder are unchanged.

| Project id | Model | Independent tests | Cost | Maintenance |
|---|---|---|---|---|
| `benchmark-tictactoe-deepseek` | `deepseek/deepseek-v4.1-flash-1017` | 0/16 (deployment does not start; 16/16 supplementary) | $0.11 | FAIL |
| `benchmark-tictactoe-gemini-flash` | `gemini-3-flash-preview` | 12/16 | $0.58 | FAIL |
| `benchmark-tictactoe-gemini-pro` | `gemini-3.1-pro-preview` | 12/16 | $1.63 | FAIL |

## Contents

| Path | What |
|---|---|
| `experiment-protocol.md` | frozen before the first run (committed in `cdf1efd`, before any benchmark project existed) |
| `independent-acceptance-tests.md`, `scripts/acceptance.cjs` | black-box browser acceptance suite A1–A16 |
| `prompts/` | the identical initial prompt, maintenance request and design-refinement text |
| `config/models-<run>.toml` | per-run copies of Wingman's models file (only the model line and the call limit differ) |
| `scripts/` | operator driver (`bench.py`), clarification answering (`answer.py`), design report, metric collection |
| `runs/<run>/` | the timeline, decisions, acceptance results and the full exported Wingman project |
| `results.json`, `results.csv`, `results-summary.md` | measured results, the slide, the analysis and the limitations |

## Integrity

- **Wingman was not modified.** The code under `backend/`, `frontend/` and `config/` is identical to `e9ba763`
  (`git diff e9ba763 -- backend frontend config` is empty). The shared servers (8010, 8030) and all other projects
  were not touched.
- **Isolation.** Each run had its own Wingman process: ports 8041/8042/8043, its own workspace under
  `C:\Users\nevio\wingman-benchmark\<run>`, its own models file via `WINGMAN_MODELS`, and dedicated containers for
  the acceptance tests. The runs were executed sequentially.
- **No generated file was edited by hand.**
  - Every change to an application came from Wingman's agents through its gates.
  - Approvals were given by the operator under the frozen policy, with the user's go-ahead.
  - Gate overrides carry a recorded reason.
- **No secrets are included.** Exports exclude the LLM cache, virtual environments and caches.

## Reproduce

1. **Start one isolated instance per run** (example: DeepSeek):
   ```powershell
   $env:WINGMAN_WORKSPACE='C:\some\empty\folder'
   $env:WINGMAN_MODELS='<repo>\showcases\tictactoe-model-benchmark\config\models-deepseek.toml'
   cd backend; .\.venv\Scripts\python.exe -m uvicorn wingman.main:app --port 8041
   ```
2. **Drive the run with `scripts/bench.py deepseek <command>`.** The sequence is the one recorded in
   `runs/deepseek/timeline.jsonl`; the decision rules are in `experiment-protocol.md`.
3. **Play the deployed image with the acceptance suite:**
   `node scripts/acceptance.cjs http://127.0.0.1:<port>/ out.json [adapter.json]`. It needs `puppeteer-core` (in
   `frontend/node_modules`) and Microsoft Edge.

LLM output is non-deterministic, so a repetition produces a comparable but not identical run.
