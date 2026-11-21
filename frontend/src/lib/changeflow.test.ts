import assert from "node:assert/strict";
import { test } from "node:test";

import { actionsFor, CHANGE_STEPS, headline, positionOf } from "./changeflow.ts";
import type { ChangePlan, ChangeStatus } from "./types.ts";

function plan(status: ChangeStatus, extra: Partial<ChangePlan> = {}): ChangePlan {
  return {
    id: "CH-1", kind: "requirement", status, request: "x", created_at: 0, updated_at: 0, base_versions: {}, understanding: "",
    requirements_diff: {}, design_diff: {}, unexpected_changes: {}, impact: [], affected_files: [], affected_classes: [],
    tests_to_run: [], tests_to_write: [], findings: [], risks: [], resolution_options: [], resolution: "", code_note: "",
    verification: null, repair_rounds: 0, steps: [], applied: [], partial: false, error: "", llm_calls: 0, llm_cached: 0,
    source: "studio", ...extra,
  };
}

test("every status maps to a step of the flow", () => {
  const statuses: ChangeStatus[] = ["draft", "analyzing", "awaiting_approval", "applying", "awaiting_code_approval", "verifying", "completed",
    "verification_failed", "failed", "rejected", "conflict", "restored"];
  for (const s of statuses) {
    const p = positionOf(plan(s));
    assert.ok(p.current >= 0 && p.current < CHANGE_STEPS.length, s);
  }
  assert.deepEqual(positionOf(plan("awaiting_approval")), { current: 3, state: "waiting" });
  assert.deepEqual(positionOf(plan("completed")), { current: 5, state: "done" });
});

test("a failure after a partial write is shown at execution, before any write at analysis", () => {
  assert.equal(positionOf(plan("failed", { applied: ["requirements v3"] })).current, 4);
  assert.equal(positionOf(plan("failed")).current, 1);
});

test("waiting plans offer approve and reject; code plans offer their resolutions", () => {
  assert.deepEqual(actionsFor(plan("awaiting_approval")).map((a) => a.id), ["approve", "reject", "reanalyze"]);
  const code = actionsFor(plan("awaiting_approval", { kind: "code", resolution_options: ["code_to_design", "design_to_code", "defer"] }));
  assert.deepEqual(code.filter((a) => a.id === "approve").map((a) => (a as { resolution?: string }).resolution), ["code_to_design", "design_to_code", "defer"]);
  assert.match(actionsFor(plan("awaiting_code_approval", { code_files: 2 }))[0].label, /2 file changes/);
});

test("repair is offered until the limit, restore only when something was applied", () => {
  assert.deepEqual(actionsFor(plan("verification_failed", { restorable: true })).map((a) => a.id), ["repair", "restore"]);
  assert.deepEqual(actionsFor(plan("verification_failed", { repair_rounds: 2, restorable: true })).map((a) => a.id), ["restore"]);
  assert.deepEqual(actionsFor(plan("completed")).map((a) => a.id), []);
  assert.deepEqual(actionsFor(plan("analyzing")), []);
});

test("the headline says whether the developer must act and never claims an unapplied change", () => {
  assert.equal(headline(plan("awaiting_approval")).needsYou, true);
  assert.match(headline(plan("awaiting_approval")).text, /Nothing has been applied/);
  assert.equal(headline(plan("verifying")).needsYou, false);
  assert.match(headline(plan("failed", { partial: true })).text, /partial/);
});
