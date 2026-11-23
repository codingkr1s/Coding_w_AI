# Real agent tool validation (DeepSeek)

Date: 23 Nov 2026.
Model: `openrouter:deepseek/deepseek-v4.1-flash-1017`, the configured chain with no fallback.

**Harness**: `scripts/validate_agent_tools.py` runs on a temporary copy of the Library project. The copy holds the recorded jinja2 test run as its latest run, with `llm-cache` excluded and the cost meter reset. A hard budget is checked before every request (repair attempts included).

**Raw evidence**: `docs/validation/agent-tools-2026-11-23.json` and `…-developer-rerun.json`. They contain every LLM event, tool call, observation and conclusion.

Tool choices come only from the model. The harness passes a goal and the agent's permitted tools to `Agent.investigate`. Nothing in the harness or the orchestrator picks a tool. Each call is recorded by the registry with `selected_by: "model"`.

## Usage

| Run | LLM requests | Input tokens | Output tokens | Cost (OpenRouter-reported) | Wingman cache hits | Retries / repairs |
|---|---|---|---|---|---|---|
| Main run (3 experiments) | 12 | 14 461 | 2 739 | $0.00219 | 0 | 0 |
| Developer rerun after the fixes | 3 | 1 981 | 381 | $0.00056 | 0 | 0 |
| **Total** | **15 of 15 allowed** | 16 442 | 3 120 | **$0.00275 of $0.15** | 0 | 0 |

Every reply matched the selection schema on the first attempt, so there were no repair attempts.

## Architect

- **Task**: "Investigate whether this design is structurally consistent, and identify the classes and requirements involved in the borrowing workflow."
- **Permitted tools**: validate_design, design_element, requirement, trace_impact.

**Choices (all valid, all executed)**:
1. `validate_design {}` returned "No errors or warnings".
2. `trace_impact {"ref": "class:Loan"}` returned the sequences, classes and use cases linked to Loan.
3. `design_element {"name": "UC-2"}` returned UC-2, which is "Log out".

**Conclusion (grounded)**:
- It stated that the design is structurally consistent *at the level the rules check*, and that this says nothing about behaviour.
- It listed the classes reached through `Loan`.
- It noticed that UC-2 is "Log out", not borrowing, and named the missing evidence: the borrow use case and its requirement ids.

**Weakness**: The third call was a guess. `trace_impact` returned only ids, so the agent could not tell which use case is "Borrow". **Fixed**: trace results now carry names ("UC-5 Borrow a copy").

## Developer

- **Task**: "Inspect the implementation of the borrowing validation and determine whether it matches the approved design."
- **Permitted tools**: read_file, list_files, symbols, design_element, requirement, drift.

**Main run**:
- Calls: `list_files`, `read_file {"path": "library_management_system/services.py"}`, `symbols {same file}`.
- Result: the file has 21 204 characters, and the tool result was cut after 6 000, before `LoanService.borrow_copy`.
- Conclusion: it correctly said it could **not** judge the rules, because the method body was not visible. It reported the constants it did see (`MAX_ACTIVE_LOANS = 3`, `LOAN_PERIOD_DAYS = 14`) and made no unsupported claim.

**Fix**: `read_file` takes an optional `symbol` ("Class.method") and returns only that source (AST). A cut-off result now says how to read one part.

**Rerun (2 steps, the last 3 requests of the budget)**:
- Calls: `list_files`, then `symbols`.
- With only two steps the agent never reached `read_file … symbol`. Its conclusion again honestly reported the missing method body.

**Not verified with the real model**: that DeepSeek uses `symbol`. That needs a run with 3–4 steps.

**Observation**: The agent spent its first step on `list_files` both times. When the request already names the file (as in Wingman's edit flow), that step is avoidable.

## Tester

- **Task**: "Investigate the unsuccessful test run: identify the likely shared root causes, tell environment failures apart from behavioural assertion failures, and say which evidence should be inspected before proposing a repair."
- **Permitted tools**: test_failures, failure_group, read_file, list_files, symbols, requirement, design_element, preflight.

**Choices**:
1. `test_failures {}`.
2. `failure_group {"key": "assertion:tests/unit/test_models_and_auth.py::test_verify_password_against_hash"}`.
3. `read_file {"path": "library_management_system/services.py"}`.

**Conclusion**:
- "Two distinct causes, not one". One is the environment: jinja2 is declared but not installed, 55 tests could not run, and they "prove nothing about behaviour".
- The other is a real assertion failure (REQ-21). For it, the agent identified the actual defect:
  - `hash_password` formats `"${}${}${}${}"`, which yields 5 parts after `split("$")`;
  - `verify_password` requires 4 parts.
- **Checked against the code (`services.py` lines 125 and 139–140): correct.** This is a real application defect found by the real model through tools it chose.

**Weakness**: The agent believed 3 "failed" tests were unaccounted for. The summary listed `failed: 4`, and 3 of those are import errors in test bodies, already inside the jinja2 group. **Fixed**: `test_failures` now states, per cause, in which phase the tests failed ("52 in setup, 3 in the test body"), and that every test that did not pass belongs to exactly one cause.

## Verified by what

| Claim | Status |
|---|---|
| DeepSeek returns valid `{tool, args_json}` choices under the strict schema, first attempt | **Real-model verified** (15/15) |
| Choices are relevant to the goal and stay within the agent's permissions | **Real-model verified** (Architect 3/3 permitted, 2 of 3 relevant; Developer 5/5 permitted and relevant; Tester 3/3) |
| Results return to the agent and are used in its conclusion | **Real-model verified** (all three conclusions cite tool results) |
| Agents avoid unsupported claims (structure vs behaviour, could-not-run ≠ failed) | **Real-model verified** in all three conclusions |
| Refusal of unpermitted, unknown, malformed or excessive calls; path traversal; timeouts; tool exceptions; missing artefacts; malformed model output | **Mock verified** (`tests/test_agent_tools.py`, 14 tests). The real model never produced such a call. |
| `read_file … symbol`, labelled trace results, phase-aware failure summary used by the real model | **Not verified with the real model** (fixes made after the main run; the remaining budget was spent on the Developer rerun) |

## Defects found and fixed in this round

1. **Tool choices could be cut off by hidden reasoning tokens.** The cap was 600, while Architect and Developer run at reasoning effort "medium". It was raised to 4 000. It is a bound, not a cost. Found by inspection before the real run; regression test added.
2. **Long files hid the relevant code**: added `read_file` with `symbol` and a hint in the cut-off message.
3. **Trace results without names**: added labels.
4. **Ambiguous failure counts**: phase-aware summary.
5. **A non-object `args_json` (for example a list) crashed the event logging.** Found by the new safety tests; now refused cleanly.
6. **A selection the model never gets into shape ended the whole job.** Now it ends only the investigation, recorded as a refused "(selection)" event. Budget and quota stops still propagate.
7. **No timeout for tools**: added 15 s per tool call.
