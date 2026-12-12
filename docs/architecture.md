# Wingman architecture

## Agents and artefact flow

```mermaid
flowchart TB
    subgraph P1[P1 Requirements]
        D[/Developer's idea/] --> A1[Analyst: clarify]
        A1 -->|questions| Dev1([Developer answers])
        Dev1 --> A1
        A1 --> A2[Analyst: draft]
        A2 --> R[(requirements.json)]
    end
    subgraph P23[P2/P3 Design and refinement]
        R -->|approved| Ar[Architect: design]
        Ar --> M[(design/model.json)]
        M --> Rules[Design rules<br/>deterministic]
        M --> Rev[Reviewer: LLM review]
        Rules & Rev --> F[(review.json)]
        F -->|errors| Ar
        M --> PU[PlantUML renderer] --> V[[use case · class · sequence ·<br/>component · deployment views]]
    end
    R & M --> T[Trace graph]
    Dev2([Developer chat]) --> C[Coordinator] -->|question / change / approve| A2 & Ar
```

| Agent (config key) | Owns | LLM calls | Effort |
|---|---|---|---|
| Coordinator (`coordinator`) | message routing | `coordinator.route` | low |
| Requirements Analyst (`analyst`) | clarifications, requirements | `clarify`, `draft`, `revise`, `answer` | medium |
| Software Architect (`architect`) | design model | `design`, `revise`, `explain` | high |
| Design Reviewer (`reviewer`) | review report | `review` (after deterministic rules) | medium |
| Developer (`engineer`) | source code, code diffs | `write_layer`, `write_entrypoint`, `revise`, `edit` | high |
| Tester (`tester`) | tests, failure diagnoses, repair proposals | `write_tests`, `write_tests_for`, `improve_tests`, `diagnose` | medium |
| DevOps (`devops`) | `DeploymentSpec` | `plan`, `explain_runtime` | low |

All agents use the same model chain (`config/models.toml`); only the effort differs. The diagram above covers P1 to P3; P4 to P7 follow below.

The phase state machine:

```mermaid
stateDiagram-v2
    [*] --> locked
    locked --> active: upstream approved
    active --> review: artefact produced
    review --> approved: developer approves
    review --> review: developer edits / requests change
    approved --> stale: upstream artefact changed
    stale --> review: change propagated
    approved --> review: artefact changed after approval
```

How a requirement change reaches the design (P7, first step):

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant O as Orchestrator
    participant S as Artefact store
    participant Ar as Architect
    participant Rv as Reviewer
    Dev->>O: edit REQ-4 (requirements already approved)
    O->>S: save requirements v3 (author: developer)
    O-->>Dev: design marked stale
    Dev->>O: approve requirements
    O->>S: diff v3 against the version the design was built from
    O->>Ar: revise design for the diff
    Ar-->>O: design v4 + change summary
    O->>S: save design, re-render all diagrams
    O->>Rv: review
    Rv-->>O: findings (errors go back to the Architect once)
    O-->>Dev: changes + review in the chat; design ready for review
```

## Key design decisions

1. **One design model, many views.** The Architect never writes diagram syntax. It produces a structured model, and
   deterministic code renders the PlantUML views. Diagrams cannot contradict each other, their syntax is always valid,
   and every element carries a stable id for tracing. Trade-off: the model limits what can be drawn (no free-form
   activity diagrams yet).
2. **Blackboard instead of agent-to-agent chat.** Agents exchange artefacts, not messages. Every hand-off is
   inspectable (it is a file version with author and reason), and the developer can step in at any gate.
3. **Rules before LLM review.** Coverage, dangling references and sequence-vs-class consistency are checked in code;
   the LLM reviewer is told what the rules found and looks only for problems that need judgement.
4. **Validate and repair structured output.** Schema-constrained output where the provider supports it, Pydantic
   validation always, one repair round with the validation errors, then the next model in the chain.
5. **Human in the loop by default.** Automatic fixing only happens for reviewer errors on agent-made designs. When a
   developer-requested change breaks coverage, Wingman reports it instead of undoing the developer's change.
6. **Stable ids and provenance.** Requirement ids are never reused (checked against the full history); each
   requirement records which clarifying answer or edit it came from.

## P4-P7: code, tests, deployment, maintenance

```mermaid
flowchart LR
    D[(design/model.json<br/>approved)] --> E[Developer<br/>agent key: engineer]
    E -->|files + deviations| W[Guarded writer<br/>app/ only, hashes]
    W --> M[(code/manifest.json)]
    M --> T[Tester] -->|pytest files| W
    W --> S[Sandbox runner<br/>Docker, no network] --> R[(tests/report.json)]
    R -->|failures| X[Tester: diagnose<br/>read-only tools] --> P[(proposal.json<br/>diff, not applied)]
    P -->|developer applies| W
    M --> O[DevOps: start-up plan] --> F[Dockerfile, compose, scripts]
    M & D --> A[AST drift scan] --> Dr[(maintenance/drift.json)]
    Dr -->|code to design| D
    Dr -->|design to code| E
