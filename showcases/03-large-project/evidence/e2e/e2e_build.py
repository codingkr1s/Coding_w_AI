"""Protocol-level check of the round-2 building features against the DEPLOYED container (127.0.0.1:18766).

Two WebSocket clients: Builder mines stone until it holds 2, crafts bricks (2 stone -> 2 bricks), places a brick from
hotbar slot index 6 (key 7) and the watcher must receive the block change. Also checks that the recipe list has the
five recipes and that world_state carries the shared time_of_day. Observes the app only through its public interface.
Usage: backend/.venv/bin/python showcases/blockworld2d/e2e/e2e_build.py <name-suffix>
"""
import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_2d import R, act, check, inv, join, near, of  # noqa: E402  (same helpers as the main protocol check)

OUT = Path(__file__).resolve().parents[1] / "evidence" / "e2e-build.json"
SUFFIX = sys.argv[1] if len(sys.argv) > 1 else ""


async def main():
    a, sa = await join("Builder" + SUFFIX)
    b, sb = await join("Watcher" + SUFFIX)
    check("world_state carries a numeric time_of_day in [0, 270)",
          isinstance(sa.get("time_of_day"), (int, float)) and 0 <= sa["time_of_day"] < 270, {"time_of_day": sa.get("time_of_day")})
    ids = sorted(r.get("recipe_id") for r in sa["recipes"])
    check("five recipes incl. bricks and glass", ids == sorted(["planks", "workbench", "torches", "bricks", "glass"]), ids)
    grid = sa["grid"]; pos = sa["player_state"]["position"]; px, py = pos["x"], pos["y"]
    have = dict(sa["player_state"]["inventory"])
    mined = []
    for _ in range(8):
        if have.get("stone", 0) >= 2:
            break
        t = near(grid, px, py, {"stone"}, 4.5, exclude=set(mined))
        if not t:
            break
        own, _ = await act(a, {"type": "mine", "x": t[0], "y": t[1]}, [], 0.6)
        have = inv(own, have); grid[t[1]][t[0]] = "air"; mined.append(t)
    own, _ = await act(a, {"type": "craft", "recipe_id": "bricks"}, [])
    after = inv(own, have)
    check("craft bricks: 2 stone -> 2 bricks", after.get("bricks", 0) == have.get("bricks", 0) + 2
          and after.get("stone", 0) == have.get("stone", 0) - 2, {"before": have, "after": after})
    spot = near(grid, px, py, {"air"}, 3.0, exclude={(int(px), int(py)), (int(px), int(py) - 1)})
    own, (bm,) = await act(a, {"type": "place", "x": spot[0], "y": spot[1], "slot": 6}, [b])
    seen = [m for m in bm if m.get("type") == "block_changed" and (m["x"], m["y"]) == tuple(spot)]
    check("place bricks from slot 7: watcher sees a bricks block; one brick consumed",
          bool(seen) and seen[-1]["block"] == "bricks" and inv(own, after).get("bricks") == after["bricks"] - 1,
          {"spot": spot, "watcher_got": seen[:1], "got": own[:2]})
    OUT.write_text(json.dumps({"checks": R}, indent=1))
    await a.close(); await b.close()


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{sum(r['result'] == 'PASS' for r in R)}/{len(R)} passed")
