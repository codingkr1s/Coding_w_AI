# Wingman

**A multi-agent software engineering environment for everything around the code.** Wingman takes an app idea through
clarifying questions, testable requirements, a UML design, code, tests, deployment and maintenance. Seven LLM agents
do the judgement work; deterministic tools check the results; the developer approves every step. Every artefact is
versioned and traceable from requirement to UML element, code symbol and test.

Course project for *Coding with AI*, University of St. Gallen, WS 2026 (individual reports separate).

**Why more than code generation?** Code that compiles is the small part of a software project. Requirements drift,
designs go stale, tests encode wrong assumptions, and a change in one artefact silently breaks another. Wingman keeps
these artefacts in one versioned store, marks downstream artefacts stale when an upstream one changes, detects UML/code
drift with an AST comparison, and verifies every change before it counts as done. It is not a prompt-to-code pipeline:
nothing is written without the developer's approval, and deterministic checks run next to the AI reviews.

## What it does (P1 to P7)

| Phase | What happens | Agent | Deterministic part |
|---|---|---|---|
| P1 Requirements | Clarifying questions (max. 2 rounds), then atomic requirements with Given/When/Then criteria and provenance; edit inline or by chat; AI review rounds. | Analyst | Schema validation, requirement ids, rendered `requirements.md` |
| P2 Design | One structured design model (use cases, classes, sequences, components, deployment, decisions); all UML diagrams are rendered from it. | Architect | PlantUML rendering |
| P3 Refinement | Chat requests change the model, so all diagrams change together. Blocking review findings go back to the Architect (max. 2 automatic rounds). | Reviewer, Architect | Design rules (coverage, dangling references, sequence-vs-class, naming) |
| P4 Code | Layer-by-layer generation from the approved design, trace tags in the code, guarded writer, code viewer and editor. | Developer (`engineer`) | AST conformance check against the design, smoke start |
| P5 Tests | Requirement-tagged pytest tests, run in a Docker sandbox; failure diagnosis with a proposed diff that you apply or reject; mutation testing. | Tester | Sandbox runner, failure grouping, mutation runner |
| P6 Deployment | Structured `DeploymentSpec`; Dockerfile, Compose and scripts are rendered deterministically; real build, start and health check. | DevOps | Static checks, `docker build`, health probe |
| P7 Maintenance | Change Studio: impact analysis from the trace graph, plan approval, code-diff approval, snapshot and restore, verification; UML/code drift scan with reconciliation in both directions. | Analyst, Architect, Developer, Tester as needed | Drift (AST), impact, versioned verification |

The Coordinator is not a phase: it classifies free-form chat messages and routes them to the right agent.

## Architecture

```mermaid
flowchart LR
    Dev([Developer]) <--> UI[React UI]
    UI <-->|REST + SSE| API[FastAPI]
    API --> Orch[Orchestrator<br/>phase state machine, approval gates]
    Orch --> Agents[7 agents<br/>Coordinator, Analyst, Architect, Reviewer,<br/>Developer, Tester, DevOps]
    Agents --> Router[LLM router<br/>Pydantic validation, repair, cache, budget]
    Router --> LLM[(LLM provider)]
    Agents -. read-only tools .-> Tools
    Orch --> Tools[Deterministic tools<br/>design rules, AST drift, trace graph,<br/>sandbox, deploy checks, mutation]
    Orch <--> Store[(ProjectStore<br/>versioned artefacts)]
```

- **Orchestrator** (`backend/wingman/orchestrator.py`, `lifecycle.py`, `changes.py`): a phase state machine
  (`locked → active → review → approved → stale`) with approval gates. It decides which agent acts next and passes
  artefacts to agents as arguments. The workflow is deterministic; it is not planned dynamically by an LLM.
- **Agents never call each other and never touch the store.** Communication is by structured artefacts (Pydantic
  models): the Reviewer's findings reach the Architect through the Orchestrator, the Tester's diagnosis reaches the
  Developer as a proposal the developer approves.
- **ProjectStore** (`store/project_store.py`): each project is a plain folder with JSON artefacts. Every write is a new
  version with author and reason (`.wingman/history`). Changing an approved upstream artefact marks downstream
  artefacts stale.
- **LLM router** (`llm/router.py`): asks for JSON matching the artefact schema, validates it, sends validation errors
  back to the model for a repair attempt, caches answers and enforces call, token and cost budgets
  (`[budget]` in `config/models.toml`).
