"""HTML shell for the BlockWorld 2D single-page client.

The markup is kept verbatim from the original single-string page so the
served page stays byte-for-byte identical.  PageController concatenates this
shell with the three JavaScript modules and the closing tags.

[wingman: component:GameClient DD-21]
"""

CLIENT_SHELL_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>BlockWorld 2D</title>
<style>
  html, body { margin: 0; padding: 0; height: 100%; overflow: hidden; background: #000; font-family: system-ui, sans-serif; }
  #game { display: block; width: 100vw; height: 100vh; image-rendering: pixelated; }
  .hidden { display: none !important; }
  #start-screen { position: fixed; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px; background: linear-gradient(#3f7fd0, #bfe6ff); color: #10233d; }
  #start-screen h1 { font-size: 48px; margin: 0; letter-spacing: 2px; }
  #start-screen input { font-size: 20px; padding: 10px 14px; border-radius: 8px; border: 2px solid #10233d; width: 260px; }
  #start-screen button { font-size: 20px; padding: 10px 28px; border-radius: 8px; border: 2px solid #10233d; background: #5aa832; color: #fff; cursor: pointer; }
  #start-error { color: #a11212; min-height: 24px; font-weight: 600; }
  #hotbar { position: fixed; bottom: 12px; left: 50%; transform: translateX(-50%); display: flex; gap: 6px; }
  .slot { position: relative; width: 56px; height: 56px; background: #00000066; border: 2px solid #ffffff55; border-radius: 6px; display: flex; align-items: center; justify-content: center; }
  .slot.active { border-color: #ffd54a; box-shadow: 0 0 10px #ffd54a; }
  .slot .icon { width: 40px; height: 40px; image-rendering: pixelated; }
  .slot.empty .icon { opacity: 0.35; }
  .slot .count { position: absolute; right: 4px; bottom: 2px; color: #fff; font-size: 13px; font-weight: 700; text-shadow: 1px 1px 0 #000; background: rgba(0,0,0,0.6); padding: 0 4px; border-radius: 8px; }
  .slot .key { position: absolute; left: 4px; top: 2px; color: #ffffffaa; font-size: 11px; }
  #overlay { position: fixed; inset: 0; background: #000000cc; color: #fff; display: flex; align-items: center; justify-content: center; gap: 40px; }
  #overlay .panel { background: #1b2430; border: 2px solid #ffffff33; border-radius: 10px; padding: 18px 22px; min-width: 260px; }
  #overlay h2 { margin: 0 0 12px; font-size: 20px; }
  #overlay .row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 4px 0; font-size: 15px; }
  #overlay button { background: #5aa832; color: #fff; border: none; border-radius: 6px; padding: 4px 12px; cursor: pointer; }
  #overlay-items { display: grid; grid-template-columns: repeat(5, 64px); gap: 8px; }
  .tile { position: relative; display: flex; flex-direction: column; align-items: center; background: #00000055; border: 1px solid #ffffff33; border-radius: 6px; padding: 6px 2px; font-size: 11px; }
  .tile canvas { width: 48px; height: 48px; image-rendering: pixelated; }
  .tile.empty canvas { opacity: 0.35; }
  .tile .count { position: absolute; right: 3px; top: 3px; background: rgba(0,0,0,0.6); border-radius: 8px; padding: 0 4px; font-weight: 700; }
  .recipe { display: flex; align-items: center; gap: 6px; padding: 6px 0; }
  .recipe canvas { width: 32px; height: 32px; image-rendering: pixelated; }
  .recipe .arrow { margin: 0 4px; opacity: 0.8; }
  #overlay button:disabled { background: #555; color: #aaa; cursor: not-allowed; }
  #feedback { position: fixed; top: 24px; left: 50%; transform: translateX(-50%); color: #fff; background: #000000aa; padding: 8px 18px; border-radius: 8px; font-size: 16px; opacity: 0; transition: opacity 0.2s; pointer-events: none; }
  #feedback.show { opacity: 1; }
</style>
</head>
<body>
<canvas id="game"></canvas>
<div id="hotbar" class="hidden"></div>
<div id="feedback"></div>
<div id="overlay" class="hidden">
  <div class="panel"><h2>Inventory</h2><div id="overlay-items"></div></div>
  <div class="panel"><h2>Crafting</h2><div id="overlay-recipes"></div></div>
</div>
<div id="start-screen">
  <h1>BlockWorld 2D</h1>
  <input id="name-input" maxlength="32" placeholder="Display name" autocomplete="off" />
  <button id="play-button">Play</button>
  <div id="start-error"></div>
</div>
"""
