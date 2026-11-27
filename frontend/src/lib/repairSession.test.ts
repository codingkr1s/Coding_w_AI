import assert from "node:assert/strict";
import { test } from "node:test";

import { GROUP_STATUS, pipelineIndex, REPAIR_PIPELINE, sessionActive, sessionHeadline, testingStage } from "./testing.ts";
import type { RepairSession } from "./types.ts";

const session = (over: Partial<RepairSession> = {}): RepairSession => ({
  id: "s1", status: "running", step: "validating", detail: "", started_at: 0, updated_at: 0, only_groups: [],
  before: { passed: 47, failed: 16, total: 63 }, after: { passed: 47, failed: 16, total: 63 }, groups: [],
  diagnoses: 1, applied: 0, pending_proposal: "", log: [], blockers: [], ...over,
});

test("the headline shows real before/after counts and the live step", () => {
  assert.equal(sessionHeadline(session(), true), "Validating on an isolated copy (16 failing → 16 failing)");
  assert.equal(sessionHeadline(session({ step: "regression_retry" }), true),
    "Regression detected: trying a safer approach (16 failing → 16 failing)");
  assert.match(sessionHeadline(session({ status: "awaiting_approval", step: "awaiting_approval" }), false), /awaits your approval/);
  assert.equal(sessionHeadline(session({ status: "partial", after: { failed: 3 } }), false), "Partially resolved (16 failing → 3 failing)");
});

test("a stored running session without a job is shown as interrupted, never as working", () => {
  assert.equal(sessionActive(session(), false), false);
  assert.match(sessionHeadline(session(), false), /Interrupted/);
});

test("a regression retry is shown as investigating again", () => {
  assert.equal(pipelineIndex("regression_retry"), REPAIR_PIPELINE.findIndex((p) => p.step === "investigating"));
  assert.equal(pipelineIndex("completed"), -1);
});

test("every group state has words for the developer", () => {
  for (const s of ["pending", "working", "awaiting_approval", "applied", "resolved", "unresolved", "needs_decision", "blocked", "rejected"] as const) {
    assert.ok(GROUP_STATUS[s].label.length > 0);
  }
  assert.equal(GROUP_STATUS.needs_decision.label, "Your decision needed");
});

test("the fix job has its own stage", () => {
  assert.equal(testingStage({ phase: "failed", busyLabel: "fixing failing tests", hasTests: true, report: { ok: false, code_version: 1 }, proposalPending: false }), "fixing");
});