- Technical detail and design decisions: [`docs/architecture.md`](docs/architecture.md). Agent responsibilities and
  evidence for tool use: [`docs/evidence/agent-architecture.md`](docs/evidence/agent-architecture.md).

### The seven agents

| Agent (config key) | Responsibility | Output | Read-only tools it may choose |
|---|---|---|---|
| Coordinator (`coordinator`) | Classifies a chat message and routes it | `RouteDecision` | none |
| Requirements Analyst (`analyst`) | Clarifying questions, requirements, requirement changes | Requirements document | none |
| Software Architect (`architect`) | Design model, explanations, design changes | Design model | `validate_design`, `design_element`, `requirement`, `trace_impact` |
| Design Reviewer (`reviewer`) | Semantic review; deterministic rules run next to it (hybrid) | Findings | none |
| Developer (`engineer`) | Code from the approved design; fixes and code changes. Its key is `engineer` because `developer` is the human in chat. | Source files, diffs | `read_file`, `list_files`, `symbols`, `design_element`, `requirement`, `drift` |
| Tester (`tester`) | Requirement-derived tests, failure diagnosis, repair proposals | Tests, diagnoses | `test_failures`, `failure_group`, `read_file`, `list_files`, `symbols`, `requirement`, `design_element`, `preflight` |
| DevOps (`devops`) | Start-up plan as a `DeploymentSpec` | Deployment spec | none |

**How much autonomy is real?** Bounded. The Architect, Developer and Tester can, within a small step budget, choose which
of their permitted read-only tools to call next (a JSON action loop through the router; the permitted names are
enforced by the response schema). No agent has a write, shell or network tool, and no agent decides the workflow. The
tool permissions are in `PERMISSIONS` in `backend/wingman/tools/registry.py`. Wingman does not use MCP; the tool
descriptions are MCP-shaped so that an adapter could expose them later. See the evidence in
[`docs/evidence/agent-architecture.md`](docs/evidence/agent-architecture.md).

### Models

All seven agents run on one model: `openrouter:deepseek/deepseek-v4.1-flash-1017` (the university-approved model),
with a per-agent reasoning `effort` (`config/models.toml`). **No fallback model is configured**, so a run depends on
one provider and one key (`OPENROUTER_API_KEY`). The code supports further providers (Anthropic, Gemini, Ollama, mock)
and an opt-in fallback model that is off by default, asks before switching, and is described in comments in
`config/models.toml`. The three showcases used DeepSeek V4.1 Flash for every agent, at a total cost of about 2.5 USD.
A separate Tic-Tac-Toe experiment compared DeepSeek with two Gemini models ([`showcases/tictactoe-model-benchmark/`](showcases/tictactoe-model-benchmark/README.md));
it is a small exploratory comparison of one task, not a general benchmark.

## Installation and start

Requirements: **Python 3.11+**, **Node.js 20+**, **Docker Desktop** (PlantUML server, test sandbox, container
deployment). Without Docker, diagrams fall back to the public plantuml.com server (the design text is sent there) and
generated tests cannot run in the sandbox.

```powershell
git clone https://github.com/codingkr1s/Coding_w_AI.git
cd Coding_w_AI
copy .env.example .env      # real LLM mode: set OPENROUTER_API_KEY; not needed for mock mode
.\start.ps1 -Mock           # canned demo answers, no API key, no LLM call  (macOS/Linux: ./start.sh --mock)
.\start.ps1                 # real agents
```

Docker is optional for starting: if it is not installed, or installed but not running, `start.ps1` prints a warning and
continues (UML diagrams then use the public plantuml.com fallback and generated tests cannot run in the sandbox).

The first start creates `backend/.venv`, installs `backend[dev]`, runs `npm install` in `frontend/`, starts the PlantUML
server and builds the sandbox image `wingman-sandbox:1` (Docker running; network needed once). The UI is then on
**http://localhost:8000**. `-Dev` (`--dev`) serves the UI with hot reload on http://localhost:5173; `-Port` changes the
port; `-AllowUnsandboxed` runs generated tests directly on your machine when Docker is not available (a banner shows
this). **Mock mode** answers with a canned to-do app whatever you type: it exists for UI work and tests, not for judging
quality. Run on a machine you trust: Wingman runs LLM-generated code (in Docker by default).

