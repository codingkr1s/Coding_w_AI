# Development log

Keep this up to date: the individual report asks which AI tools we used to build Wingman, how (prompting, code
completion, agentic coding), where AI failed, and what we would do differently. One entry per work session.

Template:

```
## YYYY-MM-DD: <topic>  (who)
- Built:
- AI tools and mode:
- Worked well:
- Failed / surprised us:
- Decisions and why:
- Time / LLM cost:
```

---

## 2026-11-23: Real-model validation of agent tools  (Nevio, with Claude Code)

- **Built:** a bounded validation harness (`scripts/validate_agent_tools.py`, copy of the Library project, hard budget)
  and fixes from what the real runs showed: symbol-level `read_file`, names in trace results, a phase-aware failure
  summary, a larger token cap for tool choices, a tool timeout, and clean handling of malformed tool choices and
  non-object arguments. Report: `REAL_AGENT_TOOL_VALIDATION.md`.
- **AI tools and mode:** Claude Code, agentic; 15 real DeepSeek requests ($0.00275), everything else mocked.
- **Worked well:** all 15 choices were valid on the first attempt; the Tester, choosing its own tools, found a real
  defect in the generated Library code (`hash_password` writes 5 `$`-parts, `verify_password` expects 4).
- **Failed / surprised us:** the Developer could not see `borrow_copy` because tool results were cut at 6 000
  characters; the Architect guessed a use-case id because trace results had no names.
- **Decisions and why:** fix the tools, not the prompts per showcase; keep the budget hard even when the provider
  would allow more.
- **Time / LLM cost:** one session; $0.00275.

---

## 2026-11-23: Agent tools, classified failures, cross-feature checks  (Nevio, with Claude Code)

- **Built:** a read-only tool registry with per-agent permissions (Tester, Developer, Architect) and a bounded loop in
  which the agent's model chooses the next tool (validated arguments, limits, every call in Activity as "chosen by the
  agent"); classified job failures (budget, provider quota, key, configuration, provider down, invalid output,
  sandbox, interrupted, internal) persisted as `last_failure` and shown as the next action with its recovery; timeouts
  as a test root cause; integration tests for design changes, signature drift and cross-view consistency. Docs:
  `ENGINEERING_INTELLIGENCE_PLAN.md`, `_STATUS.md`, `_VALIDATION.md`.
- **AI tools and mode:** Claude Code, agentic; no real model call (scripted provider, mock server, copies).
- **Worked well:** auditing before building: the Tester already chose tools through structured output, so the work
  was generalising it, not inventing it. The resume story needed no new mechanism: the per-project LLM cache already
  makes a retry after a budget stop free for the completed calls; a test proves it.
- **Failed / surprised us:** the consistency test found a real old bug: parametrised tests never matched their
  Blueprint node. The real CH-2 had moved on (retried on the running server), so the browser check now reconstructs
  the recorded state in its copy.
- **Decisions and why:** no MCP server (no in-app benefit, extra dependency and boundary; the registry is MCP-shaped);
  no write, shell or network tool for agents; no automatic model fallback.
- **Time / LLM cost:** one session; $0.

---

## 2026-11-23: Test diagnosis by root cause and a real test environment  (Nevio, with Claude Code)

- **Built:** a deterministic dependency preflight (imports vs requirements.txt vs a probe of the sandbox image), project
  test environments built from the declared requirements, root-cause grouping of failing tests (environment, test
  setup, application, assertion, test quality, unclear), "blocked" requirement states, a diagnosis that sends only
  tests that really ran to the Tester, and a Tests view led by causes instead of 56 red rows. Report:
  `TEST_DIAGNOSIS_REPORT.md`.
- **AI tools and mode:** Claude Code, agentic; no real model call (recorded report, copies, mock server, local Docker).
- **Worked well:** measuring before fixing. jinja2 WAS declared; the sandbox never installed declared dependencies.
  The preflight also found python-multipart, and after the repair the next real cause (an application defect in
  repositories.py) became visible as one group instead of 55 errors.
