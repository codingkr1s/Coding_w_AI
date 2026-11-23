import assert from "node:assert/strict";
import { test } from "node:test";

import { fitAll, fitWidth, frameHeight, initialZoom, keepAnchor, MAX_ZOOM, MIN_ZOOM, READABLE, step } from "./diagramZoom.ts";

const viewport = { w: 1000, h: 700 };

test("scenario E: small diagrams open at 100%, never enlarged", () => {
  assert.deepEqual(initialZoom({ w: 400, h: 300 }, viewport), { scale: 1, clipped: false });
  assert.equal(fitAll({ w: 400, h: 300 }, viewport), 1);
});

test("medium and wide diagrams fit the width while the text stays readable", () => {
  const wide = initialZoom({ w: 1200, h: 500 }, viewport);
  assert.ok(wide.scale >= READABLE && wide.scale < 1 && !wide.clipped);
});

test("a huge diagram is not shrunk to unreadable size: it opens readable and can be panned", () => {
  const huge = { w: 4200, h: 3600 };
  const first = initialZoom(huge, viewport);
  assert.equal(first.scale, READABLE);
  assert.equal(first.clipped, true);
  assert.ok(fitWidth(huge, viewport) < READABLE);                  // fitting would have made the text tiny
  assert.ok(fitAll(huge, viewport) < fitWidth(huge, viewport));    // "fit whole diagram" is available on request
});

test("tall diagrams: fitting everything considers the height", () => {
  const tall = { w: 600, h: 3000 };
  assert.equal(fitWidth(tall, viewport), 1);
  assert.ok(fitAll(tall, viewport) < 0.25);
  assert.equal(initialZoom(tall, viewport).scale, 1);              // readable; the developer scrolls down
});

test("zoom steps are symmetric and bounded", () => {
  assert.ok(Math.abs(step(step(1, 1), -1) - 1) < 1e-9);
  assert.equal(step(MAX_ZOOM, 1), MAX_ZOOM);
  assert.equal(step(MIN_ZOOM, -1), MIN_ZOOM);
});

test("zooming keeps the point under the anchor in place", () => {
  const after = keepAnchor({ left: 100, top: 50 }, { x: 500, y: 300 }, 1, 2);
  assert.deepEqual(after, { left: 700, top: 400 });                // (100+500)*2-500, (50+300)*2-300
  assert.deepEqual(keepAnchor({ left: 0, top: 0 }, { x: 10, y: 10 }, 1, 0.5), { left: 0, top: 0 });
});

test("the inline frame is as tall as needed, capped, so small diagrams have no inner scrollbar", () => {
  assert.equal(frameHeight({ w: 400, h: 300 }, 1, 700), 348);
  assert.equal(frameHeight({ w: 400, h: 3000 }, 1, 700), 700);
  assert.equal(frameHeight({ w: 400, h: 100 }, 1, 700), 320);
});
