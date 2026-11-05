// Run with: npm test (Node's built-in runner; no extra dependency).
import assert from "node:assert/strict";
import { test } from "node:test";

import { approvedCount, attentionFor } from "./phase.ts";

const IDS = ["requirements", "design", "refinement", "code", "tests", "deploy", "maintenance"] as const;

function meta(overrides: Record<string, { status: string; note?: string }> = {}) {
  const phases: Record<string, { status: string; updated_at: number; note: string }> = {};
  for (const id of IDS) phases[id] = { status: "locked", updated_at: 0, note: "", ...(overrides[id] ?? {}) };
  return { id: "p", name: "P", description: "", created_at: 0, phases, cost: { usd: 0, input_tokens: 0, output_tokens: 0, calls: 0 }, versions: {}, approved_versions: {}, basis: {} } as never;
}

test("open clarifying questions ask the person to answer", () => {
  const a = attentionFor(meta({ requirements: { status: "active", note: "Waiting for your answers" } }));
  assert.equal(a.kind, "answer");
  assert.equal(a.needsYou, true);
  assert.equal(a.view, "requirements");
});

test("an artefact in review asks for approval of that phase", () => {
  const a = attentionFor(meta({ requirements: { status: "approved" }, design: { status: "review" } }));
  assert.equal(a.kind, "approve");
  assert.equal(a.phase, "design");
  assert.match(a.title, /design/i);
});

test("a failed phase outranks a pending approval", () => {
  const a = attentionFor(meta({ requirements: { status: "review" }, tests: { status: "failed", note: "3 failing" } }));
  assert.equal(a.kind, "fix");
  assert.equal(a.phase, "tests");
  assert.equal(a.detail, "3 failing");
});

test("a stale phase is reported as out of date", () => {
  const a = attentionFor(meta({ requirements: { status: "approved" }, design: { status: "approved" }, code: { status: "stale", note: "The design changed" } }));
  assert.equal(a.kind, "stale");
  assert.match(a.title, /out of date/);
});

test("agents working are not shown as something the person must do", () => {
  const a = attentionFor(meta({ requirements: { status: "active", note: "Drafting requirements" } }));
  assert.equal(a.kind, "working");
  assert.equal(a.needsYou, false);
});

test("a phase that is ready to start is an action for the person", () => {
  const a = attentionFor(meta({ requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" }, code: { status: "active", note: "Ready to generate code" } }));
  assert.equal(a.kind, "start");
  assert.equal(a.needsYou, true);
});

test("everything approved means nothing is waiting", () => {
  const all = Object.fromEntries(IDS.map((id) => [id, { status: "approved" }]));
  assert.equal(attentionFor(meta(all)).kind, "done");
  assert.equal(approvedCount(meta(all)), 7);
});

test("approvedCount counts only approved phases", () => {
  assert.equal(approvedCount(meta({ requirements: { status: "approved" }, design: { status: "review" } })), 1);
});
