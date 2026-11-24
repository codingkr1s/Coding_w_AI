import assert from "node:assert/strict";
import { test } from "node:test";

import { operationOutcome } from "./outcomes.ts";
import type { OperationEvent } from "./types-v2.ts";

const ended = (extra: Partial<OperationEvent>): { ended: OperationEvent } => ({ ended: { id: "1", ts: 0, type: "operation", status: "completed", label: "validating deployment", phase: "deploy", ...extra } });

test("scenario 18: a completed validation that found a failure is not shown as a success", () => {
  const o = operationOutcome(ended({ result: { ok: false, text: "Image built; the application failed to start", screen: "deploy" } }), false);
  assert.equal(o.tone, "found_problem");
  assert.match(o.label, /completed · result: Image built; the application failed to start/);
  assert.equal(operationOutcome(ended({ result: { ok: true, text: "72 passed (code v9)", screen: "tests" } }), false).tone, "ok");
  assert.equal(operationOutcome(ended({}), false).tone, "ok");                                  // no result recorded: just completed
});

test("running, interrupted, limits and failures stay distinct", () => {
  assert.equal(operationOutcome({}, true).tone, "running");
  assert.equal(operationOutcome({}, false).tone, "interrupted");
  assert.equal(operationOutcome(ended({ status: "budget" }), false).tone, "limit");
  assert.equal(operationOutcome(ended({ status: "failed", category: "fallback_offer" }), false).label, "stopped: fallback model offered");
  assert.equal(operationOutcome(ended({ status: "failed" }), false).tone, "failed");
});
