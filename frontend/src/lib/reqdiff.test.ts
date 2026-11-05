import assert from "node:assert/strict";
import { test } from "node:test";

import { diffRequirement, reviewView } from "./reqdiff.ts";

const r = (over: Record<string, unknown> = {}) => ({ id: "REQ-1", title: "Add", statement: "The system shall add.", type: "functional", priority: "must", acceptance_criteria: ["Given a, when b, then c."], source: [], ...over }) as never;
const review = (over: Record<string, unknown> = {}) => ({ status: "issues", requirements_version: 2, ts: 1, summary: "", error: "", issues: [], ...over }) as never;
const issue = (status: string) => ({ id: "I1", kind: "gap", severity: "low", title: "t", explanation: "e", requirement_ids: [], fix: [], status });

test("diffRequirement reports changed fields and criteria", () => {
  const d = diffRequirement(r(), r({ statement: "The system shall add quickly.", acceptance_criteria: ["Given a, when b, then c.", "Given x, when y, then z."] }));
  assert.equal(d.same, false);
  assert.deepEqual(d.fields.map((f) => f.field), ["statement"]);
  assert.equal(d.criteria.added.length, 1);
  assert.equal(d.criteria.kept.length, 1);
  assert.equal(d.criteria.removed.length, 0);
});

test("identical requirements are reported as same", () => {
  assert.equal(diffRequirement(r(), r()).same, true);
});

test("no stored review means not reviewed, never no issues", () => {
  assert.deepEqual(reviewView(null, 1), { kind: "not_reviewed", outdated: false, open: 0, resolved: false });
  assert.equal(reviewView(undefined, 1).kind, "not_reviewed");
});

test("in progress and failed are their own states", () => {
  assert.equal(reviewView(review({ status: "in_progress" }), 2).kind, "in_progress");
  assert.equal(reviewView(review({ status: "failed", error: "x" }), 2).kind, "failed");
});

test("findings are open until resolved; all resolved reads as no issues for that version", () => {
  assert.deepEqual(reviewView(review({ issues: [issue("open"), issue("dismissed")] }), 2), { kind: "issues", outdated: false, open: 1, resolved: false });
  assert.equal(reviewView(review({ issues: [issue("accepted"), issue("dismissed")] }), 2).kind, "no_issues");
  assert.equal(reviewView(review({ issues: [issue("accepted")] }), 2).resolved, true);
  assert.equal(reviewView(review({ status: "no_issues" }), 2).resolved, false);
});

test("a review of an older version is flagged as outdated", () => {
  assert.equal(reviewView(review({ status: "no_issues" }), 3).outdated, true);
  assert.equal(reviewView(review({ status: "no_issues" }), 2).outdated, false);
});
