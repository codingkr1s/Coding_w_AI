# Engineering intelligence: audit and implementation plan

Date: 23 Nov 2026. Audit from source code (not READMEs), baseline: backend 299 passed / 8 skipped, frontend 92/92,
typecheck and build green, working tree clean except the untracked `workspace/`.

## 1. Audit

| Area | Capability | State | Where |
|---|---|---|---|
| Testing | test generation, Docker sandbox, junit parsing | fully implemented | `lifecycle._generate_tests`, `tools/sandbox.py` |
| | dependency preflight, project test environment | fully implemented (previous session) | `tools/preflight.py`, `lifecycle._preflight`, `_prepare_environment` |
| | root-cause classification and grouping | fully implemented | `tools/failures.py` |
| | requirement states incl. blocked | fully implemented | `failures.requirement_states`, `verification.requirement_rows` |
| | diagnosis deterministic first, Tester only for tests that ran | fully implemented | `lifecycle._diagnose` |
| | timeouts as a category | **missing** (a killed run is reported, but not classified per test) | |
| Changes | intent detection, direct code edits, blocked states, honest completion | fully implemented | `tools/change_intent.py`, `changes.py` |
| | requirement/design/code(drift) change plans, snapshots, restore, version conflicts | fully implemented | `changes.py`, `tests/test_changes.py` |
| | design change test (Scenario 4) | implemented, **covered only indirectly** | |
| Agents | structured-output tool loop chosen by the model | **implemented but narrow**: Tester only, 3 file tools, no registry, no per-agent permissions, no argument validation beyond one schema, events not marked as model-selected | `agents/tester._investigate`, `tools/agent_tools.py` |
| | native provider tool calling | **not used** (and not assumed: DeepSeek via OpenRouter is driven through JSON-schema output, which the providers already support) | `llm/openrouter_provider.py` |
| | MCP | **missing** (`mcp` package not installed) | |
| Reliability | budget limits, provider quota stop, bounded transient retries with Retry-After, cache keyed by agent/task/chain/system/messages/schema | fully implemented | `llm/router.py`, `llm/budget.py` |
| | interrupted job detection after restart | implemented | `orchestrator.recover_interrupted` |
| | **failure classification for the user** | **defective**: every failure becomes "Something went wrong while …: <exception>" in the chat; no category, no recovery, nothing persisted | `orchestrator._run`, `_fail` |
| | resume | **implemented but invisible**: re-running a step re-uses the cached answers of completed AI calls (no second cost), but the UI never says so | |
| | local fallback (Ollama) | implemented as a provider; used only when configured in an agent's chain | `llm/ollama_provider.py`, `config.py` |
| UI | presentation layer, Tests/Change Studio/Blueprint/Verification | fully implemented | `lib/presentation.ts`, `lib/testing.ts`, `lib/changeflow.ts` |
| | Activity shows tool events | partially: shows tool + path; not who chose it, not arguments/outcome | `OperationsInspector.tsx` |
| | Overview "next action" after a failure | partially: phase note only, no category/recovery | `presentation.nextAction` |

## 2. Gaps and root causes

1. **Agent tools (C)**: the only model-selected tool loop is hard-wired into the Tester with a `Literal` of three tools.
   Tools exist as services (trace impact, design rules, failure analysis, preflight, drift) but no agent can reach them.
2. **Failure explanation (D)**: `_run` catches exceptions and writes their text; the exception *types* already carry the
   cause (BudgetExceededError, ProviderQuotaError, LLMUnavailableError, ProviderError, ValidationError …) but that
   knowledge is dropped before it reaches the UI.
3. **Timeouts (A)**: a run killed by the timeout records `report.error`, the analysis does not turn it into a cause.

## 3. Plan (reuse first)

### C. Tool registry and bounded agent loop
- `tools/registry.py`: `ToolSpec` (name, description, Pydantic argument model, read-only flag, per-call limit, handler)
  wrapping **existing** services: file read/list/symbols, failure groups (`failures.analyse`), requirement details and
  states, design element lookup, rule validation (`check_design`), trace impact (`codetrace.impact`), structural drift
  (`compare_design_code`, read-only), preflight report. No write tool, no shell, no network.
- Per-agent allowlists (Tester, Developer, Architect); the selection schema offers only the allowed names, arguments
  arrive as JSON and are validated against the tool's model; invalid calls are rejected and logged.
- `Agent.investigate(goal, toolbox, max_steps)`: the model picks the next tool or `done`; results are returned as
  observations; limits: steps, calls per tool, result size; every call is logged with `selected_by: "model"`.
- Used by: Tester (failure diagnosis, replaces the old loop), Developer (AI code edits and change diffs: inspects
  related code before writing), Architect (targeted design fix: may validate and look up elements first).
- MCP: **not added**. Agents run inside the backend; an MCP server would add a dependency and a new security boundary
  without adding model-selected tool use inside Wingman. The registry is MCP-shaped (name, description, JSON schema),
  so exposing a read-only subset later is a thin adapter. Documented trade-off.

### D. Failure classification and recovery
- `llm/failures.py` (`classify_failure`): budget / quota / auth / provider unavailable / rate limit / network /
  invalid model output / sandbox / tool / internal — with a plain explanation, the recovery, and whether a retry can help.
- Persist `meta.last_failure` (operation, phase, category, message, recovery, resumable, time); clear it when the same
  step later succeeds. Chat error messages use the classified text.
- UI: Overview next action and the failed phase show the classified reason and the right action ("Retry — completed
  AI steps come from the cache", "Raise the budget", "Check the API key", "Wait until …").

### A. Timeouts
- A timed-out run becomes an `infrastructure` root cause ("The test run was stopped after N s") instead of an error
  string only.

### UI
- Activity: tool events show who chose the tool (model vs. Wingman), the arguments and the outcome; rejected calls are
  visible. No reasoning is shown.

## 4. Testing strategy
- Backend: registry permission and argument validation, step and per-tool limits, model-selected tool flow with a
  scripted fake provider (Scenario 7), no write tool reachable; failure classification per exception type; budget
  exhaustion and interruption persist `last_failure` and the retry re-uses cached calls (Scenarios 8, 9).
- Frontend: presentation of `last_failure`, tool event labels.
- Browser: Activity with tool events, Overview after a classified failure (mock server, copies only).

## 5. Risks
- Extra tool-selection steps cost model calls: bounded (2–4 steps), visible in Activity, cached.
- A real DeepSeek run is needed to know how well the model selects tools; mocks only prove the plumbing.