- **Failed / surprised us:** the first grouping split one application defect into "setup" and "call" groups; the
  browser check found it on the repaired copy. axe found adjacent small chips (target size).
- **Decisions and why:** no hand-written import-to-package list (installed metadata decides, unknowns are reported);
  dependencies install only at image build time and only after approval; tests keep --network none.
- **Time / LLM cost:** one session; $0.

---

## 2026-11-23: Intent-first changes and a consistent workspace  (Nevio, with Claude Code)

- **Built:** eight fixes from real use with DeepSeek. A deterministic intent detector and a new "Edit code" change
  kind (file lookup against the real files, deterministic comment edits, diff, approval, guarded write, re-read of the
  file); a `blocked` state with recovery actions instead of useless retries; honest completion labels ("Applied · not
  tested", "no new failures" against the last test run); one Architecture workspace for P2/P3 (explore, review &
  refine, revisions); a single assistant conversation; a readable UML viewer (pan, fit, 100%, expanded view); a code
  view that follows the running job; a fixed "All" requirements list; full-sentence review titles and no saved
  version when the Architect changes nothing. Plan and causes: `UX_WORKFLOW_REFINEMENT_PLAN.md`.
- **AI tools and mode:** Claude Code, agentic; no real model call (mock server on copies of the Library project).
- **Worked well:** reproducing on copies of the real artefacts: CH-1 never changed `login.html` (no "hello" in the
  file), and the 56 test failures after an edit already existed before it.
- **Failed / surprised us:** two of the eight problems were state bugs, not design (a `useState` initialiser in the
  requirements list; the code view ignoring the running job). Shell patching of TSX lost a regex backslash once; the
  browser check caught it.
- **Decisions and why:** intent is detected in the backend only (one source of truth for chat and Change Studio);
  P2/P3 stay separate phases and gates in the backend, only the navigation is merged.
- **Time / LLM cost:** one session; $0 (mock only).

---

## 2026-11-23: Design review that repairs instead of listing  (Nevio, with Claude Code)

- **Built:** root-cause grouping of review findings (`tools/design_quality.py`), deterministic repairs with
  verification (restore a definition a revision dropped, normalize spelling variants of names and methods, remove
  identical duplicates), a safe auto-repair step after design generation and after every Architect revision, a review
  loop that sends one line per root cause and never repeats an unchanged attempt, a grouped Review tab with repair
  previews and a targeted "Ask the Architect" fix, an approval header that leads with "Resolve design issues" while
  blockers exist, and a short assistant summary instead of a copy of the findings. Report: `DESIGN_QA_REPORT.md`.
- **AI tools and mode:** Claude Code, agentic; no real model call during the work (mock server, recorded artefacts).
- **Worked well:** reading the real artefacts first. The cause was not a validator bug: the DeepSeek revision returned
  `"actors": []` while use cases and sequences still named the actor, and the loop saved it without comparing versions.
- **Failed / surprised us:** the architect prompt itself told the model actors are "never job titles", which fights
  the requirements' user role "Librarian". A `tsc -b` during the work emitted `.js` files into `src/`, which Vite then
  preferred over the `.tsx` sources; they were removed again (`npm run typecheck` is the safe command).
- **Decisions and why:** a restore is only automatic when the previous version proves it and the change note does not
  mention the element; classes, components and roles taken from the requirements are proposals that need a click,
  because they assume intent. AI-review findings a fix addressed stay visible as "not re-checked" warnings instead of
  silently disappearing.
- **Time / LLM cost:** no real AI calls (0 USD).

## 2026-11-21: UX redesign – one next step, calm by default  (Nevio, with Claude Code)

- **Built:** a deterministic presentation layer (one status vocabulary, one "next step", context-aware assistant
  suggestions, mock/real provenance), a project Overview as the landing page, grouped navigation, an assistant that is
  closed by default, a code review with one issue summary and an issue drawer, a free-text-first change flow with a
  deterministic intent guess, a requirement-path view of the Living Blueprint (the full graph is still available, now
  with barycenter ordering), and verification details in tabs. New checks: axe-core on 13 views in both themes, keyboard
  journeys, a count of primary buttons per view. Docs: `UX_REDESIGN_STRATEGY.md`, `UX_VALIDATION_REPORT.md`.
