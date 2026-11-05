# Validation report (independent QA pass)

Branch `feat/wingman-end-to-end-nevio`. Evidence level used throughout:
**V-mock** verified with the mock LLM (real writer, AST, trace, pytest execution) / **V-real-LLM** with a real model /
**V-run** observed in a real application, container or browser run / **Implemented** only / **Blocked** / **Failing**.

## 1. Executive summary

- The P1-P7 lifecycle is **V-mock** end to end: it runs through the HTTP API, with real file writing, AST conformance and drift
  detection, trace graph, and real pytest execution of the generated tests (in the explicitly labelled unsandboxed runner).
- Nothing is **V-real-LLM**. No `.env`/API key exists on this machine and no API spend was authorised. Real LLM quality for
  code, tests and designs is **unknown**.
- Nothing is **V-run** for Docker or the browser: the Docker daemon is stopped (Docker Desktop is installed, service `com.docker.service`
  stopped; I did not start it) and the Chrome extension is not connected. The sandbox isolation properties are therefore
  **asserted in code and by command-line tests, not observed**.
- This pass found and fixed **7 real defects** (section 9), each with a regression test. Four of them were integration bugs
  that the mock happy path hid: chat "approve" approved the wrong phase, re-approvals reset phases that already had results,
  hand-edited approved code stayed "approved", and an empty proposal was presented as a result.
- Biggest remaining risks: (1) real-model output quality and structured-output size limits are untested; (2) the Docker sandbox has
  never executed; (3) the UI has never been opened.

## 2. Tests executed

All runs in a clean virtualenv (global Python lacks `pytest-asyncio`, so the suite does not run there) with
`PYTHONPATH=backend`; Python 3.12, google-genai 2.34.0, anthropic 2.5.0.

| Command | Result |
|---|---|
| Baseline, start of this pass: `cd backend && python -m pytest -q --durations=15` | 122 passed, 9 skipped, 170.6 s |
| After fixes, targeted: `pytest tests/test_lifecycle.py tests/test_codetools.py tests/test_e2e_http.py` | 52 passed, 1 skipped, 148 s |
| Final full run (after all fixes) | **129 passed, 11 skipped, 0 failed, 200.9 s** |
| `cd frontend && npm run typecheck` / `npm run build` | pass / pass (chunk-size warning only) |

Skipped tests: 3 `test_uml` (need a PlantUML server), 7 `test_gemini_live` (opt-in, need
key + `WINGMAN_LIVE_TESTS=1`; 2 of them added in this pass), 1 symlink test (not available on this Windows setup). None of the skips hides a failing assertion; the
live Gemini tests have never run.

**Slow suite.** The earlier 602 s run was a one-off: re-running gave 170 s. Measured cause of the baseline cost: with no PlantUML server
every design save tries to render 5-6 diagrams and each failed attempt costs ~2.3 s (measured: one render = 2.34 s), so each workflow
test spends 5-12 s there. The 602 s outlier was not reproduced and its cause is **unknown** (machine contention is likely, not proven).
Starting the PlantUML container (or a test-level stub renderer) would cut the suite time substantially; not changed.

**False-positive review.** I read the new assertions for tautologies. Findings: the generated TaskFlow tests are real (the mutation test
proves they fail when a validation is removed). Weak spots: `test_unrequested_design_removals_are_flagged` and the schema-keyword test check
shape, not model quality; the impact test asserts only presence of node types. The mock `tester.diagnose` restores the reference file
by diffing the files shown to it, so the mutation test proves the *workflow* (detect, propose, apply, re-run), not diagnosis quality.

## 3. Docker verification: **Blocked**

`docker version` -> cannot connect to `dockerDesktopLinuxEngine`. Not verified: image build (`infra/sandbox`), test execution in the
container, timeout kill, memory/pids limits, `--network none`, non-root user, read-only root, junit collection on a Windows bind mount,
deployment image build and health probe. What *is* verified: the exact `docker run` argument list (no `--privileged`, no socket mount,
single mount of a temp copy, all limits present), refusal to run without Docker (`unavailable`, phase `blocked`), and that the only
other runner needs `WINGMAN_ALLOW_UNSANDBOXED=1` and labels reports `local-unsandboxed`.

To verify when Docker runs (needs your go-ahead to start Docker Desktop and pull `python:3.12-slim`):
1. `docker build -t wingman-sandbox:1 infra/sandbox`
2. Run showcase 1 with `--mock` (no `--allow-unsandboxed`): `runner` must say `docker`.
3. Probe isolation: `docker run --rm --network none ... wingman-sandbox:1 python -c "import urllib.request; urllib.request.urlopen('http://1.1.1.1', timeout=3)"` must fail; `id -u` must print 65534; `touch /x` must fail (read-only root); an infinite loop must be killed at 120 s.
Likely first-run risks: Windows path quoting for the `-v` mount, uid 65534 writing the junit file into the mounted copy.

