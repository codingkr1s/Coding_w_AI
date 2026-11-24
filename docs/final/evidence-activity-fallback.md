# Evidence, Activity, fallback and Assistant: audit and status

Workstreams A (Gemini fallback), I (Evidence Lab), J (Activity & Budget) and K (Assistant and status), plus scenarios 17–20. The audit used the real Sports Booking Manager data (read-only; browser checks ran on a copy). No real LLM call was made.

## Audit: root causes

| Observed | Root cause (verified) |
|---|---|
| Activity showed green checkmarks for "validating deployment" although the deployment failed | The job runner published only `completed / failed / budget / quota`. "Completed" meant "the job raised no exception". What the job found (the container did not start) was never part of the operation event. |
| "Architecture checks: 8/9" next to "0 structural drift" | These are different measures: drift is the AST design↔code comparison, and the fitness checks F1–F10 include deployment (F9). On the real project, F9 failed because the container did not start. The tile showed only the counts; the failing check could not be opened. |
| "21/21 functional verified" vs Blueprint "25/25" | Different denominators: Evidence counts functional requirements, the Blueprint counts all 25 (incl. 4 non-functional, which do have passing tests). Real data: `verified 21/21`, `verified_all 25/25`. |
| Task Manager showcase results inside the Sports Booking Manager evidence | `evidence_of` appended `showcase_results()` (the global `showcases/results` folder) to every project's evidence. |
| "Project costs ≈ $0.18" vs "Provider daily budget $2.43 of $10" | Both values were correct but unlabelled: one is this project's spend as reported per request; the other is the key's daily usage across all projects, as OpenRouter reports it. |
| "Clear cache (34)" without explanation | A direct POST with no confirmation and no statement of scope. |
| Fallback | A chain in `models.toml` already moved on to the next entry on any provider error, without consent. The configured chain has one model, so no fallback existed; there was no per-project policy and no capability check. Quota already stopped without switching (kept). |
| Assistant | Already filters messages per screen (`contextMessages`) and condenses routine notices. It offered no screen-specific questions (it had deliberately removed generic ones). |

## Implemented

### A. Fallback (`llm/fallback.py`, `llm/router.py`, `config.py`, `failures.py`, `api_observability.py`)
- **Configuration.** An optional `[fallback]` section in `config/models.toml` (or `WINGMAN_FALLBACK_MODEL`) declares the model and its capabilities: `structured`, `context_tokens`, `max_output_tokens`. Nothing is configured by default. The primary chain stays unchanged.
- **Per-project policy** (`meta.fallback_policy`), changed only through the UI or API and recorded in the change history:
  - `disabled` (default);
  - `ask`: the step stops with a classified failure `fallback_offer`. The developer allows the fallback once (`meta.fallback_consent`), and the permission is cleared when the next operation ends;
  - `auto`.
- **Eligible failures only**, after the router's own retries and repair:
  - provider unavailable;
  - invalid structure after repair;
  - unsupported response mode;
  - rate limit, but only when the fallback runs on a different provider.
- **Never used for:**
  - Wingman's budget (`BudgetExceededError` is raised before the request);
  - the key's spending limit (quota);
  - auth and configuration errors;
  - refusals;
  - non-provider errors;
  - a model that is already part of the chain.
- **Capability check** before use:
  - structured output when a schema is required;
  - estimated input against the context window;
  - requested output against the output limit. The repair expansion is capped at that limit.

  If the check fails, the event `fallback_rejected` is recorded and the step fails with the reason.
- **Same rules as the primary:**
  - the same Pydantic validation and repair loop;
  - the same `CallScope` budget checks;
  - cache entries keyed by the fallback model's identity, so a primary request never reuses the fallback's stored answer.
- **Attribution:** LLM events carry `fallback_from` and `fallback_reason`, plus the actual model, tokens and cost. The routing events `fallback_offered`, `fallback_started` and `fallback_rejected` are recorded. Each use posts a chat notice.
- **UI:**
  - the AI budget panel has a compact "Fallback model" block (Never / Ask first / Automatic). Without a configured model it says that none is configured;
  - after an offer, it shows "Allow <model> once";
  - the Overview next action reads "Decide on the fallback";
  - Activity marks every fallback call.

### I. Evidence Lab (`insights.evidence_of`, `tools/verification.py`, `EvidenceView.tsx`)
- **I1, inspectable checks.** Each fitness check carries `expected`, `basis` (what it is computed from, including the code version), `screen` and `action`. Failing checks are listed open by default; all checks are available on request. Each check has an "Open" button to the screen that resolves it.
- **I2, explicit denominators.** The tiles show:
  - functional requirements (with all/non-functional counts and a definition);
  - acceptance criteria with passing tests (`criteria_with_passing_evidence / criteria`, plus a breakdown by status).
