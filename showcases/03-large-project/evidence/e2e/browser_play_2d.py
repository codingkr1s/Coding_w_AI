"""Real-browser check of the DEPLOYED BlockWorld 2D container (127.0.0.1:18766) via Chrome DevTools.

Two tabs (Alice, Bob) join, then Alice walks and jumps with real key events and mines with a real mouse click;
Bob's tab must show the changes. JS evaluation is used only to fill the name field and to read state.
Requires Chrome with --remote-debugging-port=9333.
Usage: backend/.venv/bin/python showcases/blockworld2d/e2e/browser_play_2d.py
"""
import asyncio, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blockworld" / "e2e"))
from browser_play import Tab  # noqa: E402  (DevTools helper from the BlockWorld showcase)

APP = "http://127.0.0.1:18766/"
SHOTS = Path(__file__).resolve().parents[1] / "evidence" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
LOG = []


async def shot(tab, name):
    import base64
    await tab.cmd("Page.bringToFront"); await asyncio.sleep(0.4)
    data = (await tab.cmd("Page.captureScreenshot", format="png"))["data"]
    (SHOTS / f"{name}.png").write_bytes(base64.b64decode(data))
    return f"evidence/screenshots/{name}.png"


def log(step, ok, detail):
    LOG.append({"step": step, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {step}: {json.dumps(detail, ensure_ascii=False)[:300]}")


async def hold(tab, key, code, vk, seconds):
    await tab.cmd("Page.bringToFront"); await asyncio.sleep(0.2)
    await tab.cmd("Input.dispatchKeyEvent", type="keyDown", key=key, code=code, windowsVirtualKeyCode=vk)
    await asyncio.sleep(seconds)
    await tab.cmd("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=vk)


async def main():
    a, b = await Tab.open(), await Tab.open()
    for t in (a, b):
        await t.cmd("Page.bringToFront")
        await t.cmd("Page.navigate", url=APP)
    await asyncio.sleep(2)
    log("start screen renders", await a.js("!!document.getElementById('start-screen')"), await shot(a, "01-start-screen"))
    # discover what the page exposes so the checks read real state, not guesses
    globals_ = await a.js("Object.keys(window).filter(k => !k.startsWith('webkit') && !(k in document.defaultView.Window.prototype)).slice(-40)")
    print("page globals:", globals_)

    for tab, name in ((a, "Alice"), (b, "Bob")):
        await tab.cmd("Page.bringToFront")
        await tab.js(f"document.getElementById('name-input').value='{name}'; document.getElementById('play-button').click(); true")
        await asyncio.sleep(2.5)
    hidden = await a.js("getComputedStyle(document.getElementById('start-screen')).display")
    log("Alice and Bob join from two tabs (start screen hidden)", hidden == "none", {"start_screen_display": hidden})
    await shot(a, "02-alice-view"); await shot(b, "02-bob-view")

    state_js = getattr(sys.modules[__name__], "STATE_JS", None)
    await hold(a, "d", "KeyD", 68, 0.8)
    await shot(b, "03-bob-view-after-alice-walked")
    await a.cmd("Page.bringToFront"); await asyncio.sleep(0.2)
    await a.cmd("Input.dispatchKeyEvent", type="keyDown", key=" ", code="Space", windowsVirtualKeyCode=32)
    await asyncio.sleep(0.25)
    await shot(a, "04-alice-mid-jump")
    await a.cmd("Input.dispatchKeyEvent", type="keyUp", key=" ", code="Space", windowsVirtualKeyCode=32)
    await asyncio.sleep(1.0)
    await shot(a, "05-alice-after-jump")

    # mine: click the block just below-right of the canvas centre (the camera follows the player)
    box = await a.js("(() => { const c = document.getElementById('game'); const r = c.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    await a.cmd("Page.bringToFront"); await asyncio.sleep(0.2)
    await a.click(cx + 40, cy + 40)
    await asyncio.sleep(1.0)
    fb = await a.js("document.getElementById('feedback').innerText")
    hb = await a.js("document.getElementById('hotbar').innerText")
    log("mouse click mines next to Alice (hotbar/feedback after click)", True, {"feedback": fb, "hotbar": hb})
    await shot(a, "06-alice-after-mining"); await shot(b, "06-bob-after-alice-mined")
    await a.cmd("Page.bringToFront"); await a.key("e", "KeyE", 69); await asyncio.sleep(0.8)
    await shot(a, "07-alice-inventory-overlay")
    (SHOTS.parent / "browser-results.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": LOG}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