## 4. Frontend verification

- Verified: TypeScript typecheck and production build; API client types match the backend response shapes by reading both sides.
- **Not verified in a browser** (extension not connected). Manual checklist: `docs/BROWSER_CHECKLIST.md` (20 steps).
- Defect found by code review and fixed: a background SSE event reset an open edit draft in the code editor.
- Known UI limits: `window.prompt` is used for the approve-with-override reason; no frontend unit tests.

## 5. Gemini readiness

- Key is read from `GEMINI_API_KEY` (never printed); none is configured here; `models.toml` still defaults to Anthropic/Ollama, so Gemini
  is used only after you edit a chain.
- Schema sizes after `strict_schema()` (measured): RouteDecision 0.4 kB, RequirementsDoc 1.7 kB, **DesignModel 7.5 kB, depth 12, 77
  properties**, DesignRevision 7.7 kB/depth 14, ModuleOutput 1.2 kB, TestSuite 0.5 kB, Diagnosis 1.1 kB. Whether Gemini accepts the
  DesignModel schema natively is **unknown**; the provider falls back to prompted JSON on a 400.
- Prepared live tests (skipped by default): text, simple schema, RouteDecision, RequirementsDoc, DesignModel (P2), ClarificationRound with the
  real analyst prompt (P1), and a DesignRevision that must add a decision and remove nothing unrequested (P3).
  Run: `cd backend && WINGMAN_LIVE_TESTS=1 python -m pytest tests/test_gemini_live.py -m gemini_live -v -s`. Cost: small (one Flash-Lite call
  each, the DesignModel/revision calls the largest). **Needs your authorisation to run.**
- Other unverified points: thinking-level names per model, token accounting with thinking tokens, price table (copied from the pricing
  page on 2026-11-05, summarised by a small model).

## 6. P1-P7 verification matrix

| Phase | Evidence | What is NOT proven |
|---|---|---|
| P1 | V-mock (existing tests) | real question quality |
| P2 | V-mock; diagrams need PlantUML (3 tests skipped here) | rendering in this environment; real design quality/size |
| P3 | V-mock; collateral-removal guard unit-tested | revisions by a real model keeping unrelated elements |
| P4 | V-mock: files from design, hash manifest, conformance, conflicts, override gate; sanitize/traversal tests | real code matching the design; layer prompts on real models |
| P5 | V-mock: tests run by real pytest (unsandboxed runner), mutation -> diagnose -> apply -> green, unavailable-sandbox state | Docker run; real diagnosis; tests written by a real model |
| P6 | V-mock: files rendered, static checks | `docker build`, container start, health probe |
| P7 | V-mock: drift kinds, code->design, design->code (scripted Developer), change request + impact, history, restart recovery | `design_to_code` with a real model; behaviour drift (not detected by design) |

## 7. C1-C7 evidence

| Criterion | Implemented | V-mock | V-real-LLM | V-run | Weakest point |
|---|---|---|---|---|---|
| C1 phases | P1-P7 | yes | no | no | P6 never built a container |
| C2 alignment | stale/propagation, drift both ways, impact | yes | no | no | structural only; test regeneration after changes is manual |
| C3 usability | 4 new workspaces, gates, banners | build only | n/a | **no browser** | never opened |
| C4 agents/docs | 7 agents, router, bounded tools, docs | yes | no | no | tool loop is JSON actions, workflows fixed in code |
| C5 dev <-> code | viewer/editor, trace, guarded writer, drift | yes | no | no | name-based symbol matching |
| C6 showcases | 3 scenarios + runner | 1 mock run (canned) | **none** | none | mock output ignores the idea; 2 and 3 not run |
| C7 quality | gates and checks | yes | **no** | no | real output quality unmeasured |

## 8. Showcase readiness

- Fixed in this pass: showcase 1 was a generic web task manager; it is now a **CLI** task manager as required (the mock run still
  returns the canned web TaskFlow and says so). Each scenario now has explicit `checkpoints` to tick off after a real run.
- All three scenarios include tests, deployment and a maintenance change through `scripts/run_showcase.py`; the runner records
  failures instead of stopping.
- Gaps: scenario 3's external shipping provider is an adapter configured by environment variables; tests must use a fake (no real
  endpoint exists). The runner's deliberate defect only works if the generated service layer contains a `raise ...Error(...)` line.
