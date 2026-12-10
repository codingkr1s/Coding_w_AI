# Agent architecture and tool use (criterion C4)

**Claim.** Wingman consists of *specialised LLM agents with bounded tool-use autonomy, coordinated by a deterministic
workflow through versioned artefacts.* This page states what is implemented, shows recorded runs, and says what is not
true: agents do not call each other, there is no dynamic planning, and MCP is not used.

Source paths are relative to the repository root. Verified against the code on 9 Dec 2026.

## 1. The seven agents

All agents subclass `Agent` in `backend/wingman/agents/base.py` and have their own prompt in
`backend/wingman/agents/prompts/` and their own structured output (Pydantic models in `backend/wingman/models/`).

| Agent | Class (file) | Config key | Decides | Structured output |
|---|---|---|---|---|
| Coordinator | `Coordinator` (`agents/coordinator.py`) | `coordinator` | Which agent a chat message goes to, and whether it is a question, a change or an approval | `RouteDecision` |
| Requirements Analyst | `RequirementsAnalyst` (`agents/analyst.py`) | `analyst` | Which clarifying questions to ask; how to turn answers into atomic requirements; how to revise on request | Questions, requirements document |
| Software Architect | `Architect` (`agents/architect.py`) | `architect` | The class, use-case, sequence and component structure; how to revise on review findings or change requests | Design model |
| Design Reviewer | `DesignReviewer` (`agents/reviewer.py`) | `reviewer` | Semantic review of the design (hybrid: deterministic rules run first, the LLM adds judgement) | Findings |
| Developer | `Developer` (`agents/developer.py`) | `engineer` | Implementation of the approved design, layer by layer; code fixes and edits. Key is `engineer` because `developer` denotes the human in chat. | Source files, diffs |
| Tester | `Tester` (`agents/tester.py`) | `tester` | Which tests cover which requirement; diagnosis of failures (code defect, test defect, environment, design inconsistency) | Tests, diagnoses, repair proposals |
| DevOps | `DevOps` (`agents/devops.py`) | `devops` | The start-up plan: entry point, port, health path, environment variables, data directory | `DeploymentSpec` |

Not agents, deliberately deterministic: the phase state machine, design rules, AST drift comparison, impact analysis,
sandbox runner, mutation runner, and the rendering of Dockerfile and Compose files from the `DeploymentSpec`.

## 2. Communication: blackboard, orchestrator-mediated

- Agents **never call each other** and **never read or write the `ProjectStore` themselves**. The Orchestrator
  (`orchestrator.py`, `lifecycle.py`, `changes.py`) reads artefacts, passes them to an agent as arguments, validates
  the answer and writes the new version.
- Hand-offs are artefacts: requirements → design → review findings → code → tests → deployment spec. Example of
  feedback: the Reviewer's blocking findings go back to the Architect through the Orchestrator's critic loop
  (`_review` in `orchestrator.py`, `AUTO_FIX_ROUNDS = 2`).
- The phase state machine (`locked → active → review → approved → stale`) and the approval gates are plain Python.
  Approvals can be overridden by the developer with a recorded reason.
- The **LLM router** (`llm/router.py`) is the single path to a model: it asks for JSON that matches the artefact schema,
  validates it with Pydantic, sends validation errors back for a repair attempt, caches answers and enforces call,
  token and cost budgets (`[budget]` in `config/models.toml`). A fallback chain per agent is supported; the shipped
  configuration has one entry per agent (see section 5).
- The **ProjectStore** (`store/project_store.py`) writes every artefact as a new version with author and reason;
  approving marks downstream artefacts, changing an approved upstream artefact marks them stale.

## 3. Real autonomy: model-chosen, read-only tools

Three agents may gather evidence before they answer. `Agent.investigate` (`agents/base.py`) runs a bounded loop: at each
step the model returns a `ToolChoice` (`tool`, `args_json`) or `done`. The `tool` field is a `Literal` limited to the
agent's permitted tools (`choice_model` in `tools/registry.py`), so the model cannot name a tool outside its
permissions. Each call runs read-only in its own thread with a timeout, its output is truncated, every call is logged as a
`tool` event, and the loop ends at `done` or after a small step limit.

Permissions (`PERMISSIONS` in `tools/registry.py`; "least privilege: no agent has a write, shell or network tool"):

| Agent | Tools it may choose |
|---|---|
| Architect | `validate_design`, `design_element`, `requirement`, `trace_impact` |
| Developer (`engineer`) | `read_file`, `list_files`, `symbols`, `design_element`, `requirement`, `drift` |
| Tester | `test_failures`, `failure_group`, `read_file`, `list_files`, `symbols`, `requirement`, `design_element`, `preflight` |
| Coordinator, Analyst, Reviewer, DevOps | none |

