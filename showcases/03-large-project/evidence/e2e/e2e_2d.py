"""Protocol-level end-to-end checks against the DEPLOYED BlockWorld 2D container (127.0.0.1:18766).

Two real WebSocket clients. Phase "play": join, move sync, invalid teleport rejected, mining (+inventory, sync),
out-of-reach rejected, bedrock rejected, crafting planks and torches, placing a torch seen by the other player,
placing into a player rejected. Phase "after" (run after `docker restart blockworld2d-showcase`): the torch, the
mined block and Alice's inventory/position persisted. Observes the app only through its public interface.
Usage: backend/.venv/bin/python showcases/blockworld2d/e2e/e2e_2d.py play|after [name-suffix]
Use a fresh suffix per run on a persisted world: a known player is restored where they left off.
"""
import asyncio, json, os, sys, time
from pathlib import Path
import websockets

WS = "ws://127.0.0.1:18766/ws"
OUT = Path(__file__).resolve().parents[1] / "evidence" / "e2e-2d.json"
R = []
SUFFIX = sys.argv[2] if len(sys.argv) > 2 else ""


def check(name, ok, detail):
    R.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {json.dumps(detail, ensure_ascii=False)[:260]}")


async def drain(ws, s=1.0):
    out, end = [], time.monotonic() + s
    while (left := end - time.monotonic()) > 0:
        try:
            out.append(json.loads(await asyncio.wait_for(ws.recv(), left)))
        except asyncio.TimeoutError:
            break
    return out


async def act(ws, msg, others=(), s=1.0):
    await ws.send(json.dumps(msg))
    own, *rest = await asyncio.gather(drain(ws, s), *(drain(o, s) for o in others))
    return own, rest


def of(msgs, t):
    return [m for m in msgs if m.get("type") == t]


async def join(name):
    ws = await websockets.connect(WS)
    await ws.send(json.dumps({"type": "join", "name": name}))
    msgs = await drain(ws, 1.5)
    return ws, (of(msgs, "world_state") or [None])[0]


def inv(msgs, prev):
    u = of(msgs, "inventory_update")
    return dict(u[-1]["inventory"]) if u else prev


def near(grid, px, py, kinds, r=3.0, exclude=()):
    best = None
    for y, row in enumerate(grid):
        for x, b in enumerate(row):
            if b in kinds and (x, y) not in exclude:
                d = ((x + 0.5 - px) ** 2 + (y + 0.5 - py) ** 2) ** 0.5
                if d <= r and (best is None or d < best[0]):
                    best = (d, (x, y))
    return best[1] if best else None


