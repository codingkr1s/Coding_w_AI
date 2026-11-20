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