- **Worked well:** four read-only research subagents (UX research, code audit, design system, accessibility) before any
  code was written; the screenshot loop found what tests could not (the overview recommended "Review code" despite a
  blocker).
- **Failed / surprised us:** the skip link used `href="#…"` and left the project, because the app routes by hash; the
  light-mode warning colour and the dark-mode accent failed contrast on tinted surfaces; the intent guess missed "is
  accepted, but it must be rejected" until the browser journey exposed it.
- **Decisions and why:** status translation lives in the frontend (no backend status migration); no new runtime
  dependency (graph ordering is hand-written); the backend now derives a file's elements from the AST, so mock code
  is no longer credited with design classes it does not implement.
- **Time / LLM cost:** no model calls (mock server only).

---

## 2026-11-21: Closing the verification gap  (Nevio, with Claude Code)

- **Built:** deterministic test-quality analysis (criterion markers, entry-point evidence, prioritised gaps), stronger
  Tester prompt with entry-point facts, "close these gaps" change, explained mutation survivors with a reviewed
  "equivalent" verdict, automatic deployment revalidation after every change, a verification view that keeps six
  properties apart. 14 new tests; no model call.
- **Worked well:** running the surviving mutants by hand separated real gaps (the entry point was never executed) from a
  mutant that is equivalent with respect to the requirement ("non-zero" exit).
- **Failed / surprised us:** deployment validation reused the static checks from generation time, so a fixed check
  still showed the old result; the verification wording change broke the browser script's text check.
- **Decisions and why:** criterion coverage needs an explicit marker; wording-based mapping is shown as "inferred", never
  as evidence; a mutation score is shown together with what it cannot prove.
- **Time / LLM cost:** no model calls.

---

## 2026-11-21: OpenRouter/DeepSeek and the first real end-to-end showcase  (Nevio, with Claude Code)

- **Built:** OpenRouter adapter rewritten from the official docs (error kinds incl. errors in 200 bodies, budget stop
  without retry or fallback, Retry-After, strict json_schema with require_parameters, reasoning effort, reported cost,
  daily-budget read-out); all agents switched to the university model; 19 provider tests with recorded responses.
- **AI tools and mode:** Claude Code (Opus 5.5), agentic; one real compatibility request, then one budget-guarded run.
- **Worked well:** every one of 23 real responses validated against the Pydantic schemas on the first attempt, including the
  full DesignModel and a 20k-token test suite; the whole lifecycle cost 0.074 USD.
- **Failed / surprised us:** (1) the old adapter retried every 429 and every error in a 200 body and silently sent a second
  request without the schema on any 400; (2) the deployment check reported "health route: passed" for a CLI tool;
  (3) the verification tile counted non-functional requirements in the numerator ("15 / 11"); (4) mutation testing showed
  the generated tests never exercise the CLI entry point or its exit code (3 of 6 defects survived).
- **Decisions and why:** one model, no fallback (the university approved exactly this one); prompts unchanged because the
  run needed no repairs; the budget stop keeps completed work and asks the developer to continue after the reset.
- **Time / LLM cost:** about 10 minutes for the real run; 23 calls, 170k/138k tokens, 0.074 USD.

---

## 2026-11-21: Wingman 2.0 – Change Studio, Verification, Blueprint, cost control  (Nevio, with Claude Code)

- **Built:** `ChangePlan` with an explicit state machine and one flow for requirement, design, code-drift and bug
  changes (analysis, impact from the trace graph, two approvals, targeted code diff, verification, restore, repair);
  LLM budget (per operation/project: calls, tokens, USD, checked before every request) and a per-project answer cache;
  Verification Engine (requirement-level evidence, architecture fitness F1–F10, bounded AST mutation testing in the
  sandbox); Living Blueprint 2.0 (React Flow, real status per node, focus, impact overlay, version comparison);
  Evidence Lab; Activity inspector grouped by operation; one approval dialog for every gate; design approval blocked
  by review errors unless a reason is given. 34 new backend tests, 12 new frontend tests, a 36-check browser journey.
