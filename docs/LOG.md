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