```

- **Layered generation.** `tools/codegen.py` plans one module per layer (models, repositories, adapters, services,
  controllers) so generated modules cannot import each other cyclically; each LLM call gets the contract of its classes
  (signatures, requirement ids, relevant sequences). The Developer then writes the entry point, `requirements.txt` and README.
- **Conformance gate.** After generation `compare_design_code` checks classes, methods, parameter names/types, bases and enum
  values against the design. One repair round; what remains is stored as deviations. Blocking deviations stop code approval unless
  the developer gives an override reason, which is written to the change history.
- **Provenance.** `code/manifest.json` records per file: layer, design elements, requirement ids, author agent, generation and
  sha256. Docstring tags `[wingman: class:X REQ-n]` are for readers; the trace graph is built from the manifest and the AST, plus
  `@pytest.mark.requirement("REQ-n")` on tests (`tools/codetrace.py`).
- **Guarded writer** (`tools/codewriter.py`). Writes only below `<project>/app/`; rejects absolute paths, `..`, drive letters,
  `.wingman`/`.git`, symlinks, oversize files; a file whose hash differs from the manifest (hand edit) is a *conflict* and is
  not written unless the developer explicitly chooses overwrite after seeing the diff.
- **Sandbox** (`tools/sandbox.py`). Tests run in a throw-away copy inside `wingman-sandbox:1` with `--network none`,
  `--cap-drop ALL`, `no-new-privileges`, read-only root, tmpfs, 512 MB, 1 CPU, 128 pids, uid 65534, 120 s timeout; only the copy is
  mounted. No Docker -> the run is reported `unavailable` and the phase `blocked`. The only other runner needs
  `WINGMAN_ALLOW_UNSANDBOXED=1` and every report is labelled `local-unsandboxed`.
- **Repair loop.** Tester diagnosis classifies code defect / test defect / environment / design inconsistency, may read
  files through bounded read-only tools (max 4 calls, logged), and returns a *proposal* (diff). Nothing is written until the developer
  applies it; the tests then re-run automatically. At most 3 attempts.
- **Deployment.** The DevOps agent returns a `DeploymentSpec` (entry point, port, health path, env vars, data dir); the
  Dockerfile (non-root user, healthcheck), Compose file, `.env.example`, `run.sh`, `run.ps1` are rendered deterministically.
  Static checks always run; "Build and start" runs a real `docker build` plus health probe (with resource limits) and only then sets `verified`.
- **Maintenance.** Drift scan = structural AST comparison + hash comparison (`file_edited`). Reconciliation: design from code
  (deterministic update of the design model, new elements get no requirement links so the Reviewer flags them), code from design
  (Developer proposal with diff), or defer. Every change appends to `.wingman/changes.jsonl` with before/after id sets.
  Extra supporting classes present at generation time (DTOs, errors) are stored as `known_extras` and do not count as drift.
- **Phase states.** `locked, active, review, approved, stale, failed, blocked`. A job in flight is persisted in `wingman.json`;
  after a restart `recover_interrupted()` marks it failed instead of leaving a misleading *active*.
- **Security boundary.** Agents have no shell; path inputs from the API and the LLM go through the writer; subprocesses are
  started without a shell; project ids and diagram names are regex-checked; the LLM never receives API keys. Known gaps: the HTTP API
  has no authentication (bind to localhost only); prompt injection through project content is not filtered; PlantUML fallback to
  plantuml.com sends the diagram source out (disable with `PLANTUML_PUBLIC_FALLBACK=0`).
- **Agent naming.** The chat uses the key `developer` for the human, so the Developer agent's key is `engineer` (configure it as
  `[agents.engineer]`).

## Gemini provider (optional, not used by the showcases)

`llm/gemini_provider.py` implements the same `Provider` protocol as the other adapters, so it is selected with
`gemini:<model-id>` in `config/models.toml` and needs `GEMINI_API_KEY`. It uses the `google-genai` SDK
(`client.aio.models.generate_content`) and adds no new pipeline: retries, repair and fallback stay in the router.

- **Structured output.** The router's `strict_schema()` output (refs inlined, objects closed, all properties
  required, validation-only keywords such as `minItems` removed) is sent as `response_json_schema` with
  `response_mime_type="application/json"`. A test asserts that all seven Wingman schemas, including `DesignModel`
  and `DesignRevision`, use only keywords Gemini documents as supported. The reply is still validated by the Pydantic
  model in the router; Gemini's enforcement is never trusted as validation.
- **Degradation.** If Gemini answers 400 to the schema (for example "too many states" for a large schema) the provider
  retries once with JSON mode and the schema in the prompt, the same fallback the Anthropic adapter uses. If it
  rejects the thinking level it retries without it. A 400 that means "API key not valid" is not retried.
- **Errors.** 429 and 408 and 5xx and network errors are `retryable` (the router backs off); auth, unknown model and
  bad requests are not, and the router moves to the next model in the chain. Blocked prompts or answers
  (`SAFETY`, `PROHIBITED_CONTENT`, ...) raise `RefusalError`; `MAX_TOKENS` is returned as `stop_reason="max_tokens"`
  so the router doubles the budget; an empty reply is a retryable error.
- **Effort.** `effort` maps to Gemini's thinking level (low/medium/high) for Gemini 3 and later. Models before 3 keep
  their default thinking budget. Thinking tokens count against `max_output_tokens` and are billed as output.
- **Usage and cost.** Tokens come from `usage_metadata` (prompt; candidates plus thinking). Prices live in
  `llm/pricing.py` (`GEMINI_PRICES`, paid tier, checked 2026-11-05, some change on 2026-12-01/2027-01-01). For a model
  without a listed price the cost is reported as unknown (`cost_known: false` on the LLM event) and contributes $0 to
  the meter instead of a guess. Cached-token discounts and the free tier are not modelled, so the meter can
  overestimate.

## Change management, verification, cost control

One authoritative model, versioned artefacts, explicit dependencies, controlled changes. The new parts are mixins of
the same `Orchestrator`, so they share its job runner, event bus, store and phase gates; none keeps its own copy of
project state.

```mermaid
flowchart LR
    Dev([Developer]) -->|request| Studio[Change Studio]
    Studio --> CP[(ChangePlan<br/>maintenance/changes/CH-n.json)]
    CP -->|requirement| Analyst
    CP -->|design| Architect
    CP -->|code drift| Drift[AST drift<br/>deterministic]
    CP -->|bug| Pytest[sandbox tests] --> Tester
    Analyst --> Architect
    Architect --> Rules[rule review<br/>deterministic]
    Rules --> Impact[trace-graph impact<br/>deterministic]
    Impact -->|approve| Write[versioned write<br/>requirements, design, diagrams]
    Write --> Developer[Developer: affected modules only]
    Developer -->|approve diff| Guard[guarded writer]
    Guard --> Verify[tests + drift]
    Verify --> CP