- **AI tools and mode:** Claude Code (Opus 5.5), agentic coding; mock LLM only, no paid calls.
- **Worked well:** reusing the existing write paths (`_save_requirements`, `_save_design`, guarded writer, test runner)
  meant versioning, stale marking and diagram rendering needed no new code; the deterministic trace graph made impact
  analysis free.
- **Failed / surprised us:** (1) the store wrote JSON with the Windows code page and crashed on characters like "→"
  (pre-existing, found by a new test; now UTF-8 with a cp1252 read fallback); (2) generated files have CRLF line
  endings on Windows, so a text replacement in the browser script silently did nothing and the bug was "not
  reproduced" – Wingman reported that correctly; (3) the first impact analysis of an added requirement showed no
  downstream code, because only changed/removed requirements were seeds; (4) headings are uppercase via CSS, which
  `innerText` returns, so browser assertions must be case-insensitive.
- **Decisions and why:** own AST mutator instead of mutmut (sandbox without network, fixed packages); rule-based review
  inside a change (LLM review on request) to keep a requirement change at 2 AI calls; plan approval and code approval
  are separate so the code diff is always seen before it is written.
- **Time / LLM cost:** one long session; no API cost (mock provider only).

---

## 2026-11-05: Requirements Experience 2.0  (Nevio, with Claude Code)

- **Built:** guided P1 flow (four internal steps from real state), topic grouping without an LLM, three-level disclosure
  (overview, requirement, technical details), explicit "Edit manually" vs "Improve with AI", requirement context in the chat API,
  proposals (suggestions) that need acceptance, an explicit AI review with honest states, an approval dialog and a guard for
  changing approved requirements. 16 backend and 21 frontend logic tests, a 43-check browser journey on the mock provider.
- **AI tools and mode:** Claude Code (Sonnet 5.5), agentic coding; screenshots checked by looking at them, not only by asserts.
- **Worked well:** keeping the AI read-only and routing accepted proposals through the existing edit path meant versioning,
  "approval reopened" and "design out of date" needed no new code and are covered by the old rules.
- **Failed / surprised us:** (1) the chat used to apply requested changes directly, which contradicts "no hidden edits"; it is now a
  proposal; (2) the first grouping treated a leading subject ("CSV Data ...") as a verb and glued unrelated items; fixed by
  looking at what follows the leading word, with a test; (3) browser asserts failed because `innerText` returns the CSS-uppercased
  text of headings; (4) the AI menu opened below the fold, now it opens upwards when there is no room.
- **Decisions and why:** grouping is display-only and deterministic (no extra LLM call, no schema change), with a plain-list
  fallback; the review result is stored separately from the versioned requirements so a review never changes the document.
- **Time / LLM cost:** no real LLM calls were made (mock provider only).

---

## 2026-11-05: P4-P7, UI, showcases  (Nevio, with Claude Code)

- **Built:** Developer/Tester/DevOps agents, guarded writer, AST conformance + drift detection, sandbox runner, deployment
  rendering and checks, trace/impact extension, maintenance workflow, four new UI workspaces, showcase scenarios and runner,
  Windows start script, CI, 70+ new tests.
- **AI tools and mode:** Claude Code (Sonnet 5.5), agentic coding with test runs in a clean venv.
- **Worked well:** deterministic tools around LLM agents made the mock-driven end-to-end tests meaningful (real writer, AST, pytest).
- **Failed / surprised us:** (1) the chat uses the key `developer` for the human, so the new Developer agent had to be named
  `engineer`; (2) the first mock showcase run showed the conformance gate working: a mock design change made the canned code
  non-conformant and blocked approval; (3) my mock diagnosis first picked the wrong file because a removed `raise` fails in the
  test file, not in the service; (4) re-approving a changed design reset existing code to "ready to generate" (fixed, test added);
  (5) Docker daemon and browser extension were unavailable, so container build and UI were not run.