### Look at the showcases first

```powershell
backend\.venv\Scripts\python.exe showcases\tools\showcase.py import-all workspace
.\start.ps1                 # open http://localhost:8000; all three projects are in the project list
```

Every showcase is the complete Wingman project (requirements, design, code, tests, deployment, change history, chat),
so you can inspect every phase without any LLM call. See [`showcases/README.md`](showcases/README.md).

## Tests

```powershell
cd frontend; npm run typecheck; npm test          # 155 logic tests (node --test), no Docker needed
cd backend;  .venv\Scripts\python.exe -m pytest   # 647 tests (4 need Docker)
```

- Backend tests use the mock LLM and make no paid calls. **Use `backend/.venv`**: with a Python that lacks
  `pytest-asyncio`, hundreds of async tests fail for that reason alone.
- `tests/test_docker_integration.py` needs a running Docker and the sandbox image (`-m "not docker"` skips these).
  Live Gemini tests are skipped unless `WINGMAN_LIVE_TESTS=1`.
- Results of the last checks (10 Dec 2026, Windows, `backend/.venv`; separate runs, not one total):
  backend suite without the Docker file, Docker not running: **632 passed, 23 skipped, 0 failed**; the same Docker-dependent
  test files once Docker Desktop was running (`tests/test_docker_integration.py`, `test_runtime.py`, `test_deploy_diagnosis.py`,
  `test_failures.py`, `test_test_timeouts.py`, `test_wsgi_deploy.py`, `test_uml.py`, `test_codetools.py`): **110 passed, 1 skipped
  (symlinks), 0 failed**, including the 4 Docker integration tests and all 15 tests that had been skipped for Docker or PlantUML.
  The remaining skips of a full run are the 7 live Gemini tests and 1 symlink test. Many tests build a whole mock project, so the
  suite is slow on Windows (about 25 s per pipeline-level test; about 100 minutes serially, 20 to 35 minutes in three or four
  parallel `pytest` processes over disjoint test files). CI (`.github/workflows/ci.yml`) runs the backend suite with
  `WINGMAN_ALLOW_UNSANDBOXED=1` on a disposable Linux runner and builds the frontend; it does not run `npm test`.
- `backend/tests/test_preflight_local_helpers.py` guards the dependency preflight against treating a project's own test helper
  modules as missing packages. `scripts\test-start-docker.ps1` checks the Docker detection of `start.ps1` (no Docker needed).
- The showcase tool has its own tests (`backend\.venv\Scripts\python.exe -m pytest showcases\tools`): 15 of 15 pass.
- Browser checks used during development are scripts in `frontend/scripts/` (for example `browser-smoke.mjs`); they need
  a Wingman server in mock mode and `puppeteer-core` with a Chromium (see the header of each script) and are not part of
  `npm test`.
- Honest status of the test suites, including what has and has not been re-run for the submission:
  [`docs/evidence/test-quality.md`](docs/evidence/test-quality.md).

## Showcases

Three applications of increasing size, each built by Wingman's agents through P1 to P7 (the operator answered
questions, reviewed and approved). All figures are taken from the recorded project data in the repository, not from a
new run. Test counts, mutation results and change statuses were read from each project's `tests/report.json`,
`tests/mutation.json` and `maintenance/changes/`; browser and WebSocket counts are those stated in each showcase's
README (the BlockWorld 10/10 and the Battleships 13 steps were also found in the evidence files).

| | [01 Tic-Tac-Toe](showcases/01-tictactoe/README.md) | [02 Battleships](showcases/02-battleships/README.md) | [03 BlockWorld 2D](showcases/03-large-project/README.md) |
|---|---|---|---|
| Size | Small | Medium | Large |
| Stack | Flask, server-rendered, cookie session | FastAPI, JavaScript frontend, SQLite | FastAPI, WebSocket server, canvas client, SQLite, up to 4 players |
| Requirements / classes | 30 / 7 | 33 / 15 | 54 / 21 |
| Generated tests (final code) | 86/86 | 93/93 | 102/102 |
| Mutation testing (earlier code) | 6 of 10 killed (code v7 of v10) | 3 of 10 killed (code v18 of v21) | 1 of 20 killed, 3 timeouts (code v25 of v43) |
| Independent checks | 12/12 gameplay browser checks (frozen suite); 16/16 with a copy that also accepts the label "Move count: N" | 32/32 API checks, 13/13 real-browser checks after two integration defects were repaired | 9/9 and 4/4 WebSocket checks, 10/10 headless-Chrome checks |
| Deployment | Docker, built and health-checked | Docker, built and health-checked | Docker, built and health-checked |
| Maintenance | Visible move counter; design change [CH-5](showcases/01-tictactoe/evidence/design-change/README.md) | Persistent player statistics | Day/night cycle and one sun |
| Change history | 4 requests, 2 completed | 13 requests, 0 completed (see below) | 36 requests, 4 completed |
| Model calls / cost | 78 / 0.29 USD | 155 / 0.87 USD | 223 / 1.31 USD |

