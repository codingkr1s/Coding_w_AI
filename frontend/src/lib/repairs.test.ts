import assert from "node:assert/strict";
import { test } from "node:test";

import { canApplyRepair, lead, locationActions, recoveryFor, REPAIR_OUTCOME, repairStep, reviewFreshness } from "./testing.ts";
import type { FailureGroup, Proposal, RepairValidation, TestAnalysis } from "./types.ts";

const collectionGroup: FailureGroup = {
  key: "collection:missing-symbol:taskflow.services:OutputFormatter", category: "infrastructure",
  title: "Test collection failed: taskflow.services does not provide OutputFormatter", explanation: "", confidence: "high",
  evidence: [], test_ids: ["::tests.unit.test_formatter"], phases: { collection: 1 }, representative: "", traceback: "",
  files: ["tests/unit/test_formatter.py"], requirement_ids: [], remediation: "Look at taskflow.services", action: "open_code",
  ai_needed: false, changes_files: false, needs_approval: false, certainty: "confirmed", sharing: "individual",
  locations: [
    { role: "observed", path: "tests/unit/test_formatter.py", symbol: "", exists: true },
    { role: "expected_source", path: "taskflow/services.py", symbol: "OutputFormatter", exists: true },
    { role: "raising", path: "taskflow/ghost.py", symbol: "", exists: false },
  ],
} as FailureGroup;

function analysis(summary: Partial<TestAnalysis["summary"]>): TestAnalysis {
  return {
    summary: { total: 0, passed: 0, failed: 0, errors: 0, skipped: 0, failed_assertions: 0, could_not_run: 0, affected: 0, groups: 1, ...summary },
    groups: [collectionGroup], requirements: {}, headline: "", stale: false,
  } as TestAnalysis;
}

test("one collection error is a failed collection, not one failed test of one", () => {
  const l = lead(analysis({ collection_errors: 1, previous_collected: 55, previous_version: 7 }), null, true)!;
  assert.equal(l.title, "Test collection failed");
  assert.match(l.detail, /could not import 1 test module, so no test ran/);
  assert.match(l.detail, /previous run \(v7\) collected 55 tests; that is history/);
  assert.doesNotMatch(l.detail, /1 of 1/);
  const partial = lead(analysis({ collection_errors: 1, total: 43, passed: 40, affected: 3 }), null, true)!;
  assert.match(partial.detail, /43 tests of the other modules ran: 40 passed, 3 did not pass/);
});

test("open affected code goes to the module that should provide the symbol; missing files are never offered", () => {
  const actions = locationActions(collectionGroup);
  assert.deepEqual(actions.map((a) => [a.label, a.path]), [
    ["Open the importing test", "tests/unit/test_formatter.py"],
    ["Open the source module", "taskflow/services.py"],
  ]);
  assert.equal(actions[1].detail, "should provide OutputFormatter");
  assert.equal(recoveryFor(collectionGroup, null).recovery?.file, "taskflow/services.py");
});

const validation = (outcome: RepairValidation["outcome"]) => ({ outcome, summary: "", delta: { fixed: [], regressed: [], still_failing: [], newly_skipped: [], missing: [], added: [] } }) as unknown as RepairValidation;
const proposal = (extra: Partial<Proposal>): Proposal => ({ id: "p", kind: "test_fix", summary: "", explanation: "", classification: "code_defect", files: { "a.py": "" }, diffs: { "a.py": "" }, applied: false, ...extra });

test("only a validated improvement can be applied normally", () => {
  assert.equal(repairStep(proposal({})), "candidate");
  assert.equal(repairStep(proposal({ status: "validating" })), "validating");
  assert.equal(canApplyRepair(proposal({ status: "validated", validation: validation("improvement") })), true);
  for (const o of ["regression", "collection_failed", "blocked", "not_comparable", "no_improvement"] as const) {
    assert.equal(canApplyRepair(proposal({ status: "validated", validation: validation(o) })), false, o);
  }
  assert.equal(repairStep(proposal({ status: "applied", applied: true })), "applied");
  assert.equal(REPAIR_OUTCOME.regression.label, "Regression detected");
  assert.equal(REPAIR_OUTCOME.collection_failed.label, "Tests cannot be collected");
});

test("the AI review says which design version it examined", () => {
  assert.equal(reviewFreshness(0, 3).state, "none");
  const stale = reviewFreshness(2, 3);
  assert.equal(stale.state, "stale");
  assert.match(stale.text, /AI review based on design v2; current design v3/);
  assert.equal(reviewFreshness(3, 3).state, "current");
});