- **I3, versions.**
  - Tests and mutation show the code version and the content-based currency ("code v8, still valid for v9" or "stale"), using `tools/evidence.py`.
  - Deployment shows its actual outcome ("Image built; the application failed to start") and the code version it was checked on. Before, it showed "Not verified".
- **I4, showcases.** They are removed from the project payload and served by a new `GET /api/showcases`. In the UI they sit in a collapsed "Wingman showcase runs · other demo projects, not evidence for this project" block, loaded only on request.
- **I5, links.** Every tile is a button to its evidence screen (Verification, Tests, Deployment, Maintenance, Changes, or the check list). Change items open Change Studio.

### J. Activity & Budget (`outcomes.py`, `OperationsInspector.tsx`, `ActivityView.tsx`, `BudgetPanel.tsx`)
- **J1, completion vs result.**
  - The job runner adds `result` to the operation event for deployment validation and repair, test runs, mutation and preflight. The result is read only from the artefact version written by that operation.
  - The UI shows "Run: completed · Result: Image built; the application failed to start" with an amber icon, never a green success.
  - Older events get a result derived from the history summary of the version they wrote (`derived: true`), or no result at all.
- **J2.** The existing grouped operation timeline is kept, with expandable calls and tools. It now also shows the result line and an "Open" link. No reasoning is recorded and no tool events are invented.
- **J3, scoped labels.**
  - Activity: "AI requests (this project)", "Project spend · as reported per request", "Tokens (this project)".
  - Budget panel: "API key limit (daily, all projects)" for the provider, separate from "Wingman limits for this project", with a scope line per limit. The panel also shows cache hits and failed requests.
- **J4, cache.** "Clear cache…" opens an alert dialog (the existing `Modal`) showing:
  - how many entries per agent/task and per model;
  - the age of the entries;
  - that artefacts stay unchanged;
  - that later steps may make new, paid AI calls;
  - that answers can differ.

  Nothing is removed without confirmation. The new `GET /llm-cache` endpoint returns counts only: no prompts, no content.

### K. Assistant and status
- **Screen questions** (`assistantSuggestions`), only where there is evidence to explain:
  - Tests: "Explain the failing tests" (only when failed) and "What is not verified yet?";
  - Deployment: "Why did the deployment fail?" (only when failed) and "How do I run it?";
  - Blueprint and Verification: one question each.

  They only ask the agents to explain; they never duplicate a screen's own buttons. They are hidden while agents work, and nothing generic appears on the Overview.
- **Next action:** `fallback_offer` leads to the decision in Activity & budget.

## Tests
- **Backend:**
  - `tests/test_fallback.py`: 17 tests (scenario 19, including end to end through the job runner and the API);
  - `tests/test_observability.py`: 5 tests (scenarios 17, 18, 20 and derived results).

  The relevant suites (router, reliability, insights, API, verification, config, e2e_http): **60 passed**.
- **Frontend:**
  - `src/lib/outcomes.test.ts`: 2 tests;
  - 2 new presentation tests;
  - `npm test`: **103/103 passed**.

  `tsc` is clean for these files. The one remaining error is in `VerificationView.tsx:366` (the `blocked` criterion status), which belongs to the testing workstream.
- **Browser:** `frontend/scripts/evidence-activity-check.mjs` runs on a mock server with a copy of the Sports Booking Manager: **39/39 checks**.
  - Covered: Evidence and Activity at 1440, 1280 and 900 px; axe in light and dark for Evidence, Activity, the cache dialog and the fallback offer; no horizontal scroll; the tile → Deployment navigation; the cache dialog cancel; the one-time permission; the next action.
  - The fallback configuration and the offer are injected by request interception, because mock mode never configures a fallback. The backend behind them is covered by `test_fallback.py`.

## Limitations
- The fallback was never exercised against a real Gemini or DeepSeek endpoint (no authorisation for live calls). Capabilities are declared in the config, not discovered.
- The input-token estimate is chars/4, which is conservative but approximate.
- "Ask" mode does not re-run the step automatically: the developer runs it again from its screen, and the permission covers exactly one operation.
- Operation results exist for deployment, tests, mutation and preflight only. Other operations show completion only.
- Results derived for older events are coarse ("Deployment not verified"): the exact failed check of a past run was not kept per operation.
- K3, contradictory states on screens owned by other workstreams (Tests running vs stale results; Deployment "Not verified yet" after a failed run): not changed here, see the final report.
