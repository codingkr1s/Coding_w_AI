# Wingman: what stands between us and a 6

> **Internal planning document (23 Nov 2026, historical).** It was the team's plan before the presentation; deadlines, proposed tasks and the "$16 on the key" question describe that date. Several items were done differently or dropped (for example MCP was not added). Current state: [`../README.md`](../README.md). Index: [`README.md`](README.md).


*Group Kristian & Nevio · as of 23 Nov 2026*

I checked Wingman against every grading criterion in the project brief, using the code and the real run results
rather than our own docs. The system is strong. Three gaps can still cost us the top grade, and one of them breaks a
rule in the brief. Below: where we stand, what we need to decide, the plan, and the 12-minute demo.

| Deadline | What |
|---|---|
| **Mon 30 Nov** | Presentation + live demo (most likely; to confirm) |
| 16 Dec, 23:59 | Code submission: GitHub link |
| 30 Dec, 23:59 | Individual report, 6 pages |

## Where we stand: the seven criteria, checked against the code

All seven count equally. Code generation earns nothing on its own; the "wings" (everything before and after code)
carry the grade.

| Criterion | Status | What we have | What is missing |
|---|---|---|---|
| **C1** Phases | ✅ strong | P1–P7 with approval gates, clarifying questions, 5 UML views from one model, tests in Docker, real container. | Nothing structural. |
| **C2** Change | ⚠️ half proven | All three directions are built: requirement → design → code, design → code, code → design (AST drift). | The real run only proved a requirement change and a bug fix. The brief asks for **one change of each kind**. Design-after-code and hand-edit drift were never run on a real model. |
| **C3** Usability | ⚠️ unproven | Redesign with one next step, axe 26/26, keyboard checks, before/after screenshots. | No real user has tried it. Some real steps take up to 108 s, so a fully live demo would stall. |
| **C4** Architecture | ❌ risk | 7 agents, blackboard store, deterministic tools, good README and architecture doc. | Agents never call tools themselves; the orchestrator does, and there is no MCP. A grader can read this as "a fixed script with a few prompts". Also see the key rule below. |
| **C5** Dev ↔ code | ✅ strong | Requirement → use case → class → code → test navigation in Blueprint and the trace drawer. | Only needs a clean demo moment. |
| **C6** Showcases | ❌ biggest gap | Showcase 1 ran end to end on DeepSeek: 15 requirements, 92 tests green, container up, $0.07. | Showcases 2 and 3 have only run on the mock. The brief requires all three end to end with a maintenance change, plus a small / medium / large comparison. |
| **C7** Quality | ⚠️ partial | Injected bug → red test → diagnosis → fix → green: done on the real run. | Mutation score 3/6; the known test gaps (entry point, exit codes) are still open. |

> **The rule we currently break.** Brief, section 6: "make sure your demo does not depend on a single fragile API
> key." `config/models.toml` runs every agent on `deepseek/deepseek-v4.1-flash-1017` with no fallback. If the key, the
> daily budget or OpenRouter fails on the day, the demo stops. The key already shows $16.12 of total usage.

## Four decisions before we start (Nevio)

1. **Is it really Monday 30 Nov?** The brief said 7 or 14 Dec "to be confirmed". 30 Nov leaves seven days, so the
   plan below is cut to what the demo needs.
2. **Can we spend about $3 on real runs?** Showcases 2 and 3 with all change kinds. Showcase 1 cost $0.07; the larger
   ones will cost more. The key has a $10 daily budget.
3. **What is the $16 on the key?** Our documented runs add up to well under $1. Is the key shared with other groups,
   or were there other runs?
4. **Who owns which task?** Proposal below: Kristian takes the showcase runs, tests, baseline and user test. Both of us
   need our own material for the individual reports.

## The plan, in order: seven days to Monday 30 November

All nine steps are required. We fit them into seven days by working in parallel: Kristian takes 1, 3, 4, 6 and 7,
Nevio takes 2 and 5, and we both do 8. The slides already exist as a draft deck.

### Mon 23 – Wed 25 Nov · close the gaps

1. **Run showcases 2 and 3 on the real model** — C6, C2 · owner: Kristian · ~$1–3
   Done when: each runs from idea to deployed container, with a requirement change, a design change after code, and a
   hand edit that is detected as drift and fixed. Results in `showcases/results/`. Showcase 3 is allowed to break; we
   document where and why.
