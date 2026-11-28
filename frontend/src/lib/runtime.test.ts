import assert from "node:assert/strict";
import { test } from "node:test";

import { affectsRuntime, deployPreviewLink, eventText, historyStep, isWebKind, previewUrl, railIndicator, runView, stripAnsi } from "./runtime.ts";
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

test("sidebar mark: only for a live or failed session, never from the deployment approval", () => {
  assert.equal(railIndicator(null), null);
  assert.equal(railIndicator(status()), null);                                     // no session: neutral
  assert.equal(railIndicator(status({ session: session({ state: "stopped" }) })), null);
  assert.equal(railIndicator(status({ session: session({ state: "expired" }) })), null);
  assert.deepEqual(railIndicator(status({ session: session() })), { tone: "emerald", label: "Running" });
  assert.deepEqual(railIndicator(status({ session: session({ state: "launching" }) })), { tone: "sky", label: "Launching" });
  assert.deepEqual(railIndicator(status({ session: session(), outdated: true })), { tone: "amber", label: "Outdated" });
  assert.deepEqual(railIndicator(status({ session: session({ state: "failed" }) })), { tone: "rose", label: "Failed" });
  // a verified deployment alone does not make the preview "running"
  assert.equal(railIndicator(status({ deployment: { verified: true, outcome: "ok" } })), null);
});

test("P6 link: prominent only when the deployment is verified; failures point to the repair first", () => {
  assert.equal(deployPreviewLink("verified", status()).primary, true);
  const failed = deployPreviewLink("failed", status({ deployment: { verified: false, outcome: "x" } }));
  assert.equal(failed.primary, false);
  assert.equal(failed.tone, "rose");
  assert.match(failed.text, /Resolve it here first/);
  assert.equal(deployPreviewLink("stale", status()).tone, "amber");
  assert.equal(deployPreviewLink("files_ready", status()).primary, false);
  const unavailable = deployPreviewLink("verified", status({ available: false, reason: "Docker is not running." }));
  assert.equal(unavailable.primary, false);
  assert.equal(unavailable.text, "Docker is not running.");
});

test("a new deployment or code version reloads the Run & Preview status", () => {
  assert.equal(affectsRuntime("deploy"), true);
  assert.equal(affectsRuntime("code"), true);
  assert.equal(affectsRuntime("requirements"), false);
  assert.equal(affectsRuntime("repair_session"), false);
});

test("the preview runs on the same host name as Wingman, so the app's cookies work inside the iframe", () => {
  assert.equal(previewUrl("http://127.0.0.1:59558/", "localhost"), "http://localhost:59558/");
  assert.equal(previewUrl("http://127.0.0.1:59558/", "127.0.0.1"), "http://127.0.0.1:59558/");
  assert.equal(previewUrl("http://127.0.0.1:59558/", "wingman.example.org"), "http://127.0.0.1:59558/", "remote hosts are not rewritten");
  assert.equal(previewUrl("not a url", "localhost"), "not a url");
});

test("WSGI applications (Flask, served by gunicorn) are web apps with a preview, like ASGI", () => {
  assert.equal(isWebKind("asgi"), true);
  assert.equal(isWebKind("wsgi"), true);
  assert.equal(isWebKind("cli"), false);
  assert.equal(isWebKind(null), false);
});
