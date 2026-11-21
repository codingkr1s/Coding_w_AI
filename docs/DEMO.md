# Demo guide (12 minutes)

## Prerequisites
- Python 3.11+, Node 20+, Docker Desktop (recommended: PlantUML diagrams and the test sandbox).
- One LLM key in `.env` (Anthropic or Gemini; see `.env.example`), or the clearly labelled offline mode below.
- First start builds the sandbox image `wingman-sandbox:1` (needs Docker and network once).

## Start
- macOS/Linux/Git Bash: `./start.sh` (add `--mock` for offline).
- Windows PowerShell: `.\start.ps1` (add `-Mock` for offline). If Docker is not available, `-AllowUnsandboxed` runs the generated tests on this machine; the UI then shows an "UNSANDBOXED" banner. Use it only for code you trust.
- Open http://localhost:8000.

## Script
1. **Idea** (Home): paste the idea from `showcases/01-task-manager.json`. The Analyst asks clarifying questions; answer two, accept defaults for the rest.
2. **Requirements**: show IDs, acceptance criteria, provenance; edit one; approve.
3. **Design**: five UML views from one model; click a class: trace drawer. Reviewer findings (Review tab).
4. **Refinement**: chat "Rename ..." or the `design_change` of the scenario; show the diff and that all diagrams changed. Approve the design.
5. **Code**: generate; open `services.py`; point at the `[wingman: ...]` tags, the requirement chips and the (empty) deviations list. Approve.
6. **Tests**: generate; run; show green results linked to requirements. **Mutation:** in the Code tab edit `services.py` and change the empty-title `raise` into `pass`, save, run tests: red. Diagnose; read the diff; apply; green again.
7. **Deployment**: generate files; "Build and start container" (Docker). Show the "Verified" banner only if it really appears.
8. **Maintenance**: (a) submit the scenario's change request and show the impact preview and next steps; (b) edit a service file by hand (add a method), Scan for drift, choose "Update design from code", show the new design version and the change history; (c) optionally "Update code from design".
9. **Trace tab**: requirement -> use case -> class -> code -> test for one requirement.

### Wingman 2.0 part (after step 7, about 6 minutes)
10. **Living Blueprint**: requirements → use cases → classes → code → tests with a status on every node (icon + text). Click a requirement: "Why verified" explains the evidence. Pick it in "Focus", then "Impact of the selected node".
11. **Change Studio, feature**: New change → *Requirement or feature* → the scenario's `maintenance_change` → Analyse. Show: "Nothing has been applied yet", what Wingman understood, risks (unrequested design edits), impact (confirmed / direct / possibly affected), requirement and design diff, the timeline with Analyst, Architect and the deterministic tools, and the AI call count. "Show impact in the Blueprint". Approve → the dialog lists what changes, what is and is not verified, and how to undo. Then review the code diff and apply it; the verification card separates *tests*, *structure* and *behaviour*.
12. **Restore**: "Restore the previous state" returns requirements, design and code to the snapshot.
13. **Bug report**: break the empty-title check in `services.py` (Code tab), then Change Studio → *Bug report* → "A task with an empty title is accepted". Wingman runs the tests (red), the Tester diagnoses, the diff restores the `raise`; apply → tests green → "Applied and verified".
14. **Verification**: requirement-level evidence table (verified / failing / stale / unverified, "thin" when fewer tests than criteria), architecture checks F1–F10, "Run mutation testing" (no AI) → caught / survived defects with the requirements of the tests that caught them.
15. **Evidence Lab / Activity**: measured values only ("Not measured" otherwise), mock vs. real label; Activity shows each agent operation with its calls, cached answers and tool use, and the AI budget panel.

Browser check of 11–15 on the mock server: `node frontend/scripts/wingman2-smoke.mjs` (see the header of the script).

### Real model
The default configuration uses the university's DeepSeek model on OpenRouter (`OPENROUTER_API_KEY` in `.env`). The Activity
view shows the key's daily budget; when it is used up, AI steps stop with a clear message and nothing half-done is applied.
A recorded real run of the whole script: `showcases/results/01-task-manager-real.md` (23 calls, 0.07 USD).

## Expected outputs
Phase rail turns green step by step; Tests show N passed with runner "Docker"; Deployment shows "Verified" after a real run; Maintenance shows 0 structural differences after reconciliation.

## Failure recovery
- LLM invalid output: the router repairs and falls back along the chain (Activity tab shows attempts).
- Phase shows *failed*: read the red message in the chat, press the step again. A restart marks interrupted jobs as failed.
- Generated code differs from the design: the Code tab lists blocking deviations; approve only with a typed reason (recorded).
- Sandbox unavailable: Tests tab says why; fix Docker or use the explicit unsandboxed option.

## Offline fallback (not a real result)
`--mock` / `-Mock` replays canned answers for a **TaskFlow** task manager whatever you type. Say so out loud during the demo. Deterministic CI run: `cd backend && python ../scripts/run_showcase.py ../showcases/01-task-manager.json --mock --allow-unsandboxed`.

## Real showcase runs (spends API credits; run them yourself)
`cd backend && python ../scripts/run_showcase.py ../showcases/0N-....json [--allow-unsandboxed]`. Results land in `showcases/results/<id>-real.{json,md}`. Report failures as they are.

## Limitations to state
Structural drift only; real-LLM quality unmeasured; container check needs Docker; tool use is a bounded JSON-action loop.
