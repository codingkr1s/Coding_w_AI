# Wingman

**A multi-agent software engineering environment.** Code generation is the body of the bird; requirements, design,
testing, deployment and maintenance are the wings. Wingman builds the wings: a team of LLM agents takes a vague app
idea through clarifying questions, testable requirements, a UML design and (next milestones) code, tests and
deployment, while keeping every artefact traceable and in sync. The developer approves every step.

Course project for *Coding with AI*, University of St.Gallen, HS 2026.

## Status

| Phase | What Wingman does | Status |
|---|---|---|
| P1 Requirements | Analyst asks clarifying questions instead of guessing, then drafts atomic requirements with Given/When/Then criteria and provenance (which answer each one came from). Edit inline or by chat; approve to continue. | ✅ |
| P2 Design | Architect produces **one design model** (use cases, classes, sequences, components, deployment, design decisions). All UML diagrams are rendered from it with PlantUML. Ask "why?" or for alternatives in the chat. | ✅ |
| P3 Refinement | Change requests in the chat update the model, so every diagram changes consistently. The Design Reviewer runs rule checks (coverage, dangling references, sequence-vs-class consistency, naming) plus an LLM review; blocking errors go back to the Architect automatically. | ✅ |
| P4 Code | Developer agent implements the approved design layer by layer; AST conformance check against the design, trace tags, guarded writer, code viewer and editor. | implemented, mock-tested |
| P5 Tests | Tester derives requirement-tagged pytest tests, runs them in a Docker sandbox, diagnoses failures, proposes a diff, re-runs after you apply it. | implemented, mock-tested; sandbox needs Docker |
| P6 Deployment | DevOps plan -> Dockerfile, Compose, scripts; static checks; real build + health probe when Docker runs. | implemented; container check unverified here |
| P7 Maintenance | Change request with impact preview, AST drift detection, reconcile design<->code in either direction, change history. | implemented (structural drift only) |

Cross-cutting: clickable traceability (requirement ↔ use case ↔ class/method ↔ sequence ↔ component ↔ decision),
artefact version history, live agent activity, LLM call log with cost, and per-agent model fallback chains.

## Quick start

Requirements: Python 3.11+, Node 20+, Docker (for the local PlantUML server; without it diagrams use plantuml.com).

```bash
cp .env.example .env        # add an API key (or skip and use --mock)
./start.sh --mock           # try the whole workflow without any API key
./start.sh                  # real agents; open http://localhost:8000
./start.sh --dev            # hot reload for development (UI on http://localhost:5173)
```

Run the tests:

```bash
cd backend && .venv/bin/python -m pytest      # PlantUML tests skip if the server is down, live Gemini tests skip by default
cd frontend && npm run typecheck
```

### P4-P7 quick tour

`docs/DEMO.md` (demo script), `docs/GRADING.md` (C1-C7 evidence and what is verified), `showcases/` (three scenarios +
`scripts/run_showcase.py`). Windows: `.\start.ps1`. Tests need Docker for the sandbox
(`docker build -t wingman-sandbox:1 infra/sandbox`), or the explicit opt-in `WINGMAN_ALLOW_UNSANDBOXED=1`.

### Using Google Gemini

`config/models.toml` ships with **Gemini as the only provider** (`gemini:gemini-2.5-flash` for every agent, no fallbacks).
Copy `.env.example` to `.env`, set `GEMINI_API_KEY=...`, and start Wingman; leave `WINGMAN_LLM` empty (real calls).
`.env` is read from the repository root whatever the working directory; a variable already set in your shell wins over `.env`.

