# Engineering intelligence: status

What exists after this work, where it lives, and what it does not do. Plan and audit: `ENGINEERING_INTELLIGENCE_PLAN.md`;
evidence: `ENGINEERING_INTELLIGENCE_VALIDATION.md`.

## A. Testing and root-cause diagnosis

- **Preflight**, `tools/preflight.py`: imports vs `requirements.txt` vs a probe of the sandbox image. The probe uses `importlib.metadata` inside the image, with no network. Unknown mappings are reported, never guessed.
- **Project test environment**: built FROM the sandbox image with exactly the validated declared requirements. The build needs approval; tests run with `--network none`.
- **Root-cause grouping**, `tools/failures.py`:
  - categories environment / infrastructure / application / assertion / test quality / unclear;
  - normalised signatures;
  - one application defect is one group across setup and test bodies;
  - assertions are never merged;
  - a run stopped by the time limit or the sandbox is its own cause (`run:timeout`, `run:killed`).
- **Requirement states**: verified, failing, blocked, not run, unverified, stale. They are the same in Tests, Verification, Blueprint and change verification.
- **Diagnosis**: environment and setup causes are explained without AI. The Tester only receives tests that ran. The same causes on the same code version are not diagnosed twice.
- **UI**: `TestsView.tsx` and `lib/testing.ts`.

## B. Change intelligence

- **Intent detection** (`tools/change_intent.py`) and direct code edits with file existence checks, real diffs, sha/version conflicts and honest completion (`changes.py`, `lib/changeflow.ts`).
- **Requirement, design and code-driven plans** with snapshots and restore (existing, extended). Scenarios 4, 5 and 10 are covered by `tests/test_integration_scenarios.py`.
- **Fixed in this round:** parametrised tests (`test_x[None]`) were never matched to their trace node, so the Blueprint showed them as "no run includes this test". Variants are now aggregated per node (`insights.blueprint_of`).

## C. Agent tools

- **Registry** (`tools/registry.py`): 11 read-only tools. They wrap existing services: code writer reads, AST symbols, failure analysis, requirement states, design elements, design rules, trace impact, design/code drift, preflight.
- **Least privilege**:

  | Agent | Tools |
  |---|---|
  | Tester | test_failures, failure_group, read_file, list_files, symbols, requirement, design_element, preflight |
  | Developer | read_file, list_files, symbols, design_element, requirement, drift |
  | Architect | validate_design, design_element, requirement, trace_impact |

  No agent has a write, shell or network tool.
- **Selection by the model** (`Agent.investigate`, `agents/base.py`):
  - The model returns `{tool, args_json}`. The JSON schema only admits the agent's tools and `done`.
  - Arguments are validated against the tool's Pydantic model. Invalid or unpermitted calls are refused and shown to the agent as the observation.
  - Limits: steps per investigation (Tester 4, Developer and Architect 2), calls per tool, result size.
- **Used by**:
  - Tester: failure diagnosis, bug analysis, repair rounds;
  - Developer: AI code edits and change diffs;
  - Architect: targeted design fixes.
- **Observability**: every call is an Activity event with `selected_by`, `status` and the arguments. Activity marks calls as "chosen by the agent" and shows refused ones. No reasoning is recorded.
- **Provider**: selection uses JSON-schema output, which the configured providers already support. Native tool calling is not assumed.
- **Mock provider**: answers `done` at once, so no tool call is ever invented.
- **MCP: not added.** The agents run inside the backend; an MCP server would add a dependency (`mcp` is not installed) and a security boundary without adding model-selected tool use inside Wingman. The registry is MCP-shaped (name, description, JSON schema), so a read-only MCP adapter would be thin if interoperability becomes a goal.

## D. Reliability

- **Classified failures** (`wingman/failures.py`):

  | Category | Retry helps? |
  |---|---|
  | budget (Wingman's limit) | no |
  | quota (the provider's spending limit, with reset time) | no |
  | auth | no |
  | configuration | no |
  | provider unavailable | yes |
  | invalid model output | yes |
  | sandbox | no |
  | interrupted | yes |
  | internal | no |

  Each category has a plain title and a recovery. Chat errors use this text instead of "Something went wrong".
- **Persistence**: `meta.last_failure` is written by the job runner and cleared when the same step succeeds. Restart recovery records `interrupted`.
- **Continuation without paying twice**: AI calls that completed before a failure are reused from the per-project cache on the next run. Tested: after a budget stop the retry reused both completed calls.
- **Unchanged and confirmed**: no model switch on a spending limit, bounded transient retries with Retry-After, no duplicate jobs (`BusyError`).
- **UI**: the Overview's next action shows the classified failure and the screen that resolves it. The Code view shows the recovery after a failed or interrupted generation.

## Not done or not verified

- Real-model tool use was validated afterwards (15 DeepSeek requests, `REAL_AGENT_TOOL_VALIDATION.md`); the registry fixes made after that run are verified with mocks only.
- There is no "run tests" tool for agents: test runs stay orchestrated (the Tester sees their results through `test_failures`).
- `last_failure` is shown in the Overview and in the Code view; the other phase screens still show only their phase note.
- Optional local fallback (Ollama) exists as a provider and is used only if configured in an agent's chain; there is no automatic switch.