2. **Make the demo survive a dead key** — C4, C3 · owner: Nevio?
   Done when: the demo project replays from the LLM cache with no network, and the model chain has a second entry
   (local Ollama is installed on Kristian's Mac). We say this out loud in the architecture slide.
3. **Close the test gaps in showcase 1** — C7 · owner: Kristian · 1 model call
   Done when: "Close these gaps" has run, entry-point and exit-code tests exist, and the mutation score is measured
   again (currently 3/6).
4. **Write the small / medium / large comparison** — C6 · owner: Kristian
   Done when: one table with time, cost, model calls, requirements, tests, mutation score and what broke, per
   showcase. It goes on a slide and into both reports.

### Tue 24 – Sun 29 Nov · stand out, then rehearse

5. **Let agents call tools through an MCP server** — C4 · owner: Nevio? · ~1 day · start Tue, in parallel with 1–4
   Done when: rendering UML, running tests, the drift scan and trace lookup are exposed as an MCP server, and at least
   the Tester and Developer call them in a loop. This removes the "fixed script" reading and answers the brief's MCP
   suggestion directly.
6. **Compare Wingman against one plain prompt** — C7 · owner: Kristian
   Done when: the same idea goes to the same model as one prompt, and both results are scored the same way (tests
   pass, requirements covered, injected bugs caught, cost). One sentence with numbers for the talk.
7. **Mini user test with 2–3 classmates** — C3 · owner: Kristian · can double as a rehearsal audience
   Done when: each person did three tasks (build, change a requirement, trace a requirement to code) and filled in the
   SUS questionnaire. We report the score and what confused people.
8. **Slides, three rehearsals, backup video** — both · talk ≤ 11 min
   Done when: the run sheet below fits in 11 minutes three times in a row, and a recording of the full demo exists.
   The brief says a video is only a fallback and must be announced as one.

### After the talk · 16 Dec (code) and 30 Dec (report)

9. **Final code push and individual reports** — each of us · 6 pages, A4, 12 pt Times
   Code link by 16 Dec. Report by 30 Dec, organised along P1–P7, then reflection. The reflection must be our own, and
   the brief grades it on an honest account of what failed and on the limits of AI in each phase. `docs/LOG.md` is our
   raw material.

## Presentation: the 12-minute run sheet

Real model steps take up to two minutes, so we start live and then switch to a project we prepared earlier with the
real model. Most of the time goes to the phases before and after code, as the brief asks.

| Time | What we show | Criterion |
|---|---|---|
| 0:00–1:00 | The problem: AI writes code, but who does the rest? The bird from the brief. | – |
| 1:00–2:00 | One architecture slide: agents, blackboard store, tools/MCP, model choice and fallback. | C4 |
| 2:00–3:00 | **Live:** type a vague idea, Wingman asks clarifying questions. | C1 |
| 3:00–4:30 | Switch to the prepared project. Requirements → diagrams, ask "why this design?", change one diagram. | C1, C3 |
| 4:30–5:30 | Pick one requirement, click through diagram → code → test. | C5 |
| 5:30–6:30 | Inject a bug, a test turns red, Wingman diagnoses and fixes it, green. | C7 |
| 6:30–8:30 | All three change kinds: new requirement propagates; design change reaches the code; hand edit in code is detected as drift and repaired. | C2 |
| 8:30–9:00 | The generated container starts and answers. | C1 |
| 9:00–10:30 | Numbers: small / medium / large table, baseline comparison, what broke on the large showcase and why. | C6, C7 |
| 10:30–11:30 | Limits and lessons. | report |
| 11:30–12:00 | Buffer. Overrunning costs points. | – |

- Prepare two copies of the demo project, one before and one after the changes, in case a live step fails.
- Run the demo from the LLM cache where possible, so the talk does not wait on the network.
- Have answers ready for: "Is this really multi-agent?", "What if the API is down?", "How do you know the tests are
  good?"

---

*Prepared by Kristian with Claude Code from the project brief (Project-Requirements-2026), the repository at commit
`bf842c1`, and the real run in `showcases/results/01-task-manager-real.md`. Test suite at that commit: backend 239
passed / 11 skipped, frontend all green.*
