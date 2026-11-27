# Showcase (MEDIUM): Battleships, built with Wingman

A two-player, hot-seat naval strategy web game. Wingman's own agents and workflows generated it end to end:
requirements, UML design and refinement, code, tests and repairs, deployment, and a maintenance change.
Claude Code acted only as the **operator**. It answered questions, reviewed proposals and approved gates through
Wingman's HTTP API, and verified every result independently. It wrote no application code and no test code.
Wingman's own implementation was not modified during this showcase.

| | |
|---|---|
| Wingman project id | `showcase-medium-battleships` |
| Wingman instance | an isolated instance on port 8030 with its own workspace (`C:\Users\nevio\wingman-showcase-medium\workspace`), Wingman `main` at commit `5d26a51` |
| Model | `openrouter:deepseek/deepseek-v4.1-flash-1017`, the same for all 7 agents (Wingman default configuration) |
| AI usage (whole lifecycle) | 155 calls (25 served from cache), 1.30 M input / 1.37 M output tokens, **USD 0.87** |
| Final result | 33 requirements, design v6, code v21, **93/93 tests passing** (3 consecutive real Docker runs), deployment verified, maintenance change verified, gameplay 32/32 API checks and **13/13 checks through the real browser UI** |

Why an isolated instance: another session used the shared Wingman server (port 8010) at the same time. A second
server with its own `WINGMAN_WORKSPACE` and port gives full isolation: different projects, different job locks, no
startup recovery touching the other project. Nothing of the shared server was restarted or reconfigured.

---

## 1. Initial project description (submitted verbatim)

> Build Battleships, a polished, browser-based naval strategy game for two human players. Players should be able to
> place ships on their own boards, take turns attacking their opponent, and win by sinking the opposing fleet. The
> application should have a modern interactive user interface, persistent game state, and a well-structured
> architecture with a frontend, Python backend, and database. The result should be a complete, maintainable and
> enjoyable web application.

## 2. Clarification questions

