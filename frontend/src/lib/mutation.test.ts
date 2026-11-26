import assert from "node:assert/strict";
import { test } from "node:test";

import { formatScore, mutantStatus, mutationCounts, mutationHeadline, OUTCOME, sampleCaveat } from "./mutation.ts";
import type { Mutant, MutationResult } from "./types-v2.ts";

function mutant(outcome: Mutant["outcome"], extra: Partial<Mutant> = {}): Mutant {
  return { id: "M1", file: "a.py", line: 1, operator: "comparison", original: "a", mutated: "b", outcome, killed_by: [],
    requirement_ids: [], seconds: 1, detail: "", function: "", affects: [], hint: "", verdict: "", verdict_reason: "", ...extra };
}

function result(mutants: Mutant[], extra: Partial<MutationResult> = {}): MutationResult {
  return { ran_at: 0, code_version: 1, runner: "docker", candidates: 303, mutants, limit: 10, timeout_s: 60, error: "",
    note: "", killed: 0, survived: 0, score: null, current: true, ...extra };
}

test("the reported case: 10 timeouts are not 10/10 caught, and the score is unavailable", () => {
  // an older server sent killed: 10 and score: 1 for this report
  const c = mutationCounts(result(Array.from({ length: 10 }, () => mutant("timeout", { detail: "killed after 60s (counts as caught)" })),
    { killed: 10, score: 1 }));
  assert.equal(c.killed, 0);
  assert.equal(c.timeouts, 10);
  assert.equal(formatScore(c), "unavailable");
  assert.match(mutationHeadline(c), /^0 of 10 attempted mutants were detected/);
  assert.match(mutationHeadline(c), /10 timed out \(not counted as detected\)/);
});

test("a timeout is shown as a timeout with an honest explanation", () => {
  const s = mutantStatus(mutant("timeout", { detail: "killed after 60s (counts as caught)" }));
  assert.equal(s.label, "timeout");
  assert.equal(s.explanation, "Execution exceeded 60 seconds. Test detection could not be confirmed.");
  assert.doesNotMatch(s.label + s.explanation, /caught/);
});

test("every backend outcome has a distinct label, and only killed is green", () => {
  const outcomes: Mutant["outcome"][] = ["killed", "survived", "timeout", "error", "inconclusive", "invalid"];
  const labels = outcomes.map((o) => mutantStatus(mutant(o)).label);
  assert.equal(new Set(labels).size, outcomes.length);
  assert.deepEqual(outcomes.filter((o) => OUTCOME[o].tone === "emerald"), ["killed"]);
  for (const o of outcomes) assert.ok(mutantStatus(mutant(o)).explanation.length > 10, o);
});

test("mixed outcomes: score = killed / (killed + survived), unresolved excluded and visible", () => {
  const c = mutationCounts(result([
    ...Array.from({ length: 6 }, () => mutant("killed")), mutant("survived"), mutant("survived"),
    mutant("survived", { verdict: "equivalent", verdict_reason: "same behaviour" }),
    mutant("timeout"), mutant("error"), mutant("inconclusive"), mutant("invalid"),
  ], { sampled: 13 }));
  assert.deepEqual([c.killed, c.survived, c.equivalent, c.timeouts, c.errors, c.inconclusive, c.invalid], [6, 2, 1, 1, 1, 1, 1]);
  assert.equal(c.evaluated, 8);
  assert.equal(c.attempted, 12);
  assert.equal(formatScore(c), "75 %");
  assert.match(sampleCaveat(c), /13 of 303 mutation sites were sampled; this measures a sample, not overall correctness/);
  assert.match(sampleCaveat(c), /3 attempted mutant\(s\) have no clear result/);
});

test("nothing evaluated: no score, and the headline says so", () => {
  const c = mutationCounts(result([mutant("invalid")]));
  assert.equal(c.score, null);
  assert.equal(mutationHeadline(c), "No mutant could be executed; test strength is not measured.");
});

test("a partial run says it is partial", () => {
  const c = mutationCounts(result([mutant("killed"), mutant("survived")], { sampled: 5, complete: false, interrupted: "cancelled" }));
  assert.match(mutationHeadline(c), /Partial run: 2 of 5 sampled mutants have a result/);
});

test("a small evaluated sample is called out", () => {
  const c = mutationCounts(result([mutant("killed"), mutant("killed")], { sampled: 2 }));
  assert.equal(formatScore(c), "100 %");
  assert.match(sampleCaveat(c), /rests on only 2 evaluated/);
});
