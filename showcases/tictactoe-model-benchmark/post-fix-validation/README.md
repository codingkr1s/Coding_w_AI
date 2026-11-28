# Post-fix validation of the original benchmark applications

The three-model benchmark (`../`) ran on Wingman `e9ba763`. There, DeepSeek's Flask app could not be deployed,
because Wingman only knew ASGI and CLI deployments. Wingman was then fixed (`904e623`, `52de990`). The three
**original** generated applications were deployed and tested again on the fixed platform, with no regeneration, no
AI repair and no LLM calls.

| File | Content |
|---|---|
| [`presentation-table.md`](presentation-table.md) | final slide table, footnote, green strip, original and post-fix tables |
| [`deployment-fix-summary.md`](deployment-fix-summary.md) | root cause, code changes, regression tests |
| [`comparison-methodology.md`](comparison-methodology.md) | how original and post-fix results are kept apart |
| [`results-postfix.json`](results-postfix.json), [`results-postfix.csv`](results-postfix.csv) | original and post-fix values side by side |
| `evidence/<run>-postfix-log.json` | every validation step with timestamps, deployment checks, diagnosis, repair diff, LLM call counter, hash comparison |
| `evidence/<run>-acceptance-postfix.json` / `.log` | the frozen acceptance suite's results per check |
| `evidence/<run>-runtime-logs.json` | the application's server log from Run & Preview |
| `evidence/hashes-original-export.json` | SHA-256 of every original app and test file |

## Result in one line

DeepSeek's unchanged app passes **16/16** through Wingman's corrected official deployment path. Gemini Flash and
Gemini Pro are unchanged at **12/16**: their games work, but their move counter is still not displayed.

The original benchmark results (`../results.json`) stay as they were: 0/16, 12/16 and 12/16, with all maintenance
outcomes FAIL.

## Checklist

| # | Check | Evidence |
|---|---|---|
| 1 | WSGI defect fixed | DeepSeek: the original asgi configuration fails at startup, then `server_mismatch` is diagnosed (confirmed), the deterministic repair is applied and the WSGI deployment is verified; real Docker test in `test_wsgi_deploy.py` |
| 2 | FastAPI deployment still works | both Gemini apps verified unchanged as ASGI |
| 3 | CLI unaffected | the CLI render is asserted unchanged; the existing CLI deploy and runtime tests pass |
| 4 | Regression tests pass | 13 new + 35 deploy/runtime-related + codetools 32 + frontend 154 |
| 5–6 | Original apps unchanged | SHA-256 before = after for 17 / 13 / 14 files |
| 7–8 | No LLM phase re-run, no AI repair | 0 LLM calls (counter); instance with `WINGMAN_LLM=mock`; only `deploy/validate`, the deterministic `deploy/repair`, `runtime/launch` |
| 9 | Original evidence unchanged | no diff on `../results.*`, `../runs/*` |
| 10 | Frozen acceptance suite | `../scripts/acceptance.cjs`, unchanged since the benchmark |
| 11 | Post-fix results backed by execution | acceptance JSON and logs, runtime logs |
| 12 | Original and post-fix separated | separate folder and files; `presentation-table.md` labels every number |
| 13 | No credentials | checked: no API keys in the folder |
| 14 | Platform fix committed separately | `904e623` + `52de990` (platform) before the evidence commit |
