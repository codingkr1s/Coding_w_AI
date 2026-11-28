# Slide: How Much Does the Model Matter?

| Metric | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Independent tests (post-fix) ¹ | **16 / 16** | **12 / 16** | **12 / 16** |
| P1–P7 time | **20.3 min** | **22.1 min** | **43.1 min** |
| LLM cost | **$0.11** | **$0.58** | **$1.63** |
| AI repair attempts | **1** | **24** | **0** ² |
| Maintenance (move counter) | **Works** ³ | **Not visible** | **Not visible** |

¹ Gameplay 12/12 for all three. Move counter 4/4 for DeepSeek; 0/4 for both Gemini apps, because no counter is
displayed (not executable, not failed). These are post-fix results on Wingman `52de990`. In the original benchmark
(`e9ba763`), DeepSeek scored 0/16, because Wingman started its Flask app with an ASGI server.
² Its generated test suite never finished (a test calls an endless loop), so no repair could start.
³ Verified post-fix through Wingman's corrected deployment. In the original lifecycle all three maintenance
outcomes were FAIL.

**Footnote for the slide:** One run per model. Same generated applications as in the original benchmark. The
deployment fix was applied to the Wingman platform only: no application was regenerated or edited, and the post-fix
validation made no LLM calls.

## Green strip

> **The cheapest model ($0.11) produced the only app that passed all 16 checks — 14× the spend bought a bigger design, not better software.**

More cautious alternative:

> **In one run per model, price did not predict quality: the $0.11 model's app passed 16/16, the $1.63 model's 12/16.**

## Original benchmark table (unchanged, Wingman `e9ba763`)

| Metric | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Independent tests | 0 / 16 (16 not executable: the deployment did not start) | 12 / 16 (4 not executable) | 12 / 16 (4 not executable) |
| Time to working app | not reached | 16.8 min | 34.6 min |
| P1–P7 time | 20.3 min | 22.1 min | 43.1 min |
| LLM cost | $0.11 | $0.58 | $1.63 |
| AI repair attempts | 1 | 24 | 0 |
| Maintenance | FAIL | FAIL | FAIL |

## Post-fix validation table (Wingman `52de990`, original applications, no LLM calls)

| | DeepSeek V4.1 Flash | Gemini 3 Flash | Gemini 3.1 Pro |
|---|---|---|---|
| Deployment as originally configured | ASGI: image built, **startup failed** | ASGI: verified | ASGI: verified |
| Wingman diagnosis | `server_mismatch`, confirmed | – | – |
| Deterministic repair (no AI) | Serve with gunicorn (WSGI); Dockerfile only | not needed | not needed |
| Final deployment | **WSGI: verified** | ASGI: verified | ASGI: verified |
| Run & Preview | running (wsgi) | running (asgi) | running (asgi) |
| Gameplay A1–A12 | 12/12 | 12/12 | 12/12 |
| Move counter A13–A16 | **4/4** | 0/4 (4 not executable) | 0/4 (4 not executable) |
| LLM calls during validation | 0 | 0 | 0 |
| App and test files unchanged | yes (17) | yes (13) | yes (14) |
| Validation duration | 2.3 min | 1.4 min | 1.3 min |
