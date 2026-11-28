# How Much Does the Model Matter?

| Metric | DeepSeek Flash | Gemini Flash | Gemini Pro |
|---|---|---|---|
| Independent tests | 16/16 | 12/16 | 12/16 |
| P1–P7 time | 20.3 min | 22.1 min | 43.1 min |
| LLM cost | $0.11 | $0.58 | $1.63 |
| AI repairs | 1 | 24 | 0* |
| Maintenance | Works | Not visible | Not visible |

- One exploratory run per model.
- The generated applications were evaluated unchanged, using the corrected deployment infrastructure.
- \* Gemini Pro's generated test suite did not finish, which prevented repair attempts.
- The Gemini maintenance checks could not execute because the move counter was missing from the UI. Gameplay passed 12/12 for all three models.

**Takeaway:** The cheapest model produced the only application that passed all 16 independent checks. Higher model cost did not translate into better results in this experiment.