Passing generated tests are not proof of a working application. In Battleships the backend tests were green while the
real browser UI failed, and in BlockWorld two defects were found only by playing the game. The independent checks exist
because of that. How to read the change statuses (`verification_failed` is often an environment or intermediate-step
status, not a broken result): [`docs/evidence/maintenance-evaluation.md`](docs/evidence/maintenance-evaluation.md).

## Engineering decisions

- **Central orchestration, no agent-to-agent calls.** Reproducible, auditable and cheap; every hand-off is an
  artefact you can inspect. The price is limited autonomy.
- **Structured, versioned artefacts.** A single design model renders all diagrams, so views cannot contradict each
  other, and each version records who changed what and why.
- **Deterministic checks next to AI reviews.** Design rules, AST drift, schema validation and the sandbox do not
  hallucinate; the LLM reviews what rules cannot.
- **Developer approval at every gate**, with an override that records a reason.
- **Independent browser tests** because generated unit tests share the blind spots of the code they test.

## Known limitations

- Drift detection compares structure (classes, methods, parameters, bases, enum values). Behaviour inside a method
  body is checked by tests only.
- Generated tests can be wrong (coordinate conventions, wrong oracles) and can be weak: BlockWorld's suite killed 1 of
  20 mutants. Mutation results in the repository were measured on earlier code versions than the final ones.
- Agent autonomy is bounded as described above; Wingman is not a dynamic planner.
- Maintenance is the weakest area: of 36 BlockWorld change requests, 4 are `completed`; the rest were rejected,
  failed because the model returned no valid answer, or were applied and flagged `verification_failed`
  (design drift between multi-step changes, 120 s test timeouts, tests not run).
- The deployment check proves that the container builds, starts and answers `/health`; it does not prove that the
  application's features work.
- Real-model quality was measured only with DeepSeek V4.1 Flash on three projects. Results may differ for other models.
- Not re-run for the submission: the Docker integration tests, a fresh-clone start, the browser scripts and GitHub
  Actions (status not readable from our side); see [`docs/evidence/test-quality.md`](docs/evidence/test-quality.md).

## More documentation

[`docs/README.md`](docs/README.md) is the index. Start with:
[`docs/architecture.md`](docs/architecture.md),
[`docs/evidence/agent-architecture.md`](docs/evidence/agent-architecture.md),
[`docs/evidence/maintenance-evaluation.md`](docs/evidence/maintenance-evaluation.md),
[`docs/evidence/test-quality.md`](docs/evidence/test-quality.md),
[`docs/evidence/usability.md`](docs/evidence/usability.md),
[`docs/DEMO.md`](docs/DEMO.md) (12-minute demo script), [`docs/LOG.md`](docs/LOG.md) (development log, AI tools used).

## Repository layout

```
backend/wingman/   orchestrator.py, lifecycle.py (P4-P7), changes.py (Change Studio), api.py (REST + SSE)
  agents/          seven agents + prompts/
  llm/             router, providers, budget, fallback, mock fixtures
  models/          Pydantic artefact schemas
  store/           ProjectStore (versions), event bus
  tools/           design rules, AST drift, trace graph, sandbox, deploy, mutation, PlantUML, registry (tool permissions)
backend/tests/     backend test suite
frontend/          React + Vite UI; scripts/ holds browser checks
config/models.toml per-agent model chains, effort and budgets
infra/             PlantUML server and test sandbox image
showcases/         three complete Wingman projects, import/export tool, earlier experiments
docs/              documentation; docs/README.md is the index
```