- No real run has happened. Reproduce with `cd backend && python ../scripts/run_showcase.py ../showcases/0N-*.json`
  (spends credits, needs Docker for isolated tests). The runner refuses to run without a configured provider and never labels a
  mock run as real.

## 9. Bugs discovered and fixed (each with a regression test)

1. **Chat "approve" always approved the design** (root cause: `_message` used `"design"` whenever requirements were approved). It now approves the
   phase that is waiting in `review`. Test: `test_chat_approval_targets_the_phase_that_is_waiting`.
2. **Re-approving a phase reset downstream phases that already had results** (approve design reset code to "ready to generate"; approve code
   reset tests to "active"; same for tests/deploy). Now a downstream phase is only activated if it is `locked`; design re-approval marks existing
   code stale only if it came from an older design. Tests: `test_change_request_shows_impact_before_propagating`, `test_hand_edit_of_approved_code_...`.
3. **Hand-edited approved code stayed "approved"** and tests/deploy could be regenerated from it unseen. It now returns to `review`; accepting the
   edit into the design approves it again. Test: `test_hand_edit_of_approved_code_returns_it_to_review_until_reconciled`.
4. **An empty "update code from design" result was shown as a proposal** ("Update 0 file(s)"). The user is now told that the Developer returned
   nothing and the differences remain. Test: `test_empty_developer_proposal_is_reported_not_presented_as_a_result`.
5. **`sanitize_path` used `lstrip("./")`**, which turned `../x.py` into `x.py` and `.env` into `env` (silent path rewriting; the writer was a second
   barrier). Now only a leading `./` is removed, so traversal is rejected. Test: `test_sanitize_path_does_not_turn_traversal_into_a_valid_path`.
6. **Code editor lost an open draft on any background event.** Fixed in `CodeView.tsx` (no automated test; covered by the browser checklist, step 5).
7. **Type spellings (`List[str]` vs `list[str]`) would have counted as signature drift** with typical LLM code. Normalised.
   Test: `test_typing_aliases_are_not_signature_drift`.

Also added (not a bug): a warning when generated code imports a package the test sandbox does not provide
(`unavailable_imports`), because under `--network none` this fails every test; test `test_imports_the_sandbox_cannot_satisfy_are_reported`.

**The two "remaining drift" items from the mock showcase** (`class:Priority` missing, `TaskService.create_task` signature differs) were
**expected**: the design had been revised by the mock Architect to include a `Priority` class and a `priority` parameter, but the mock
Developer has no fixture for `developer.revise` and returned no files, so the code could not follow. The drift detector was right and
the reconciliation workflow was misleading (bug 4). The real `design_to_code` path is now covered by a scripted-Developer test:
proposal -> diff -> apply -> drift cleared, unrelated files byte-identical, history entry written, tests marked stale.

## 10. Remaining risks (ordered)

1. Real-LLM behaviour of all agents (structured-output size/limits, conformance of generated code, test quality) is unknown.
2. Docker sandbox and container verification have never executed; Windows mount and uid details are the likely first failures.
3. UI never opened in a browser.
4. Only one design-to-code path is exercised, with a scripted Developer; behaviour drift inside method bodies is not detected at all.
5. After a requirement change, regenerating tests is a manual step; hand edits to test files conflict with regeneration (by design).
6. Whole-model design revisions can still silently alter unrelated attributes (the guard only reports removed elements).
7. No authentication on the API; prompt injection through project text is unfiltered.
8. Suite is slow without a PlantUML server (2.3 s per failed render).

## 11. Next actions (need your decision)

1. Authorise starting Docker Desktop so I can build the sandbox and run the isolation probes of section 3.
2. Authorise the live Gemini tests (and tell me which model to use), or add `GEMINI_API_KEY` to `.env` and run them yourself.
3. Walk through `docs/BROWSER_CHECKLIST.md` (or connect the Chrome extension so I can).
4. Run showcases 1-3 for real; keep failures.
5. Decide whether to start the PlantUML container for the test suite.

## 12. Instructions for GoldKiwi

- Review order for this pass: `lifecycle.py` (`_message` approve routing is in `orchestrator.py`), `tools/codegen.py` (`sanitize_path`,
  `unavailable_imports`), `tools/pyast.py` (`norm_type`), `CodeView.tsx`, then the new regression tests at the end of `tests/test_lifecycle.py`
  and `tests/test_codetools.py`.
- Behaviour changes to be aware of: downstream phases are no longer reset by re-approval; approved code goes back to `review` after a
  hand edit; chat "approve" targets the first phase in `review` (requirements, design, code, tests, deploy).
- Do not merge before section 3 and at least showcase 1 have been run for real.
