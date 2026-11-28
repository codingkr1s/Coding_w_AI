# How Much Does the Model Matter?

| Metric | DeepSeek Flash | Gemini Flash | Gemini Pro |
|---|---|---|---|
| Independent tests | 16/16 | 16/16 | 16/16 |
| Maintenance (move counter) | PASS | PASS | PASS |
| P1–P6 time | 15.9 min | 17.0 min | 34.9 min |
| P7 time | 3.9 min | 6.8 min | 8.9 min |
| Total LLM cost | $0.12 | $0.64 | $1.86 |
| P7 AI repairs | 0 | 3 | 0* |

**Setup:** Same specification, Wingman workflow (P1–P7), operator policy and maintenance request for every model.
The software was judged by 16 independent browser checks of the deployed game: 12 gameplay, 4 move counter.

**Method:** One exploratory run per model. P1–P6 come from the original runs (Wingman e9ba763). P7 was re-run on
Wingman 7d9f1a2, after a Wingman maintenance-analysis fix, from each project's authentic pre-maintenance state. No
application was regenerated.

\* Gemini Pro's own test suite never finishes, so no repair could start.

**Takeaway:** Once Wingman's maintenance analysis was fixed, all three models delivered a fully working application.
The cheapest model was also the fastest, and higher cost bought no better result.
