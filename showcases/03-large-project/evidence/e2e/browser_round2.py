"""Real-browser check of round 2 (sky, day/night, new blocks, picture inventory) via Chrome DevTools.

Joins one player, mines and places with real mouse/key events, opens the E overlay and takes screenshots by day,
at sunset and at night. The world clock starts with the server, so the timing is taken from the container start.
JavaScript evaluation is only used to fill the name field and to read DOM state; page errors are collected.
Requires Chrome with --remote-debugging-port=9333.
Usage: backend/.venv/bin/python showcases/blockworld2d/e2e/browser_round2.py <app-url> <container-name> <prefix>
"""
import asyncio, base64, json, subprocess, sys, time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blockworld" / "e2e"))
from browser_play import Tab, ids  # noqa: E402  (DevTools helper from the BlockWorld showcase)

APP, CONTAINER, PREFIX = sys.argv[1], sys.argv[2], sys.argv[3]
SHOTS = Path(__file__).resolve().parents[1] / "evidence" / "screenshots"
LOG, ERRORS = [], []


class ErrTab(Tab):
    async def cmd(self, method, **params):  # same as Tab.cmd, but keeps page exceptions instead of dropping events
        i = next(ids)
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("method") == "Runtime.exceptionThrown":
                ERRORS.append(msg["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:300])
            if msg.get("id") == i:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})


def log(step, ok, detail):
    LOG.append({"step": step, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {step}: {json.dumps(detail, ensure_ascii=False)[:300]}")


async def shot(tab, name):
    await tab.cmd("Page.bringToFront"); await asyncio.sleep(0.5)
    data = (await tab.cmd("Page.captureScreenshot", format="png"))["data"]
    (SHOTS / f"{PREFIX}-{name}.png").write_bytes(base64.b64decode(data))
    return f"evidence/screenshots/{PREFIX}-{name}.png"


def server_age():
    started = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", CONTAINER], capture_output=True,
                             text=True).stdout.strip()
    t0 = datetime.fromisoformat(started[:26].rstrip("Z") + "+00:00").timestamp()
    return time.time() - t0


async def wait_cycle(target):
    """Wait until the server clock is `target` seconds into the 270 s cycle."""
    now = server_age() % 270
    delay = (target - now) % 270
    print(f"waiting {delay:.0f}s for cycle time {target}s")
    await asyncio.sleep(delay)


async def main():
    tab = await ErrTab.open()
    await tab.cmd("Runtime.enable")
    await tab.cmd("Page.bringToFront")
    await tab.cmd("Page.navigate", url=APP)
    await asyncio.sleep(2)
    await tab.js("document.getElementById('name-input').value='Kristian'; document.getElementById('play-button').click(); true")
    await asyncio.sleep(2.5)
    slots = await tab.js("[...document.querySelectorAll('#hotbar .slot')].map(s => [s.querySelector('.key').innerText, s.title, s.querySelector('canvas') ? 'canvas' : 'none'])")
    log("hotbar has 10 picture slots (keys 1-9, 0)", len(slots or []) == 10 and all(s[2] == "canvas" for s in slots), slots)
    log("day view", True, await shot(tab, "01-day"))

    box = await tab.js("(() => { const r = document.getElementById('game').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    cx, cy, ts = box[0] + box[2] / 2, box[1] + box[3] / 2, box[2] / 40
    for dx, dy in ((1, 1), (2, 1), (-1, 1), (-2, 1), (1, 2), (2, 2), (-1, 2), (-2, 2), (1, 3), (-1, 3)):
        await tab.click(cx + dx * ts, cy + dy * ts); await asyncio.sleep(0.25)
    counts = await tab.js("[...document.querySelectorAll('#hotbar .slot')].map(s => s.title + ':' + s.querySelector('.count').innerText + (s.classList.contains('empty') ? '(faded)' : ''))")
    log("mining fills hotbar counts; empty slots faded", any(":0(faded)" in c for c in counts) and any(c.split(":")[1][0] != "0" for c in counts), counts)
    await tab.key("1", "Digit1", 49)
    await tab.click(cx + 2 * ts, cy - 2 * ts, button="right"); await asyncio.sleep(0.5)
    await tab.key("0", "Digit0", 48)
    active = await tab.js("[...document.querySelectorAll('#hotbar .slot')].findIndex(s => s.classList.contains('active'))")
    log("key 0 selects the tenth slot (leaves)", active == 9, {"active_index": active})
    log("after mining and placing", True, await shot(tab, "02-mined-placed"))

    await tab.key("e", "KeyE", 69); await asyncio.sleep(0.8)
    tiles = await tab.js("[...document.querySelectorAll('#overlay-items .tile')].map(t => t.innerText.replace(/\\n/g, ' '))")
    rec = await tab.js("[...document.querySelectorAll('#overlay-recipes .recipe')].map(r => [r.querySelectorAll('canvas').length, r.querySelector('button').disabled])")
    log("E overlay: 10 picture tiles and 5 picture recipes with enable/disable", len(tiles or []) == 10 and len(rec or []) == 5, {"tiles": tiles, "recipes": rec})
    log("inventory overlay", True, await shot(tab, "03-inventory"))
    await tab.key("e", "KeyE", 69); await asyncio.sleep(0.5)

    await wait_cycle(168)
    log("sunset", True, await shot(tab, "04-sunset"))
    await wait_cycle(215)
    log("night", True, await shot(tab, "05-night"))
    log("no JavaScript errors on the page", not ERRORS, ERRORS[:5])
    (SHOTS.parent / f"browser-{PREFIX}.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                                                     "app": APP, "steps": LOG}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