1. Create a key in [Google AI Studio](https://aistudio.google.com/apikey) and add `GEMINI_API_KEY=...` to your local
   `.env` (git-ignored; never paste the key into chat, commits or command lines).
2. Select Gemini per agent in [`config/models.toml`](config/models.toml) with `gemini:<model-id>`, for example
   `chain = ["gemini:gemini-3.5-flash-lite", "anthropic:claude-opus-5-5"]`. Nothing uses Gemini until you do this.
   The file has commented examples for "some agents" and "all agents".
3. Optional real-API smoke test (uses a little quota, skipped by default):
   `cd backend && WINGMAN_LIVE_TESTS=1 python -m pytest tests/test_gemini_live.py -m gemini_live -v -s`
   (`GEMINI_SMOKE_MODEL=<id>` overrides the model).

## Architecture

```mermaid
flowchart LR
    Dev([Developer]) <--> UI[Web UI<br/>React]
    UI <-->|REST + SSE| API[FastAPI]
    API --> Orch[Orchestrator<br/>phase gates]
    Orch --> Coord[Coordinator]
    Orch --> Analyst[Requirements<br/>Analyst]
    Orch --> Architect[Software<br/>Architect]
    Orch --> Reviewer[Design<br/>Reviewer]
    Reviewer -. findings .-> Architect
    Analyst & Architect & Reviewer & Coord --> Router[LLM router<br/>fallback chains]
    Router --> Claude[(Claude)] & Gemini[(Gemini)] & OR[(OpenRouter)] & Ollama[(Ollama)] & Mock[(Mock)]
    Analyst & Architect & Reviewer <--> Store[(Artefact store<br/>versioned files)]
    Orch --> Tools[Deterministic tools<br/>PlantUML · design rules · trace graph]
    Tools <--> Store
```

- **Agents** each own one artefact and one job: the *Coordinator* routes free-form developer messages, the
  *Requirements Analyst* clarifies and writes requirements, the *Software Architect* designs and explains, the
  *Design Reviewer* critiques. Prompts live in [`backend/wingman/agents/prompts/`](backend/wingman/agents/prompts).
- **Communication** is a blackboard: agents never call each other, they read and write artefacts in the store. The
  orchestrator decides who acts next using a phase state machine (`locked → active → review → approved → stale`) and
  the Coordinator's routing. Agent-to-agent feedback (Reviewer → Architect) goes through the orchestrator.
- **Deterministic tools do what must be reliable**: PlantUML rendering, rule-based design checks, the trace graph and
  structural diffs are plain code that the agents and the orchestrator call. LLMs do what needs judgement.
- **Structured output**: every artefact is a Pydantic model. The router asks for JSON that matches the schema, validates
  it, and sends validation errors back to the model for a repair attempt before falling back to the next model.
- **LLMs**: configured per agent in [`config/models.toml`](config/models.toml) as fallback chains, e.g.
  `["anthropic:claude-opus-5-5", "ollama:qwen2.5-coder:14b"]` (providers: anthropic, gemini, openrouter, ollama, mock). The Architect runs at high reasoning effort, the
  Coordinator at low. Claude calls opt into server-side refusal fallback; any provider failure moves on to the next
  model, so the demo never depends on a single API key.
- **Storage and sync**: each generated project is a plain folder (`workspace/<project>/`) with JSON artefacts,
  rendered `requirements.md`, PlantUML sources and SVGs. Every change is a new version with author and reason
  (`.wingman/history`). Approving marks downstream phases; changing an approved upstream artefact marks downstream
  artefacts *stale*, and re-approving propagates the change.

More detail, including design decisions and known limitations: [docs/architecture.md](docs/architecture.md).

## Repository layout

```
backend/wingman/
  agents/          Coordinator, Analyst, Architect, Reviewer + prompts/
  llm/             router, providers (anthropic, gemini, openrouter, ollama, mock), schema handling, fixtures/
  models/          Pydantic artefact schemas
  store/           project store (files, versions, logs) and event bus
  tools/           PlantUML client, UML renderer, design rules, trace graph, diffs
  orchestrator.py  phase gates and agent hand-offs
  api.py           REST + Server-Sent Events
frontend/src/      React UI (phase rail, artefact views, chat, trace drawer)
config/models.toml per-agent model chains
infra/             PlantUML server (docker compose)
docs/              architecture, development log
workspace/         generated projects (showcases)
```