- **Decisions and why:** layered module layout to avoid import cycles; unknown/unavailable states instead of fallbacks; proposals
  instead of automatic fixes; structural drift only, stated as such.
- **Time / LLM cost:** no real LLM calls were made.

## 2026-11-05: Gemini provider  (Nevio)

- **Built:** `llm/gemini_provider.py` (google-genai SDK, structured output via `response_json_schema`, prompted-JSON
  fallback, error mapping, usage and cost), `GEMINI_API_KEY` setting, Gemini price table with "unknown" instead of
  guessed prices, `Usage.cost_known`, 40 mocked unit tests plus an opt-in live smoke test.
- **AI tools and mode:** Claude Code (Sonnet 5.5), agentic coding: inspected the existing providers and router, read the
  installed SDK's types and the current Gemini docs/pricing, wrote the provider and tests, ran the suite in a
  throwaway virtualenv.
- **Worked well:** copying the Anthropic adapter's structure (status/complete, schema fallback) kept the change small;
  the existing router already provides retry, repair and fallback, so the provider adds none of its own.
- **Failed / surprised us:** the global Python lacked pytest-asyncio and httpx2, so the suite could not run there
  until a clean venv was used. The Gemini docs page we fetched describes a newer `response_format` request shape,
  while the installed SDK exposes `response_json_schema`; we used the SDK's generate_content surface. Nothing was
  run against the real Gemini API in this session.
- **Decisions and why:** reuse `strict_schema()` unchanged (Pydantic stays the validator); thinking level only for
  Gemini 3+; unknown prices reported as unknown.
- **Time / LLM cost:** no Gemini API cost (mocked tests only).

## 2026-11-03: Foundation, P1-P3, web UI  (Kristian)

- **Built:** backend (FastAPI, orchestrator, LLM router with fallback chains, artefact store with version
  history), Coordinator, Requirements Analyst, Software Architect and Design Reviewer agents, PlantUML rendering of
  five diagram types from one design model, rule-based design checks, trace graph, React UI (phase rail,
  requirements editor, diagram viewer with clickable elements, trace drawer, traceability matrix, activity log), mock
  mode, 40 backend tests.
- **AI tools and mode:** Claude Code (Opus 5.5) in VS Code, agentic coding: it read the brief and lecture slides,
  proposed the architecture, wrote the code, ran the tests and checked the UI through headless-Chrome screenshots.
- **Worked well:** the structure-first approach (Pydantic models, then agents, then UI); tests on the mock provider
  caught integration bugs before any API key was available; screenshots revealed UX problems that tests could not
  (questions form squeezed into the chat column, diagrams over-scaled).
- **Failed / surprised us:**
  - Some AI-written tests were tautological (`assert ... or True`) and would always pass; caught in review and
    rewritten. Lesson: read generated tests, not just their green checkmarks.
  - An AI-written "reference value" for the PlantUML URL encoder was invented; replaced by a round-trip test plus a
    check against the real server.
  - The PlantUML server returns HTTP 400 without the documented error header for unrecognised diagrams; the renderer
    treated that as "server down" until a test exposed it.
  - Sequence-diagram activation bars ended in the first `alt` branch. The first fix (re-activate at `else`) was
    rejected by PlantUML ("activate already done"); the working fix pre-scans fragments instead.
  - Headless Chrome screenshots hung on pages with an open Server-Sent-Events stream (`--virtual-time-budget` never
    expires); switched to driving Chrome over the DevTools protocol.
- **Decisions and why:** PlantUML instead of Mermaid (real UML notation for use case, deployment and sequence
  fragments); one design model as source of truth (consistency by construction); blackboard communication between
  agents (inspectable hand-offs); mock provider (build and test before API credits arrive).
- **Time / LLM cost:** one long session; no API cost yet (mock mode only).
