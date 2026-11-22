import assert from "node:assert/strict";
import { test } from "node:test";

import type { VerificationResponse } from "./types.ts";
import { headline, properties } from "./verdict.ts";

function base(): VerificationResponse {
  return {
    code_version: 6,
    requirements: [
      { id: "REQ-1", title: "a", type: "functional", priority: "must", criteria: ["x", "y"], tests: ["t1"], results: [], passed: 1, failed: 0, status: "verified", thin: false, run_code_version: 6 },
    ],
    summary: { verified: 1 },
    tests: { runner: "docker", ok: true, counts: { passed: 92, failed: 0, error: 0 }, code_version: 6, current: true, started_at: 0, duration: 1, error: "" },
    fitness: [],
    mutation: { ran_at: 0, code_version: 6, runner: "docker", candidates: 9, mutants: [], limit: 6, timeout_s: 60, error: "", note: "", killed: 3, survived: 3, score: 0.5, current: true },
    structure: { differences: 0, edited_files: [], scanned_at: 0 },
    deploy: { verified: true, code_version: 3, current: false },
    risks: [],
    quality: {
      criteria: [
        { requirement_id: "REQ-1", index: 1, text: "x", tests: ["t1"], mapping: "marker", status: "passed" },
        { requirement_id: "REQ-1", index: 2, text: "y", tests: [], mapping: "none", status: "no_test" },
      ],
      entry: { interface: "cli", run_command: "python -m app", env_vars: [], exercised: false, via: [], exit_codes: false, output: false, error_paths: false, persistence_across_runs: false, http_status: false },
      gaps: [], by_marker: 1, inferred: 0, summary: "",
    },
    legend: "",
  };
}

test("all tests passing is never presented as full verification", () => {
  const text = headline(base());
  assert.match(text, /^All executed tests pass, but /);
  assert.match(text, /acceptance criterion/);
  assert.match(text, /the way a user does/);
  assert.match(text, /mutation testing found injected defects/);
});

test("properties are kept apart and say when evidence is missing or old", () => {
  const p = Object.fromEntries(properties(base()).map((x) => [x.key, x]));
  assert.equal(p.tests.state, "good");
  assert.equal(p.criteria.value, "1 / 2");
  assert.equal(p.mutation.value, "3 / 6");
  assert.equal(p.deployment.state, "warn");                 // validated for older code only
  const none = { ...base(), mutation: null, deploy: null };
  const q = Object.fromEntries(properties(none).map((x) => [x.key, x]));
  assert.equal(q.mutation.state, "unknown");
  assert.equal(q.deployment.value, "not measured");
});

test("criteria matched only by wording are flagged as uncertain", () => {
  const v = base();
  v.quality.criteria = [{ requirement_id: "REQ-1", index: 1, text: "x", tests: ["t"], mapping: "inferred", status: "passed" }];
  const crit = properties(v).find((x) => x.key === "criteria")!;
  assert.equal(crit.state, "warn");
  assert.match(crit.explain, /wording only/);
});

test("failing tests dominate the headline", () => {
  const v = base();
  v.tests!.counts = { passed: 90, failed: 2, error: 0 };
  assert.match(headline(v), /fail/);
});
