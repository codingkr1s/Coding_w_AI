import assert from "node:assert/strict";
import { test } from "node:test";

import { lead, recoveryFor, semanticTests } from "./testing.ts";
import type { FailureGroup, PreflightReport, TestAnalysis } from "./types.ts";

const group = (over: Partial<FailureGroup>): FailureGroup => ({
  key: "missing-module:jinja2", category: "environment", title: "Missing dependency: jinja2", explanation: "", confidence: "high",
  evidence: [], test_ids: [], phases: {}, representative: "", traceback: "", files: [], requirement_ids: [], remediation: "",
  action: "prepare_environment", ai_needed: false, changes_files: false, needs_approval: true, ...over,
});

// The real Library run: 60 tests, 4 passed, 55 blocked by jinja2, 1 assertion.
const library: TestAnalysis = {
  summary: { total: 60, passed: 4, failed: 4, errors: 52, skipped: 0, failed_assertions: 1, could_not_run: 55, affected: 56, groups: 2 },
  groups: [group({ test_ids: Array.from({ length: 55 }, (_, i) => `t${i}`) }),
    group({ key: "assertion:x", category: "assertion", title: "Expectation not met", action: "diagnose_code", test_ids: ["x"], ai_needed: true })],
  requirements: {}, headline: "", stale: false,
};
const preflight = (over: Partial<PreflightReport> = {}): PreflightReport => ({
  checked_at: 0, image: "wingman-sandbox:1", environment: "base", python: "3.12", declared: ["jinja2"], third_party: {},
  issues: [{ kind: "not_installed", severity: "blocking", module: "jinja2", distribution: "jinja2", files: [], detail: "requirements.txt declares jinja2, but the test environment does not have it." }],
  installable: ["jinja2"], ok: false, ...over,
});

test("the lead names the shared cause instead of 56 separate problems", () => {
  const l = lead(library, preflight(), true)!;
  assert.match(l.title, /56 tests did not pass\. A single environment problem explains 55 of them/);
  assert.match(l.detail, /2 distinct causes\. Detected: Missing dependency: jinja2/);
});

test("a declared but missing dependency gets an environment repair: no AI, no file change, approval", () => {
  const { recovery } = recoveryFor(library.groups[0], preflight());
  assert.deepEqual([recovery!.id, recovery!.ai, recovery!.changesFiles, recovery!.approval], ["prepare_environment", false, false, true]);
});

test("an undeclared dependency is declared only with the distribution the preflight established", () => {
  const g = group({ key: "missing-module:yaml", action: "declare_dependency" });
  const known = preflight({ issues: [{ kind: "not_declared", severity: "blocking", module: "yaml", distribution: "pyyaml", files: [], detail: "" }] });
  assert.equal(recoveryFor(g, known).recovery!.distribution, "pyyaml");
  assert.equal(recoveryFor(g, preflight({ issues: [] })).recovery, null);       // unknown: no invented package
});

test("the AI diagnosis is offered only for tests that ran, and counts only them", () => {
  assert.equal(semanticTests(library), 1);
  assert.equal(recoveryFor(library.groups[1], preflight()).recovery!.ai, true);
});

test("a blocked preflight without a run says the tests were not run", () => {
  assert.match(lead(null, preflight(), false)!.title, /tests were not run/);
});

test("all green is said plainly", () => {
  const green: TestAnalysis = { ...library, summary: { ...library.summary, passed: 12, affected: 0, groups: 0 }, groups: [] };
  assert.equal(lead(green, null, true)!.title, "All 12 tests passed");
});