The Requirements Analyst asked **10 questions in 2 rounds** (Wingman's limit is 2 rounds). The answers follow the
showcase specification: [`operator-scripts/answers_round1.json`](operator-scripts/answers_round1.json),
[`answers_round2.json`](operator-scripts/answers_round2.json). The full record is in
[`evidence/01-requirements/clarifications.json`](evidence/01-requirements/clarifications.json).

| # | Question | Answer (short) |
|---|---|---|
| Q1 | How do the players connect? | Hot seat on one device, handover screen between turns |
| Q2 | Accounts? | No accounts, display names only |
| Q3 | What persists? | Game state in SQLite; no statistics in v1 |
| Q4 | Frontend technology? | HTML/CSS/JS served by the Python REST backend; public state never reveals unhit ships |
| Q5 | Rules? | 8x8, ships 2/3/3/4/5, one shot per turn, HIT/MISS, no repeated attacks, an invalid attack keeps the turn |
| Q6 | Placement? | Click + orientation control, auto-place, rejection messages |
| Q7 | How is the player identified? | Unguessable per-player token; own fleet only with that token |
| Q8 | Resume? | Game id in the URL + stored tokens |
| Q9 | Several games? | Many in the database, one per browser at a time |
| Q10 | Mobile? | Desktop-first, usable on tablets |

## 3. Requirements (final: 33)

- The first draft had 25 requirements. Wingman's **AI requirements review** then ran 7 times. Each round, the most
  severe open finding was accepted through Wingman (review → accept → review again), which produced versions v2–v9.
  The review found, among others:
  - an attack result `SUNK`, which contradicts "valid attacks result in HIT or MISS";
  - a database uniqueness rule (`one attack per cell and game`) that would have blocked the opponent's attack on the
    same coordinates;
  - the missing handover between the two placement phases;
  - who attacks first;
  - turn passing after the winning attack.
- Final v9: 29 requirements, covering every point of the specification (overlap, out of bounds, repeated attacks, turn
  change, HIT/MISS, sinking/victory, persistence, no opponent disclosure, tokens, isolation of games, error format).
  v10 adds REQ-30–33 through the maintenance change (section 10).
- Evidence: [`evidence/01-requirements/`](evidence/01-requirements/) (v9 as approved), final list in
  [`evidence/10-final/requirements.md`](evidence/10-final/requirements.md).

## 4. UML design and refinement

- **Architect output:** design v1 has 13 classes (entities `Game`, `Player`, `Ship`, `Attack`; value `Coordinate`;
  3 enums; `GameRules`, `GameService`, `GameRepository`, `AttackRepository`, `GameController`), 5 components, 6
  sequence diagrams, and use case, class, component and deployment views. All views are rendered by PlantUML from one
  model, so they cannot contradict each other.
  [`evidence/02-design-v1/`](evidence/02-design-v1/)
- **Design Reviewer:** 20 rule checks plus an AI review. Real weaknesses were found and refined through the
  Architect (`POST /design/fix`, targeted root causes only):

| Version | Weakness (found by the reviewer) | Refinement by the Architect |
|---|---|---|
| v2 | review fixes at generation: moving a placed ship, distinct rejection messages | `move_ship`, SEQ-6, fleet-length enforcement |
| v3 | **Hidden information / turn ownership:** REQ-6 (handover) had no implementing element; SEQ-5 returned `handover_pending`, which nothing persisted. **Validation:** no rule enforced the fleet 2,3,3,4,5 | `Game.pending_handover_player_id` (persisted), `is_handover_pending()`, `GameService.confirm_handover`, `GameRules.remaining_fleet_lengths` / `validate_fleet_complete` |
| v4 | **Blocking:** SEQ-4 resolved attacks without loading the target player's ships; placement did not check the phase | `find_ships(target)` before `resolve_attack`, sunk flags persisted, phase/turn guards on placement |
| v5 | attacks possible outside the battle phase; auto-place could replace a confirmed fleet (REQ-5) | `attack` rejects outside BATTLE, `auto_place_fleet` gets the same guards as `place_ship` |

  After v4 the AI re-review reported **0 blocking findings**. The refined views are in
  [`evidence/03-design-refined/`](evidence/03-design-refined/). Every version is kept in Wingman's history
  (`.wingman/history/design/0001–0006.json`), with who changed it and why.

## 5. Architecture and technology (chosen by the Architect)

Python 3.12, FastAPI, SQLite (`sqlite3`), vanilla JavaScript ES modules, one port, Docker.

```
static/ (index.html, app.js, styles.css)  ─HTTP/JSON─▶  controllers.py (GameController, REST + error mapping)
                                                          │
                                         services.py (GameService orchestration, GameRules pure rules)
                                                          │
                                         repositories.py (GameRepository, AttackRepository, StatisticsRepository)
                                                          │
                                                       SQLite (games, players, ships, attacks, win_records)
```

`GameRules` imports no database or HTTP code (REQ-22). The public state only contains names, status, current
player, attacks and sunk ships. A player's own fleet is returned only with that player's token, and not while a
handover is pending.

## 6. Generated application code

- **Developer:** generated 11 files from design v5. It reported 17 deviations, all informational (extra error
  classes), and 0 blocking ones. The start check passed in Docker.
- **Tester:** generated 34 test files (83 tests) from the acceptance criteria. Every functional requirement has a
  test.
- **Final code (v21):** [`evidence/10-final/app/`](evidence/10-final/app/)
- **Initial version, before maintenance:** [`evidence/07-initial-snapshot/app/`](evidence/07-initial-snapshot/app/)

## 7. Real test results and the repair workflow

All runs used Wingman's Docker sandbox: no network, read-only file system, non-root user.

| Run | Result | What happened |
|---|---|---|
| 1 | blocked by the preflight | The integration tests import their helper with `from _api import …`; `_api` is not on the path |
| 2 (run anyway) | 12 passed, 6 failed, **26 modules not collected** | Real evidence of the import problem |
| after CH-1 | 72 passed / 11 failed (83 tests, 9 failure groups) | One-line Change-Studio edit in `tests/conftest.py`, proposed by the Developer, approved by the operator |
| after "Fix failing tests with AI" (7 sessions) | 79 / 4 | 5 validated repairs applied (all test corrections; details below) |
| after CH-2, CH-3 | 81 / 2 | Test helper and unit test fixtures corrected (operator diagnosis, Developer diff) |
| after CH-4, CH-5 | **83 / 0** | Real code defect: `Coordinate.label()` swapped row and column, against REQ-2 |
| after maintenance | **93 / 0** | +10 tests for REQ-30–32 |
| after CH-13 | **93 / 0**, three runs in a row | a flaky REQ-6 test fixed (it mistook the coordinate of an attack on the other board for a disclosed ship) |

**"Fix failing tests with AI".** The sessions worked one failure group at a time. Every candidate was validated on
an isolated copy against the current run. Overall:

| Outcome | Count |
|---|---|
| Validated improvements applied | 5 |
| Candidates rejected automatically for a regression | 3 |
| Candidates rejected automatically without improvement | 3 |
| Identical candidate recognised and not validated again | 1 |
| Validated "improvement" **rejected by the operator** | 1 |
| Diagnoses without an applicable change | 14 |

The rejected "improvement" made `is_fleet_destroyed` count *all* attacks when no attack targeted the fleet's owner.
The test turned green, but a fleet could then "sink" from attacks on the other board.

Each applied test correction was reviewed before approval. None removed or weakened an assertion:
- a foreign-key setup was missing;
- the player token required by the design was missing;
- a test attacked the same cell twice;
- two tests read the own board during a pending handover, which the design forbids;
- one test lacked a handover after the restart.

Repair history: [`evidence/05-tests-green/repair-history.json`](evidence/05-tests-green/repair-history.json).
Reports: [`evidence/04-tests-initial/`](evidence/04-tests-initial/) and
[`evidence/05-tests-green/`](evidence/05-tests-green/).

## 8. Deployment evidence

The DevOps agent generated a `Dockerfile` (python:3.12-slim, non-root user, `/data` volume for SQLite, HEALTHCHECK),
`docker-compose.yml`, `run.sh` and `run.ps1`. Wingman's validation then:
- built the image `wingman-showcase-medium-battleships:check`;
- started the container;
- got `GET /health → 200`.

This was done once for the initial version and once again after the maintenance change.
[`evidence/06-deployment-gameplay/`](evidence/06-deployment-gameplay/) and `08-maintenance/deploy-report-after.json`.

## 9. Gameplay: the initial game version, really played

The validated image ran as an isolated container (`127.0.0.1:18765`, its own volume). A full game was played through
the REST API the frontend uses ([`operator-scripts/play.py`](operator-scripts/play.py)). Result: **32/32 checks
passed** ([`gameplay-log.json`](evidence/06-deployment-gameplay/gameplay-log.json)).

- **Setup:**
  - create a game; a blank name is rejected;
  - a ship off the board is rejected ("Ship does not fit on the board");
  - an overlap is rejected ("Ships cannot overlap");
  - manual placement of 5 ships; the other player uses auto-place.
- **Handover and hidden information:**
  - placement handover; the own board is blocked while a handover is pending (403);
  - the public state contains no ship positions (checked field by field: only `attacks`, `sunk_ships` and the player
    list without fleets).
- **Battle:**
  - HIT and MISS;
  - turn change;
  - "It is not your turn" (403);
  - "Cell already attacked" (400, the turn is kept);
  - "Cell is outside the board".
- **Persistence:** after `docker restart` of the backend, the public state was **identical** and the own fleet still
  present.
- **End of game:**
  - played to the end: status `finished`, winner Alice, 5 sunk ships;
  - "Game is over";
  - a new game; the old game is kept.

**Through the real browser UI.** The API checks above did not cover the frontend. The first manual look at the UI
(Wingman's Run & Preview) showed that the game **could not be played in the browser**: the handover screen said
"I am Player" and failed with "Invalid player token for this game".

- **Cause:** the frontend read `pending_handover_player_id`, `current_player_id`, `winner_id`, `attacker_id` and
  `target_player_id`. The API returns names instead (`handover_player`, `current_player`, `winner`, `attacker`,
  `target`). Hits and misses were therefore never drawn either.
- **Fix:** CH-11 and CH-12 (frontend only, Developer diffs, approved).
- **Check:** a full game was then played through the UI in headless Microsoft Edge (puppeteer-core,
  [`operator-scripts/ui_play.cjs`](operator-scripts/ui_play.cjs)): start form, auto-place, ready, handovers, 112 clicks
  on the enemy board until a winner, reload of the game URL, statistics screen. Result: **13/13 checks, no JavaScript
  errors** ([`evidence/11-ui-playthrough/`](evidence/11-ui-playthrough/), with screenshots).

## 10. Maintenance request: persistent player statistics

The request was submitted verbatim through the Change Studio (CH-6, `kind: requirement`).
[`evidence/08-maintenance/`](evidence/08-maintenance/) holds the plan before approval, the requirements and design
after the change, and the diagrams.

- **Impact analysis (trace graph):** 22 confirmed, 25 direct, 63 inferred elements; 4 files. The revision guard
  flagged design elements the Architect touched beyond the request (GameService, controller, SEQ-4/5, components).
  They were reviewed and are needed: the win is credited at the end of the attack flow, and a new endpoint was added.
- **Requirements:** REQ-30 (exactly one win per game, idempotent across repeated requests and refreshes), REQ-31
  (persisted, not reset by a new game), REQ-32 (statistics screen incl. the empty state, readable without a token),
  REQ-33 (one win record per game, enforced by the database).
- **Design:** `WinRecord`, `StatisticsRepository`, UC-10, SEQ-8, DD-12.
- **Code (CH-6):** table `win_records` with `game_id UNIQUE`; the win is recorded at game end after an
  `exists_for_game` check; `GET /api/statistics`.
- **Tests:** 10 new tests ([`test_ch_6.py`](evidence/08-maintenance/test_ch_6.py)).
- **Frontend:** the impact analysis did not include `static/app.js`, so the statistics *screen* of REQ-32 was missing.
  It was added with CH-7 (Developer diff, approved).

| Check | Result |
|---|---|
| Real test run | 93/93 (83 old tests still pass) |
| Structure check | 0 design–code differences |
| Deployment | re-validated |
| Gameplay | two full games on a fresh volume, 32/32 each |
| Statistics | Alice = 1 after 5 more result requests; still 1 after a container restart; 2 after a second game (not reset) ([`statistics-checks.json`](evidence/08-maintenance/statistics-checks.json)) |

## 11. Before/after comparison

| | Before (initial version) | After (maintenance) |
|---|---|---|
| Requirements | 29 (v9) | 33 (v10) |
| Design | v5, 13 classes | v6, 15 classes (+WinRecord, StatisticsRepository), +UC-10, +SEQ-8 |
| Database | games, players, ships, attacks | + `win_records` (game_id UNIQUE) |
| API | game endpoints | + `GET /api/statistics` |
| UI | start, placement, handover, battle, game over | + statistics screen, + sunk-ship indicator |
| Tests | 83 passing | 93 passing |
| Snapshots | [`07-initial-snapshot/`](evidence/07-initial-snapshot/) | [`10-final/`](evidence/10-final/) |

## 12. Traceability and verification (Living Blueprint, Verification Engine)

Example: **REQ-4 "Reject invalid ship placement" (incl. "Ships cannot overlap")**, from Wingman's trace matrix
(`GET /trace`):

| Level | Elements |
|---|---|
| Use case | UC-2 |
| Sequence | SEQ-2 |
| Design decision | DD-2 |
| Classes / methods | `Coordinate.is_on_board`, `GameRules.validate_placement`, `GameService.place_ship`, `GameController.place_ship` |
| Code | `controllers.py`, `models.py`, `services.py` |
| Tests | `test_overlapping_ship_is_rejected`, `test_ship_off_board_is_rejected`, `test_validate_placement_rejects_overlap`, `test_validate_placement_rejects_off_board` (all passing in run v18) |
| Gameplay | "overlapping placement is rejected: HTTP 400 Ships cannot overlap" |

Verification Engine (`GET /verification`, taken at code v18, before the frontend fixes CH-11–13):
- 31 requirements verified by passing tests, 2 not applicable;
- fitness checks F1–F4 passed (all modules parse, 15 designed classes and 54 methods exist, signatures match);
- 0 structural differences.

**Mutation testing** (10 mutants, `raise → pass`): **score 0.3**. Seven mutants that remove a defensive check survived,
because the tests cover the acceptance criteria but not every internal guard. The tests are evidence for the
specified behaviour, not proof of every code path. Raw data: [`evidence/09-traceability/`](evidence/09-traceability/).

## 13. Known limitations and issues found

**Wingman platform:** documented, *not* fixed during this showcase.

1. **Preflight and test helper modules.** A test helper imported as a top-level module (`from _api import`) is
   reported as a missing third-party dependency, and the preflight keeps blocking even after the path is fixed.
   Consequence: every test run after an applied change needed "Run anyway", and the Change Studio verification
   reported `verification_failed` ("tests not run") although the tests pass.
2. **The repair session after an apply.** Because of (1), the automatic re-run after applying a repair was blocked.
   The session then stopped with "did not reduce the failing tests", since it saw no new run. Recovery used existing
   functions: run anyway, start a new session.
3. **The Change Studio bug path ignores targeted edits.** `changes.py` (`kind: bug`) still reads only `Diagnosis.files`.
   Since the diagnosis prefers `edits`, that path would get no change. It was avoided here by using `kind: edit`.
4. **Model limits.** In several repair attempts the model (deepseek-v4.1-flash) answered "insufficient evidence"
   although the prompt contained 9–16 k tokens of source. Some answers ran into the output limit. One correct
   diagnosis quoted code that does not exist, and Wingman refused it deterministically. The last 4 failures (sunk
   detection) and the label convention needed an operator diagnosis. The diffs were still produced by Wingman's
   Developer.
5. **The impact analysis missed the frontend** of the maintenance change (REQ-32 screen). It was added with CH-7.
6. **The Analyst did not turn "distinct visual indicators for sunk ships" into a requirement.** The frontend had none.
   It was added with CH-9/CH-10, after one rejected diff (CH-8) that matched sunk ships by id although the API returns
   names.
7. **REQ-33 (database uniqueness of win records)** is implemented in the schema but has no own test.
8. **Mutation score 0.3** (see section 12).
9. **Frontend and backend were generated against different contracts.** The Developer writes the modules in separate
   calls. The design contract did not fix the JSON field names of the public state, and Wingman's wiring check
   (`check_calls`) only covers Python calls. The 93 pytest tests exercise the API, not `app.js`. So a frontend that
   could not play the game passed every automated check. Only looking at the running UI revealed it (fixed with CH-11
   and CH-12).

**Operator interventions:** listed in the order they happened.

| Change | What the operator did |
|---|---|
| CH-1 | path for the test helper |
| CH-2 | `sunk_cells` reads coordinate labels |
| CH-3 | unit test fixtures |
| CH-4, CH-5 | label convention per REQ-2 |
| CH-7 | statistics screen |
| CH-9, CH-10 | sunk indicator |
| CH-11, CH-12 | frontend uses the field names the API really returns |
| CH-13 | flaky REQ-6 test |

- Each of these was a written developer request. Wingman's Developer produced the diff, and the operator reviewed
  and approved it.
- The per-project budget (not the global configuration) was raised from 150 to 300 calls; the USD limit stayed at 3.
- Every approval was given by the operator after review, at Wingman's real gates.

## 14. Reproduction

1. **Start an isolated Wingman.** Use Wingman `main` ≥ `5d26a51` and a `.env` with an OpenRouter key.
   ```powershell
   $env:WINGMAN_WORKSPACE = "C:\path\to\own\workspace"
   cd backend; .\.venv\Scripts\python.exe -m uvicorn wingman.main:app --port 8030
   ```
2. **Drive the lifecycle.** Use the UI on `http://localhost:8030` or the operator scripts in
   [`operator-scripts/`](operator-scripts/):
   - `wm.py`: API calls and waiting
   - `review_loop.py`: requirements review
   - `cycle.py` + `watch_session.py`: test runs and "Fix failing tests with AI"
   - `change.py`: Change Studio
   - `play.py` + `stats_check.py`: gameplay

   AI answers differ between runs, so a re-run produces a different but comparable project.
3. **Run the generated game without Wingman** (from [`evidence/10-final/app/`](evidence/10-final/app/)):
   ```bash
   docker build -t battleships . && docker run -p 8000:8000 -v battleships-data:/data battleships
   # open http://localhost:8000
   ```
4. **Run its tests:** `pip install fastapi uvicorn httpx pytest && python -m pytest tests` (from the app folder).

The project itself stays in the isolated workspace. It contains the full version history, the chat with every
agent, and the LLM call log in `.wingman/`.