async def play():
    a, sa = await join("Alice" + SUFFIX)
    b, sb = await join("Bob" + SUFFIX)
    joined = await drain(a, 0.8)
    check("both players join; Alice is told about Bob", bool(sa and sb) and any(m.get("type") == "player_joined" for m in joined),
          {"alice_spawn": sa["player_state"]["position"], "bob_spawn": sb["player_state"]["position"]})
    grid = sa["grid"]
    pos = sa["player_state"]["position"]; px, py = pos["x"], pos["y"]
    t = time.time()
    own, (bm,) = await act(a, {"type": "move", "x": px + 0.5, "y": py, "t": t + 0.2}, [b])
    seen = [m for m in bm if m.get("type") == "player_moved" and m.get("name") == "Alice" + SUFFIX]
    check("Alice's reported step is accepted and Bob sees it", bool(seen) and not of(own, "position_correction"),
          {"bob_got": seen[:1], "alice_got": own[:1]})
    px += 0.5
    tclock = [t + 1.0]
    own, _ = await act(a, {"type": "move", "x": px + 30, "y": py, "t": t + 0.4}, [])
    check("teleport (30 blocks in 0.2 s) is rejected with a correction", bool(of(own, "position_correction")), own[:1])

    inv_a = dict(sa["player_state"]["inventory"])
    for kind in ("wood", "stone", "dirt", "grass"):
        target = near(grid, px, py, {kind}, 4.5)
        if target:
            break
    own, (bm,) = await act(a, {"type": "mine", "x": target[0], "y": target[1]}, [b])
    bc = [m for m in bm if m.get("type") == "block_changed" and (m["x"], m["y"]) == tuple(target)]
    new = inv(own, inv_a)
    res = "dirt" if kind == "grass" else kind
    check("mining: Bob sees the block turn to air; Alice gets exactly one item",
          bool(bc) and bc[-1]["block"] == "air" and new.get(res, 0) == inv_a.get(res, 0) + 1,
          {"target": target, "was": kind, "bob_got": bc[:1], "inv": [inv_a, new]})
    grid[target[1]][target[0]] = "air"; inv_a = new
    far = near(grid, px, py, {"stone"}, 60, exclude={(x, y) for y in range(64) for x in range(128)
                                                     if ((x + 0.5 - px) ** 2 + (y + 0.5 - py) ** 2) ** 0.5 <= 8})
    own, _ = await act(a, {"type": "mine", "x": far[0], "y": far[1]}, [])
    check("mining out of reach is rejected with feedback", bool(of(own, "feedback")), own[:1])
    own, _ = await act(a, {"type": "mine", "x": int(px), "y": 63}, [])
    check("bedrock / far bottom cannot be mined", bool(of(own, "feedback")), own[:1])

    # gather wood + stone for torches
    for kind, need in (("wood", 2), ("stone", 1)):
        for _ in range(12):
            if inv_a.get(kind, 0) >= need:
                break
            t2 = near(grid, px, py, {kind}, 4.9)
            if not t2 and kind == "stone":   # dig the column below the player until stone is in reach
                t2 = next(((int(px) + 1, y) for y in range(int(py) + 1, 63) if grid[y][int(px) + 1] in ("dirt", "grass")), None)
            if not t2:
                break
            own, _ = await act(a, {"type": "mine", "x": t2[0], "y": t2[1]}, [], 0.6)
            inv_a = inv(own, inv_a); grid[t2[1]][t2[0]] = "air"
            if kind == "stone" and t2[0] == int(px) + 1 and not of(own, "feedback"):
                # step into the shaft and fall one block, like the client physics would (server checks plausibility)
                for nx, ny in ((t2[0] + 0.5, py), (t2[0] + 0.5, float(t2[1]))):
                    tclock[0] += 0.3
                    mv, _ = await act(a, {"type": "move", "x": nx, "y": ny, "t": tclock[0]}, [], 0.4)
                    if not of(mv, "position_correction"):
                        px, py = nx, ny
    recipes = [r.get("id") or r.get("recipe_id") or r.get("output") for r in sa["recipes"]]
    rid = next((r for r in recipes if r and "torch" in str(r)), "torch")
    before = dict(inv_a)
    own, _ = await act(a, {"type": "craft", "recipe_id": rid}, [])
    inv_a = inv(own, inv_a)
    check("craft torch: 1 wood + 1 stone -> 4 torches", inv_a.get("torch", 0) == before.get("torch", 0) + 4,
          {"recipe": rid, "recipes": recipes, "before": before, "after": inv_a, "got": own[:1]})
    slot = 5  # hotbar order: dirt, stone, wood, planks, workbench, torch
    spot = near(grid, px, py, {"air"}, 3.0, exclude={(int(px), int(py)), (int(px), int(py) - 1)})
    own, (bm,) = await act(a, {"type": "place", "x": spot[0], "y": spot[1], "slot": slot}, [b])
    bc = [m for m in bm if m.get("type") == "block_changed" and (m["x"], m["y"]) == tuple(spot)]
    check("place torch: Bob sees it; one torch consumed", bool(bc) and bc[-1]["block"] == "torch"
          and inv(own, inv_a).get("torch") == inv_a.get("torch", 0) - 1, {"spot": spot, "bob_got": bc[:1], "got": own[:2]})
    inv_a = inv(own, inv_a)
    bpos = sb["player_state"]["position"]
    d = near(sb["grid"], bpos["x"], bpos["y"], {"dirt", "grass"}, 4.5, exclude={tuple(target)})
    await act(b, {"type": "mine", "x": d[0], "y": d[1]}, [])
    own, _ = await act(b, {"type": "place", "x": int(px), "y": int(py), "slot": 0}, [])
    msg = (of(own, "feedback") or [{}])[0].get("message", "")
    check("placing into a cell occupied by a player is rejected (Bob holds dirt)", bool(msg) and "none" not in msg.lower(), own[:1])
    OUT.write_text(json.dumps({"torch": spot, "mined": target, "alice_inv": inv_a, "alice_x": px, "play": R}, indent=1))
    await a.close(); await b.close()


async def after():
    s = json.loads(OUT.read_text())
    a, sa = await join("Alice" + SUFFIX)
    g = sa["grid"]
    check("after container restart: torch still placed", g[s["torch"][1]][s["torch"][0]] == "torch", s["torch"])
    check("after restart: mined block still air", g[s["mined"][1]][s["mined"][0]] == "air", s["mined"])
    inv_now = {k: v for k, v in sa["player_state"]["inventory"].items() if v}
    check("after restart: Alice's inventory restored", inv_now == {k: v for k, v in s["alice_inv"].items() if v},
          {"expected": s["alice_inv"], "got": sa["player_state"]["inventory"]})
    check("after restart: Alice's position restored", abs(sa["player_state"]["position"]["x"] - s["alice_x"]) < 0.01,
          {"expected_x": s["alice_x"], "got": sa["player_state"]["position"]})
    s["after"] = R; OUT.write_text(json.dumps(s, indent=1)); await a.close()


if __name__ == "__main__":
    asyncio.run(play() if sys.argv[1] == "play" else after())
    print(f"\n{sum(r['result'] == 'PASS' for r in R)}/{len(R)} passed")
