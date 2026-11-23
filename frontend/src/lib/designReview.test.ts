import assert from "node:assert/strict";
import { test } from "node:test";

import { aiBlockedReason, blockerLines, repairsFor, reviewState } from "./designReview.ts";
import type { DesignQuality } from "./types";
import type { BudgetResponse } from "./types-v2";

const quality: DesignQuality = {
  groups: [
    {
      key: "undefined-actor:Librarian", rule: "undefined-actor", subject: "Librarian", severity: "error", source: "rule",
      title: "Undefined actor: Librarian", explanation: "", finding_ids: Array.from({ length: 17 }, (_, i) => `R-${i + 1}`),
      elements: ["UC-1"], messages: [], suggestion: "", repair_ids: ["restore-actor:Librarian"],
    },
    {
      key: "missing-sequence", rule: "missing-sequence", subject: "", severity: "info", source: "rule",
      title: "5 use cases without a sequence diagram", explanation: "", finding_ids: ["R-18"], elements: [], messages: [],
      suggestion: "", repair_ids: [],
    },
  ],
  repairs: [{
    id: "restore-actor:Librarian", kind: "restore", title: "Restore the actor 'Librarian'", explanation: "", evidence: "",
    safe: true, group_keys: ["undefined-actor:Librarian"], changes: [],
  }],
  blocking: 11,
  blocking_groups: 1,
  needs_judgement: [],
};

test("blocking problems make resolving them the primary action, not approval", () => {
  assert.deepEqual(reviewState(quality, "review"), { blocking: 11, blockingGroups: 1, primary: "resolve" });
  assert.equal(reviewState({ ...quality, blocking: 0, blocking_groups: 0 }, "review").primary, "approve");
  assert.equal(reviewState(quality, "approved").primary, null);
  assert.equal(reviewState(null, "review").primary, "approve");
});

test("the override dialog lists root causes with their counts, not every finding", () => {
  assert.deepEqual(blockerLines(quality), ["Undefined actor: Librarian (17 findings)"]);
  assert.equal(repairsFor(quality.groups[0], quality)[0].id, "restore-actor:Librarian");
  assert.deepEqual(repairsFor(quality.groups[1], quality), []);
});

test("an exhausted budget disables the AI fix before any request is made", () => {
  const budget = (over: Partial<BudgetResponse>): BudgetResponse => ({
    limits: { max_calls_per_operation: null, max_calls_per_project: null, max_tokens_per_project: null, max_usd_per_project: null },
    defaults: { max_calls_per_operation: null, max_calls_per_project: null, max_tokens_per_project: null, max_usd_per_project: null },
    overrides: {}, usage: { usd: 0.5, input_tokens: 0, output_tokens: 0, calls: 10 }, cache: { enabled: true, entries: 0 },
    mock: false, provider: null, ...over,
  });
  assert.equal(aiBlockedReason(budget({})), null);
  assert.match(aiBlockedReason(budget({ limits: { ...budget({}).limits, max_usd_per_project: 0.5 } }))!, /budget is used up/);
  assert.match(aiBlockedReason(budget({ limits: { ...budget({}).limits, max_calls_per_project: 10 } }))!, /call limit/);
  assert.match(aiBlockedReason(budget({ provider: { limit_usd: 2, remaining_usd: 0, spent_today_usd: 2, reset_interval: "daily", resets_at: null } }))!, /daily budget/);
  assert.equal(aiBlockedReason(null), null);
});
