import assert from "node:assert/strict";
import { test } from "node:test";

import { eventText, historyStep, runView, stripAnsi } from "./runtime.ts";
import type { RuntimeSession, RuntimeStatus } from "./runtimeApi.ts";

const session = (extra: Partial<RuntimeSession> = {}): RuntimeSession => ({
  session_id: "s1", kind: "cli", state: "running", stage: "", entrypoint: "reserve", image: "i", image_id: "", code_version: 8,
  started_at: 0, last_activity: 0, url: "", exit_code: null, error: "", error_kind: "", error_output: "", volume: "v",
  data_dir: "/data", limits: {}, reused_image: true, suggestions: [], history: [], ...extra,
});
const status = (extra: Partial<RuntimeStatus> = {}): RuntimeStatus => ({
  available: true, reason: "", kind: "cli", entrypoint: "reserve", deployment: { verified: true, outcome: "" },
  session: null, outdated: false, volume: "v", events: [], limits: {}, ...extra,
});

test("ANSI sequences are removed, text kept", () => {
  assert.equal(stripAnsi("\x1b[31merror\x1b[0m: bad"), "error: bad");
  assert.equal(stripAnsi("\x1b]0;title\x07ok"), "ok");
});

test("the view follows the backend status", () => {
  assert.equal(runView(status()).view, "ready");
  assert.equal(runView(status({ session: session() })).view, "running");
  assert.equal(runView(status({ session: session({ state: "launching" }) })).view, "launching");
  assert.equal(runView(status({ session: session({ state: "failed" }) })).view, "failed");
  assert.equal(runView(status({ available: false })).view, "unavailable");
});

test("an older running version is shown as outdated, never as current", () => {
  const v = runView(status({ session: session(), outdated: true }));
  assert.equal(v.view, "outdated");
  assert.match(v.label, /code v8/);
});

test("history navigation", () => {
  const h = ["court list", "customer add --name A"];
  let s = historyStep(h, null, "up");
  assert.deepEqual(s, { index: 1, text: "customer add --name A" });
  s = historyStep(h, s.index, "up");
  assert.equal(s.text, "court list");
  s = historyStep(h, s.index, "down");
  assert.equal(s.text, "customer add --name A");
  assert.deepEqual(historyStep(h, s.index, "down"), { index: null, text: "" });
});

test("event texts include the command outcome but no arguments", () => {
  assert.equal(eventText({ id: "1", ts: 0, action: "command", exit_code: 2 }), "Command run (exit 2)");
});
