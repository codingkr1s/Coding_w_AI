# BlockWorld 2D: developer decisions and approvals

Third showcase (large), built by Kristian with Wingman on 28 Nov 2026 after an earlier BlockWorld run (top-down view; not
part of this repository): "it should be
2D like a simple side-view Minecraft, nicer UI". Same rules as BlockWorld: Wingman develops everything; the operator
(Kristian) only answers, reviews, approves or rejects and files change requests with evidence; no hand edits to
Wingman or to the generated application. Approval rule: approve when the result matches the specification and
document the reason.

Wingman project `showcase-large-blockworld-2d`, store `showcases/blockworld2d/wingman-workspace/`, dedicated backend
on 127.0.0.1:8767. Budget: $3.00 for this project (BlockWorld used $1.50; together below Kristian's $5 ceiling),
450 calls, 15 M tokens (the 4 M default stopped BlockWorld mid-repair).

Lessons applied from the earlier BlockWorld run (all through answers and requirements, not by changing Wingman):
- Physics runs in the browser (60 fps) with server-side plausibility checks; blocks, inventory and crafting stay
  server-authoritative — real-time physics over the socket would be neither smooth nor testable.
- Simple data model (inventory = item → count; one shared world) to keep files small, because Wingman's edits
  rewrite whole files and fail on ~1,100-line files.

## P1 Requirements

| # | Decision | Reason |
|---|---|---|
| 1 | Answered Q1–Q6 | Name only, ≤4 players; hybrid authority (above); fixed 128×64 seeded side-view world, only changed blocks stored, bedrock row; instant mining within reach 5, grass→dirt, leaves→nothing; all recipes anywhere (planks, workbench, torch = 1 wood + 1 stone → 4); radial torch glow + depth darkening. |
| 2 | Answered Q7–Q9 | One shared world (seed from env var); inventory as item→count, 9-slot hotbar, key E overlay; restore position, fallback to spawn if inside a block. |
| 3 | Draft v1: 39 requirements; requested two fixes (split by the Coordinator into S1, S2), accepted both | S1: placement rejected when the cell overlaps a player ("A player is in the way") — otherwise a player could be walled in. S2 (REQ-40): torches, leaves, workbench are non-solid; grass, dirt, stone, wood, planks, bedrock solid. |
| 4 | Three AI review rounds, one fix accepted each (v4–v6) | Sync of world state on join (high); performance baseline hardware; camera clamping at world edges. Remaining: name casing on rejoin, standing on non-solid blocks — low risk. |
| 5 | **Approved requirements v6** (41 requirements, 77 acceptance criteria), $0.04 | All spec areas covered: side-view world, gravity/jump/collision, mining/placing with reach, hotbar + E overlay, three recipes, torch glow + depth darkness, multiplayer sync, persistence, nice UI. |

## P2/P3 Design

| # | Decision | Reason |
|---|---|---|
| 6 | Design v1: 17 classes, 5 sequences, 7 decisions, 0 rule errors; no browser classes in the design (no Python stand-ins) | 7 AI-review warnings were real gaps (mined/placed items never saved; spawn computed before the world is loaded; persistence not keyed by world; joins not broadcast; collapsed rejection messages). |
| 7 | "Fix design issues" on all 8 groups → v3; re-review | Fixed most; introduced 1 rule error (unknown method `PlayerService.validate_name`) caught by the checker; new gaps: recipes never sent to the client, hotbar slot↔item mapping undefined, `world_key` never set. |
| 8 | Second fix round → v4 (18 classes, 9 decisions), re-review: **0 blocking** | Remaining warnings: seed env var read (belongs in `main`), last position only saved on disconnect/actions, case-insensitive names, client-side collision (belongs in the browser client requested later). |
| 9 | **Approved design v4** | Design cost $0.10 (total $0.14). |

## P4 Code

| # | Decision | Reason |
|---|---|---|
| 10 | Code v1: 8 files (2,632 lines); **the browser client is embedded in `controllers.py`** as an HTML/JS string served by `PageController` (unlike BlockWorld, where no client was generated). Wingman's start check: **crash** — `ItemType.WOOD` does not exist | `models.py` declared lowercase enum members (`wood = "wood"`), `services.py`/`controllers.py` used `ItemType.WOOD`. Interface mismatch between generated modules. |
| 11 | Approved code with the recorded gap; **CH-1 (edit) approved**: enum members UPPER_CASE, values lowercase | Minimal consistent change. **Side effect found later:** the server serialised types with `.name`, so after CH-1 it sent "DIRT"/"AIR" while the client expects 'dirt'/'air' — fixed by CH-8. |

## P5 Tests and repairs

| # | Decision | Evidence |
|---|---|---|
| 12 | Generated 78 tests; first run 56/78, **no hang** | 12 failure groups, 2 shared causes. |
| 13 | Repair session: 2 validated repairs → 65/78; a WebSocket candidate that made the suite hang was **rejected by Wingman** | `_item_to_text` on already-string keys; CraftingService constructed without `world_key` in tests. |
| 14 | Targeted repair session on unit groups: 5 repairs → 70/78 | Test coordinates within reach/speed; one test relaxed from "exactly one dirt block below grass" to "grass on dirt, then stone below the dirt" — REQ-6 does not fix the dirt thickness (recorded as a relaxation). |
| 15 | Repair session on WebSocket groups: 2 test repairs → 72/78; code fix impossible | Session diagnosed `handle_join` correctly but "the implementation source … was not provided" (1,157-line `controllers.py` exceeds the context). |
| 16 | **CH-2 (design) approved**: send `world_state` first, then `player_joined` to the others (`broadcast(exclude=)`) | The design-change path produces targeted diffs on large files. |
| 17 | **CH-3 (edit, test)**: move test uses a valid one-step move from the real spawn | It teleported Alex to (10, 9); the server correctly rejected it and Bob waited forever (hang). |
| 18 | **CH-4 (design)**: `world_state` key `player_state` (as SEQ-1 specifies; code had `player`); embedded client adapted | Test was right, code deviated from the design. |
| 19 | **Real game bug found**: spawn inside a tree trunk (column 64: WOOD rows 16–18 above GRASS) → every move rejected, the player could never move | Found by probing the running app. **CH-5 rejected** (scanned bottom-up; y = 0 is the top row → would spawn inside bedrock). **CH-6 approved** (explicit axis direction; skip tree columns). |
| 20 | **CH-7 (edit, test)**: tests send `t` like the real client, not `timestamp` | Without `t` the server used its own clock, elapsed ≈ ms, every step "too fast" → hang. The real client sends `t`. |
| 21 | **CH-8 (design)**: wire format = lowercase enum value (`.value`) for grid, block_changed, inventory, recipes; DD-12 | Regression introduced by CH-1 (see #11); the embedded client compares with 'air'/'grass'. |
| 22 | **CH-9 (edit, test)**: mining/placing tests pick a target within 3 blocks and check the actor's reply first | Target at the reach edge (test measured from the cell, server from the body centre) → rejection sent only to the actor → hang. **75/78, no hang.** |
| 23 | Repair session on the last groups: placement test (consume the mining broadcast first), falling test (known start position) → 77/78; a candidate for the persistence test hung and was rejected by Wingman | |
| 24 | **CH-10 (edit, test)**: persistence test makes a valid step instead of teleporting to (20, 9) | **78/78.** |

## P6 Deployment and real play

| # | Decision | Evidence |
|---|---|---|
| 25 | Deployment generated and validated by Wingman ("verified") | Same false positive as in BlockWorld: plain `uvicorn` → no WebSocket in the container. |
| 26 | **CH-11 (edit)**: `uvicorn[standard]` | Container `blockworld2d-showcase` on 127.0.0.1:18766. |
| 27 | **Found: the game page was served as JSON** (`content-type: application/json`, body a quoted string) — a browser would show raw text. Not caught by 78 tests nor by the deployment check | **CH-12 (design)**: `GET /` returns `HTMLResponse` (text/html), DD-13. The requested content-type test was not written (78 tests unchanged). |
| 28 | Real browser (headless Chrome, two tabs, real key/mouse events) | Start screen, join, walking (61 fps in the foreground tab; Chrome pauses rAF in background tabs — a test-setup issue, not a game bug), Bob's tab shows Alice's move, mouse-click mining (+1 dirt in the hotbar), E overlay with inventory and three recipes; torch light underground with depth darkening. Screenshots `evidence/screenshots/01–08`. |
| 29 | Protocol E2E with two WebSocket clients: **9/9, then 4/4 after `docker restart`** | step accepted + broadcast; 30-block teleport rejected; mining (+1 item, Bob sees air); out-of-reach and bedrock rejected; torch craft 1 wood + 1 stone → 4; torch placed, Bob sees it; after restart torch, mined block, inventory and position persisted. Placement into a player: "A player is in the way" (run before the final one; in the final run the check hit "Too far away" because Alice had moved into the shaft). `evidence/e2e-2d.json`. |
| 30 | Approved deployment; mutation testing | **1 of 20 killed, 16 survived, 3 timeouts (6 %)**. |
| 31 | Maintenance reconcile code → design (enum names), approved design v9 and code v26 | All 7 phases approved. **Total cost $0.58** (135 calls, 10 cache hits). |

## Round 2: feedback after playing (28 Nov 2026, recorded from 09:33 to 11:29)

Kristian played the deployed game and asked for: more building, nicer blocks in the inventory, only one sun in the
sky (the flat white cloud ovals read as several suns), and night. Same rules: everything through Change Studio.

| # | Decision | Reason / evidence |
|---|---|---|
| 32 | **CH-13 (requirement)**: sky, single sun, fluffy clouds, 4-min day/night, night darkening, shared clock, sun/moon HUD. Plan approved | Analyst added REQ-42..REQ-49 and narrowed REQ-7; Architect added `DayPhase`, `DayNightCycle`, `WorldClock`, `time_of_day` in world_state (DD-11, DD-14). The Architect noted an arithmetic inconsistency in the request: the phase durations 150+30+60+30 s add up to 270 s, not the 4 min stated; the design follows the phase durations (270 s). Revision-guard flags (ItemType, DD-10, DD-11) checked: wording only / the new `time_of_day` key. |
| 33 | CH-13 code step **failed** after requirements v7 + design v10 were written | The targeted code change asks the model to return `controllers.py` + `models.py` + `services.py` (≈ 2,300 lines) completely in one reply; the 24 k output cap truncates it ("no JSON object found"). Same Wingman limit as in BlockWorld. Requirements/design kept (correct and approved); code done file by file below. |
| 34 | **CH-14 (edit models.py)** approved: `DayPhase`, `DayNightCycle` (pure functions, values from design v10) | Additive diff only. Code v27, 78/78. |
| 35 | **CH-15 (edit services.py)** approved: `WorldClock` with injectable `now` | Additive diff only. Code v28, 78/78. |
| 36 | **CH-16 (design, controllers.py only)** approved: `clock` in the controller, `time_of_day` in world_state, client sky (one sun with glow, moon, 60 stars, 6 fluffy drifting clouds), night overlay (max of depth and night darkness, torches still light), HUD sun/moon | Design v11 (DD-15). Code v29, 78/78, smoke passed, embedded JS passes `node --check`. Known flaw accepted and scheduled for the next change: the night overlay is also drawn over air cells, dimming moon and stars. |
| 37 | **CH-17 (requirement)**: sand/glass/bricks, collectable leaves, 10-slot hotbar (keys 1-9, 0), picture inventory and recipes, darkening corrections. Plan approved → requirements v8 (54 req., 122 AC), design v12 | Analyst: REQ-50..REQ-54 added, 9 changed; Architect: new block/item types, `sand_patches`, `ground_surface_y`, 5 recipes, DD-16..DD-19. One blocking rule finding (REQ-50 not in a use case) — fixed later (#47). |
| 38 | CH-17 code diff **rejected** (requirements/design kept) | The model returned a truncated `models.py` that would have **deleted** `BlockType`, `ItemType`, `Position`, `ActionResult`, `DayNightCycle` ("12 blocking structural differences would remain"). Same output-size limit as #33, this time silently truncated instead of failing. |
| 39 | **CH-18 (edit models.py)**, **CH-19 (edit services.py)** approved | New enums, solidity, 10-slot `Hotbar`, `ground_surface_y`; drops, two recipes, deterministic sand patches with no trees. Code v30/v31. |
| 40 | Wingman's test runs then **timed out after 120 s** on every run | Reproduced: an identical `docker run` with Wingman's flags, and Wingman's own `sandbox.run_tests` called from a separate process, both finished in about 1 s. The dedicated backend process (8767, running since the night) started no container at all: its threads were waiting on a lock. The dedicated backend was restarted (port 8767 only; 8766 and the Battleships session untouched); the next run: 78/78 in 1.3 s. A Wingman robustness issue, not an app bug. |
| 41 | **CH-20, CH-21 (edit tests)**: the three tests encoding the old requirements (9-slot hotbar, leaves drop nothing, 3 recipes) updated to REQ-21/18/23 v8 | Legitimate test changes after an approved requirement change. CH-21 had to be re-analysed (code version moved on: Wingman's optimistic version check). |
| 42 | CH-22 (design, client) **rejected** | The Architect recorded the change on `Hotbar`, so the code step would have targeted `models.py` instead of the client. Re-submitted as CH-23 bound to `PageController`. |
| 43 | CH-23 approved (design v13), code step **failed** | `controllers.py` alone had grown to 1,467 lines / 51 KB (≈940 lines embedded JS); a whole-file rewrite plus new JS exceeds the 24 k output cap. |
| 44 | **CH-24 (design, refactoring)** approved: the embedded client is moved verbatim into four string modules (`client_shell`, `client_core`, `client_render`, `client_ui`), `PageController` assembles them (DD-21) | **Verified independently: the assembled page is byte-identical** (31,966 chars) and the server part of `controllers.py` is unchanged apart from imports/docstrings. Largest module now 488 lines; every later client change fit Wingman's limits. Code v34, 78/78. |
| 45 | **CH-25..CH-28 (edits on the client modules)** approved | Constants and 10-slot order; textures for sand/bricks/glass, `drawItemIcon` reusing `drawBlock`, darkening rules (no overlay on air above the ground → no squares around trees, moon/stars undimmed); CSS tiles/badges/disabled buttons; hotbar canvases, key 0, wheel over 10 slots, picture overlay and recipes with disabled Craft, ground surface per column. Code v38, 78/78, `node --check` passes. |
| 46 | Browser check on a test container (port 18767) before deploying | 10 picture slots, counts and fading, key 0 → slot 10, 10 tiles + 5 picture recipes with enabled/disabled buttons, one sun, sunset, moon + stars at night, **no page errors**. A suspected "no darkening after opening E" was a misreading of a downscaled screenshot: pixel values show dirt 128 → 55 and stone 113 → 57 at night, and depth darkening 113 → 89. |
| 47 | Design fix "uncovered requirement" (Architect) → REQ-50 linked to UC-1; approved design v15 | World generation happens when the world is loaded on join. |
| 48 | CH-29 (continuation): "keep code" refused by Wingman because of one structural difference; **CH-30 (code → design)**: `DayNightCycle.cycle_seconds` recorded as a computed property | Design v16, 0 differences, 78/78; design and code approved (v16 / v39). |
| 49 | **CH-31 rejected**, **CH-34 rejected** (tests kind) | The Tester chose its own gaps and wrote regex checks over the JavaScript source (e.g. expects `y < groundSurface[`, the code uses a local `ground`); 2 resp. 7 would fail although the behaviour is correct in the browser. Requested Python-level tests were ignored. |
| 50 | **CH-32 (tests)** approved with 3 failing tests; repair session blocked (a candidate hung, correctly rejected by Wingman); **CH-33 (edit test file)** fixed the 3 test defects | Defects: `ws.world` (private `_world`), two wording-specific regexes. 90/90. |
| 51 | **CH-35, CH-36 (edit unit-test files)**: Python tests for REQ-44..REQ-47, REQ-50, REQ-54 (`DayNightCycle` boundaries, sun/moon/stars, gradual sky colour, darkening bounds, `WorldClock` with injected clock, sand patches deterministic/non-overlapping/away from spawn/no trees, `ground_surface_y` ignores trees) | Ran on a copy first: 102 passed. Code v43, **102/102**. |
| 52 | Deployed `blockworld2d-showcase:v4` on 18766 with the **existing world volume**; protocol E2E **9/9 + 4/4 after restart**, building E2E **4/4** (time_of_day, 5 recipes, bricks craft, brick placed from key 7 and seen by the second player); deploy approved | First E2E run 7/9 + 2/4: the check script reused the name "Alice", who was correctly restored inside last night's shaft; script now takes a name suffix. All 7 phases approved. Round-2 cost **$0.74** (project total $1.31). |