Why bounded: unrestricted tool use would make runs irreproducible and put generated code and the developer's files at
risk. The design choice trades autonomy for auditability: every step is a recorded event, nothing is written without
the developer's approval, and an unlucky model choice costs at most a few read-only calls.

### Recorded example (real model, `docs/validation/agent-tools-2026-11-23.json`, RECORDED)

Validation harness `scripts/validate_agent_tools.py`, model `openrouter:deepseek/deepseek-v4.1-flash-1017`, a copy of an
earlier "Library management" project, 12 LLM requests, 0.00219 USD, no retries. `selected_by` is `model` for every call;
neither the harness nor the Orchestrator picked a tool.

| Agent | Goal given | Tools the model chose, in order | What it concluded |
|---|---|---|---|
| Architect | Is the design structurally consistent; which classes and requirements are involved in borrowing a copy | `validate_design` → `trace_impact {"ref": "class:Loan"}` → `design_element {"name": "UC-2"}` | Consistent "at the level that tool checks", structure only; it named the classes linked to `Loan`. The third call was a guess (UC-2 is "Log out"); trace results now carry names (documented in `docs/REAL_AGENT_TOOL_VALIDATION.md`). |
| Developer | Does the borrowing validation match the design | `list_files` → `read_file services.py` → `symbols services.py` | "The evidence is insufficient": the file output was truncated before `borrow_copy`. That led to symbol-level `read_file`. |
| Tester | Why did the test run fail | `test_failures` → `failure_group {"key": "assertion:…test_verify_password_against_hash"}` → `read_file services.py` | Two causes: an environment error (`jinja2` not installed) behind 55 of 56 failing tests, and one real assertion failure that it traced to `hash_password` writing five `$`-parts while `verify_password` expects four. |

### Tool use in the three showcases (RECORDED: `showcases/*/project/.wingman/events.jsonl`, `type: "tool"`)

| Showcase | Tool events | Chosen by the model | By agent |
|---|---|---|---|
| Tic-Tac-Toe | 57 | 30 | Tester 22, Developer 6, Architect 2 |
| Battleships | 133 | 86 | Tester 54, Developer 26, Architect 6 |
| BlockWorld 2D | 192 | 118 | Developer 68, Tester 44, Architect 6 |

The remaining events are tool calls by the Orchestrator itself (dependency preflight, smoke start, container build,
mutation runs).

## 4. Where a critic can push back, and the answer

| Objection | Honest answer |
|---|---|
| "It is a fixed sequence of prompts." | The sequence of phases is fixed and deliberately so. Agents differ in role, prompt, schema, tool permissions and model effort; the Coordinator's routing, the Architect/Reviewer critic loop, tool selection and the Tester's diagnosis (which classifies the cause and proposes a diff) are LLM decisions. Which agent runs after a message is decided by the Coordinator and the state machine, not by a hard-coded script alone. |
| "Agents do not talk to each other." | Correct; this is a design decision (reproducibility, audit trail). Feedback travels as artefacts through the Orchestrator. |
| "All agents use the same model." | True for the showcases (one university-approved model); only `effort` differs per agent (`config/models.toml`). Per-agent model chains and an opt-in fallback model are implemented but not configured. |
| "No MCP, no native function calling." | True. The tool descriptions are MCP-shaped (`tools/registry.py` docstring), the loop is a schema-constrained JSON action loop through the router. |
| "Is tool use real, or do the agents just read what you hand them?" | Both exist. Context is handed over by the Orchestrator; in addition, the three agents above choose tools themselves (recorded above). |

## 5. Models and failure handling (`config/models.toml`)

- Default chain for every agent: `openrouter:deepseek/deepseek-v4.1-flash-1017` (university-approved), one entry,
  `effort` per agent: coordinator low, analyst medium, architect high, reviewer medium, engineer high, tester medium,
  devops low.
- Providers implemented: OpenRouter, Anthropic, Gemini, Ollama, mock (`backend/wingman/llm/`). An entry whose provider
  has no key is skipped; a failing call moves on to the next entry of the chain. **With the shipped single-entry chain
  there is nothing to move on to**, so a key, budget or provider outage stops the run (safely: the budget guard
  stops before the call). An optional fallback model (commented `[fallback]` block) needs a per-project opt-in (disabled /
  ask before switching / automatic).
- Cost control: `max_calls_per_operation = 40`, `max_calls_per_project = 150`, `max_tokens_per_project = 4000000`,
  `max_usd_per_project = 3.0`, checked before every request, retries included.
