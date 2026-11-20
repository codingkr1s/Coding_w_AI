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
