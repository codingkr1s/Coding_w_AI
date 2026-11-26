import assert from "node:assert/strict";
import { test } from "node:test";

import { codeNextStep, codeUpdateText, driftState } from "./alignment.ts";
import type { Alignment } from "./types-v2.ts";

function alignment(extra: Partial<Alignment> = {}): Alignment {
  return {
    code_state: "current", design_version: 7, approved_design_version: 7, design_in_review: false, code_version: 11,
    code_design_version: 7, pending_change: null,
    drift: { current: true, structural: 0, edited_files: 0, scanned_design_version: 7, scanned_code_version: 11 },
    smoke: null, ...extra,
  };
}

const pending = { id: "CH-5", status: "awaiting_approval" as const, source: "design_approval", design_from: 6, design_to: 7, code_files: 0, files: ["reserve/controllers.py"] };

test("no banner when the code is built from the approved design", () => {
  assert.equal(codeUpdateText(alignment()), null);
  assert.equal(codeUpdateText(null), null);
  assert.equal(codeUpdateText(alignment({ code_state: "none" })), null);
});

test("a pending update names the change, the versions and the files, and the AI call", () => {
  const t = codeUpdateText(alignment({ code_state: "update_pending", code_design_version: 6, pending_change: pending }))!;
  assert.equal(t.action, "Update affected code");
  assert.match(t.title, /Design v7 approved .*CH-5/);
  assert.match(t.detail, /built from design v6/);
  assert.match(t.detail, /reserve\/controllers\.py/);
  assert.match(t.note, /one AI call/);
});

test("a diff waiting for approval and a missing update are told apart", () => {
  const waiting = codeUpdateText(alignment({ code_state: "awaiting_code_approval", code_design_version: 6, pending_change: { ...pending, status: "awaiting_code_approval", code_files: 1 } }))!;
  assert.equal(waiting.action, "Review the code diff");
  const missing = codeUpdateText(alignment({ code_state: "update_required", code_design_version: 6 }))!;
  assert.equal(missing.action, "Create the code update");
  assert.match(missing.note, /no AI call/);
});

test("an old drift scan is never shown as current", () => {
  const old = driftState(alignment({ drift: { current: false, structural: null, edited_files: null, scanned_design_version: 6, scanned_code_version: 11 } }));
  assert.equal(old.current, false);
  assert.match(old.text, /Scan required/);
  assert.match(old.text, /design v6/);
  assert.match(driftState(alignment()).text, /match \(structure\)/);
});

test("matching structure with code from an older design is not called in sync", () => {
  const s = driftState(alignment({ code_state: "update_pending", code_design_version: 6, pending_change: pending }));
  assert.ok(s.current);
  assert.match(s.text, /built from design v6/);
  assert.doesNotMatch(s.text, /match \(structure\)\.$/);
});

test("B4: a revised design waiting for approval is the next step on the Code page, not tests or regeneration", () => {
  const review = codeNextStep(alignment({ design_in_review: true, design_version: 8, code_design_version: 7 }), { tests: "stale", deploy: "stale" })!;
  assert.equal(review.action, "Approve revised design");
  assert.equal(review.view, "design");
  assert.match(review.detail, /Do not regenerate the code or re-run the tests/);
  // after the approval the tracked update leads (banner), then the evidence once the code is current
  assert.equal(codeNextStep(alignment({ code_state: "update_pending", pending_change: pending, code_design_version: 6 }), { tests: "stale" }), null);
  assert.equal(codeUpdateText(alignment({ code_state: "update_pending", pending_change: pending, code_design_version: 6 }))!.action, "Update affected code");
  const evidence = codeNextStep(alignment(), { tests: "stale", deploy: "stale" })!;
  assert.equal(evidence.action, "Review current test and deployment evidence");
  assert.equal(evidence.view, "tests");
  assert.equal(codeNextStep(alignment(), { tests: "approved", deploy: "approved" }), null);
});

test("a design taken from the code is not an update the code needs, and nothing is approved (Code -> Design)", () => {
  const a = { code_state: "design_from_code", design_version: 4, approved_design_version: 3, code_design_version: 4,
    design_in_review: true, code_version: 6, pending_change: null, drift: null } as unknown as Alignment;
  assert.equal(codeUpdateText(a), null);
  const step = codeNextStep(a, {})!;
  assert.match(step.title, /taken from the code and is not approved yet/);
  assert.equal(step.view, "design");
  assert.match(step.detail, /Nothing was approved automatically/);
});