```

| Module | Role |
|---|---|
| `models/change.py` | `ChangePlan` with an explicit state machine (`ALLOWED`), impact items (confirmed / direct / inferred), code changes with the hash of the file they were computed against, snapshot, verification, timeline of agent and tool steps |
| `changes.py` (`ChangeMixin`) | analyse → approve → targeted code diff → approve → verify; optimistic version checks (`conflict`), partial-failure reporting, `restore`, bounded `repair` (2 rounds) |
| `verify.py`, `tools/verification.py`, `tools/mutation.py` | requirement-level evidence, architecture fitness F1–F10, bounded AST mutation testing in the sandbox |
| `insights.py` | read models: Living Blueprint (trace graph + status per node), version comparison, Evidence Lab |
| `llm/budget.py` | budget limits checked before every request (retries included), per-project result cache |

**Agent collaboration on a change.** Only the agents a change needs run: a requirement change uses the Analyst and the
Architect (2 calls), the review of the proposal is rule-based, impact is computed from the trace graph, the Developer
rewrites only the modules of the affected classes and sees only their requirements, the Tester writes tests only for
new requirements. A code/design reconciliation needs no AI. A bug report runs the tests first (no AI) and only then the
Tester's bounded read-only tool loop. Every step is recorded on the plan (`steps`) and as `operation`/`tool`/`llm`
events with an operation id, which the Activity inspector groups.

**Human control.** Two separate approvals: the plan (requirements + design) and the code diff. Before writing, the
artefact versions and the hash of every file in the diff are checked again; anything changed since the review aborts
with `conflict` and nothing is written. A snapshot is taken before the first write; `restore` writes the earlier
versions back as new versions (history keeps everything) and removes files the change created.

**Structure vs. behaviour.** Drift and fitness checks compare names, signatures, bases and imports (AST). Behaviour is
only evidenced by tests that ran on the current code version; a test run, a mutation result or a deployment check made
on an older code version is shown as stale, never as current evidence.

**Cost control.** Limits per operation and per project (calls, tokens, USD) are checked before each provider request;
a reached limit stops the step with nothing applied and an explanation. Validated answers are cached per project,
keyed by agent, task, model chain, effort, prompt, messages and schema; identical requests cost nothing, an explicit
"try again without cached answers" bypasses the cache. The LLM review of a design runs only when the design actually
changed; the re-check after an automatic fix is rule-based.

## OpenRouter / DeepSeek (university model)

All agents use `openrouter:deepseek/deepseek-v4.1-flash-1017` with no fallback. `llm/openrouter_provider.py` follows the
OpenRouter documentation: native strict `json_schema` output on endpoints that support it (`provider.require_parameters`),
the schema also in the prompt, every reply validated against the Pydantic model by the router (at most 3 requests per
schema, the validation errors are fed back on a repair). Reasoning: Wingman's per-agent effort maps one step lower to
`reasoning.effort` with `exclude: true` (reasoning is billed as output; only the answer is used). Errors: a spending limit
(402, or 403 with a budget `limit_source`) raises `QuotaExhaustedError` → `ProviderQuotaError`: no retry, no other model,
the step stops with completed work kept; 408/429/5xx are retried at most twice, honouring `Retry-After` (capped at 30 s);
errors inside a 200 body are errors. Cost comes from OpenRouter's `usage.cost`; the key's daily budget is read from
`GET /key` (no inference) and shown in the budget panel. The key is only ever sent in the Authorization header.

## Agent tool use

The Architect, Developer and Tester may choose read-only tools within a small step budget (4 steps by default; `Agent.investigate` in
`agents/base.py`). At each step the model returns a `ToolChoice` (`tool`, `args_json`) or `done`; the `tool` field is a
`Literal` limited to the agent's permitted tools (`choice_model` in `tools/registry.py`), so the model cannot name a tool
outside its permissions. Each call runs read-only in its own thread with a timeout, its output is truncated and every call
is logged as a `tool` event. The permitted tools are listed in `PERMISSIONS` in `tools/registry.py`. No agent has a write,
shell or network tool. Wingman does not use MCP; the tool descriptions are MCP-shaped so an adapter could expose them later.

## Run & Preview

Run & Preview (`runtime.py`, `api_runtime.py`, `RunPreviewView.tsx`) starts the generated application in a Docker
container and makes no AI call. Generated applications are untrusted code, so:

- Containers run as non-root with `--cap-drop ALL`, `no-new-privileges`, 512 MB, 1 CPU and a pids limit. There is no bind
  mount (only a named data volume), no Docker socket and no environment from Wingman, so API keys stay in the backend.
- Command-line apps run with `--network none` and an argument array (`shlex.split`), never a shell string. Web apps
  publish their port on `127.0.0.1` only and are embedded from their own origin in a sandboxed iframe.
- `api_runtime.origin_guard` refuses state-changing `/api/` requests whose `Origin` is not Wingman itself.
- One session per project; web containers are removed on stop, crash, 30 min idle, 2 h lifetime and at startup (orphans).
- Known gaps: a web container can reach the internet outbound, Wingman has no user accounts (it binds to `127.0.0.1`),
  and image builds run `pip install` with network access. The behaviour is tested in `backend/tests/test_runtime.py`
  (needs Docker).

## Known limitations

- Gemini structured output was not verified against the real API for the showcases (they use OpenRouter/DeepSeek).
  Very large schemas may be rejected by Gemini and then run in prompted-JSON mode.
- Propagation from requirements runs through the design to the code (Change Studio); design changes that imply new requirements are
  flagged by the reviewer (dangling REQ id or uncovered behaviour) but not turned into requirements automatically.
- The Coordinator's routing is an LLM decision and can misroute ambiguous messages; the restated instruction is
  shown in the activity log so misroutes are visible.
- Semantic consistency (e.g. a sequence whose logic contradicts an acceptance criterion) depends on the LLM reviewer
  and is not guaranteed.
- Mock mode returns canned answers for a to-do app regardless of the input; it exists for UI work and tests.
