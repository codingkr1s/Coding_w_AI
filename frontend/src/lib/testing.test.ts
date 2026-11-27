import assert from "node:assert/strict";
import { test } from "node:test";

import { byFile, criterionCounts, diagnosableGroups, filterCases, groupSummary, lead, openCriteria, recoveryFor, semanticTests, testingStage, wholeRunAnswered } from "./testing.ts";
import type { FailureGroup, PreflightReport, Proposal, TestAnalysis } from "./types.ts";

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
  assert.match(l.detail, /2 failure groups\. Detected: Missing dependency: jinja2/);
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

// --- P5 refinement ------------------------------------------------------------------------------------------------

test("the stage follows the backend: generated tests are not 'no run yet', a running job wins over old results", () => {
  const base = { phase: "review", busyLabel: "", hasTests: true, report: null, currency: null, proposalPending: false };
  assert.equal(testingStage(base), "generated");
  assert.equal(testingStage({ ...base, hasTests: false, phase: "active" }), "not_generated");
  assert.equal(testingStage({ ...base, busyLabel: "running tests", report: { ok: false, code_version: 3 } }), "running");
  assert.equal(testingStage({ ...base, report: { ok: true, code_version: 3 }, currency: { state: "stale" } }), "stale");
  assert.equal(testingStage({ ...base, report: { ok: true, code_version: 3 }, currency: { state: "equivalent" } }), "reused");
  assert.equal(testingStage({ ...base, report: { ok: false, code_version: 3 }, proposalPending: true }), "repair_proposed");
});

test("failure groups are not called root causes", () => {
  assert.equal(groupSummary({ groups: 54, shared_causes: 1, probable_shared: 2, individual: 51 }),
    "54 failure groups (1 shared cause, 2 probably shared, 51 individual failures)");
});

test("criterion states are counted separately, and open criteria include weak inferred links", () => {
  const crits = [
    { requirement_id: "REQ-1", index: 1, status: "passed", mapping: "marker" },
    { requirement_id: "REQ-1", index: 2, status: "no_test", mapping: "none" },
    { requirement_id: "REQ-2", index: 1, status: "stale", mapping: "inferred" },
    { requirement_id: "REQ-2", index: 2, status: "blocked", mapping: "marker" },
  ];
  assert.deepEqual(criterionCounts(crits), { passed: 1, failed: 0, blocked: 1, stale: 1, not_run: 0, no_test: 1 });
  assert.deepEqual(openCriteria(crits), ["REQ-1#2", "REQ-2#1"]);
});

test("the result browser filters and puts failing files first", () => {
  const c = (id: string, outcome: string, reqs: string[] = []) => ({ id, name: id.split("::")[1], outcome, file: id.split("::")[0], requirement_ids: reqs, duration: 0 });
  const cases = [c("tests/a.py::test_ok", "passed", ["REQ-1"]), c("tests/b.py::test_bad", "failed", ["REQ-2"]), c("tests/b.py::test_fine", "passed")];
  assert.deepEqual(byFile(cases).map((g) => g.file), ["tests/b.py", "tests/a.py"]);
  assert.equal(byFile(cases)[0].cases[0].name, "test_bad");
  assert.deepEqual(filterCases(cases, { outcome: "all", query: "", requirement: "REQ-1" }).map((x) => x.name), ["test_ok"]);
  assert.deepEqual(filterCases(cases, { outcome: "passed", query: "fine", requirement: "" }).map((x) => x.name), ["test_fine"]);
});

test("B7: one application crash behind most failures leads, with diagnosis as the way forward", () => {
  const crash: TestAnalysis = {
    summary: { total: 120, passed: 28, failed: 92, errors: 0, skipped: 0, failed_assertions: 8, could_not_run: 1, affected: 92, groups: 10 },
    groups: [group({ key: "app-crash:TypeError:x", category: "application", title: "The application crashes when started: TypeError", action: "diagnose_code", test_ids: Array.from({ length: 84 }, (_, i) => `c${i}`) }),
      group({ key: "environment:OperationalError:x", category: "environment", test_ids: ["e"] })],
    requirements: {}, headline: "", stale: false,
  };
  const l = lead(crash, null, true)!;
  assert.match(l.title, /One application crash explains 84 of them/);
  assert.match(l.detail, /Investigate it with the Tester before changing any test/);
  assert.doesNotMatch(l.detail, /regenerat/i);
});

// --- diagnosis of several causes: one group at a time ---------------------------------------------------------------

const noFix = (over: Partial<Proposal> = {}): Proposal => ({
  id: "p1", kind: "test_fix", summary: "", explanation: "", classification: "multiple_causes", files: {}, diffs: {},
  applied: false, status: "proposed", group_keys: ["b", "a"], code_version: 3, ...over,
});

test("only failures that ran can be diagnosed", () => {
  assert.deepEqual(diagnosableGroups(library).map((g) => g.key), ["assertion:x"]);
  assert.deepEqual(diagnosableGroups(null), []);
});

test("a whole-run diagnosis without a proposed file is answered for that code version", () => {
  assert.equal(wholeRunAnswered(noFix(), ["a", "b"], 3), true);
  assert.equal(wholeRunAnswered(noFix(), ["a", "b"], 4), false, "new code is new evidence");
  assert.equal(wholeRunAnswered(noFix(), ["a"], 3), false, "a narrower question is new work");
  assert.equal(wholeRunAnswered(noFix({ status: "rejected" }), ["a", "b"], 3), false);
  assert.equal(wholeRunAnswered(noFix({ diffs: { "x.py": "@@" } }), ["a", "b"], 3), false, "an open fix is shown instead");
  assert.equal(wholeRunAnswered(null, ["a"], 3), false);
});
