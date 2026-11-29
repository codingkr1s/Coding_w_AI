# Assisted follow-up: the last failing Gemini Pro test

A **human-guided** follow-up, separate from both the benchmark and the first follow-up
([`../followup-test-repair/`](../followup-test-repair/README.md)). It changes none of their values. The protocol of the
benchmark excluded human diagnosis. Here the developer diagnosed one failure and gave the diagnosis to Gemini Pro
through Wingman.

| | |
|---|---|
| Starting point | the project after the first follow-up: 18 of 19 generated tests passing |
| Wingman | `4538332`, unchanged in this step |
| Model | `gemini:gemini-3.1-pro-preview`; no fallback |
| Limits (set by the developer) | at most 2 attempts and 0.25 USD; spending cap in `config/models-gemini-pro-assisted.toml` |

## Diagnosis (developer, verified by running the code)

`tests/integration/test_api.py::test_rest_api_dispatch` failed with 404 on its move request. **This is a test defect,
not an application defect.** Checked with FastAPI 0.162, locally and in the `wingman-sandbox:1` image:

- **The application is correct.**
  - `app.openapi()["paths"]` lists `/`, `/game`, `/game/move`, `/game/reset` and `/health`.
  - `POST /game/move?session_id=<id>` with `{"position": 0}` returns 200 and places X.
  - The browser UI reads these paths from `/openapi.json` (16/16 independent checks).
- **The test cannot find the routes.**
  - Its helper `get_api_paths()` iterates `app.routes` and reads `route.endpoint`.
  - With FastAPI 0.162, the routes of the included `APIRouter` appear there as one `_IncludedRouter` object without
    path or endpoint, so the lookup finds nothing.
  - The test then uses its guessed fallback `/game/{session_id}/move`, a URL the application never defined.

## Attempts

| # | Wingman workflow | What the model received | Result | Cost |
|---|---|---|---|---|
| 1 | Change Studio, "Report a bug" (CH-3); the Tester diagnoses | the diagnosis above ([`diagnosis-1.txt`](diagnosis-1.txt)) | correct diagnosis (`test_defect`; it names the `_IncludedRouter` behaviour and the query parameter), but **no file** returned; the plan was closed without writing anything | 0.090 USD, 3 calls |
| 2 | Change Studio, "Edit code" (CH-4); the Developer edits the named test file | the same diagnosis with the file named ([`diagnosis-2.txt`](diagnosis-2.txt)) | minimal diff, reviewed and **approved** | 0.054 USD, 3 calls |

The repair session's own human-guided option, the decision "the test is wrong", sends a fixed sentence only. Gemini
Pro had already classified the failure as a test defect in 4 earlier attempts. What it lacked was the cause, and only
the Change Studio carries the developer's own text. Hence attempts 1 and 2.

**Approved change** ([`approved-test-repair.diff`](approved-test-repair.diff)):
- The fallback move path is now the real route `/game/move`.
- `session_id` is passed as a query parameter.

The three checks are unchanged: GET returns 200 with a `session_id`, the move returns 200, and the board contains X.
The `assert` lines and the requirement and criterion markers are byte-identical, and no application file changed.

## Results

| | Result |
|---|---|
| Generated test suite (Wingman, Docker sandbox) | **19/19 passed**, 0 failed, 0 skipped. Every test terminates (locally 0.6 s in total; the slowest test 0.03 s) |
| Independent acceptance (frozen A1–A16) | **16/16**: 12/12 gameplay, 4/4 move counter, 0 not executed, 0 model calls |
| Deployment | validated (image built, started, `/health` answered) |
| Additional model calls | 6 calls, 14,743 input and 9,546 output tokens, **0.144 USD** (limit 0.25 USD), 3.9 min |
| Application code | byte-identical to the P7 re-evaluation (`../p7-reevaluation/project-export/app`); since then only 3 test files changed (2 in the first follow-up, 1 here) |
| DeepSeek, Gemini Flash, Wingman code | untouched |

## Files

| File | Content |
|---|---|
| `timeline.jsonl` | every step, with Wingman's cost and call counter |
| `diagnosis-1.txt`, `diagnosis-2.txt` | the developer's text, verbatim as sent |
| `approved-test-repair.diff` | the applied change |
| `acceptance.json`, `acceptance-output.txt`, `acceptance-run.json`, `runtime-logs.json` | final independent acceptance |
| `project-export/` | the project afterwards (changes CH-3 and CH-4 in `maintenance/changes/`) |
