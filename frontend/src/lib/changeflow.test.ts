import assert from "node:assert/strict";
import { test } from "node:test";

import { actionsFor, blockerDetail, CHANGE_STEPS, compactSteps, completionText, headline, positionOf, statusBadge } from "./changeflow.ts";
import type { ChangePlan, ChangeStatus } from "./types.ts";

function plan(status: ChangeStatus, extra: Partial<ChangePlan> = {}): ChangePlan {
  return {
    id: "CH-1", kind: "requirement", status, request: "x", created_at: 0, updated_at: 0, base_versions: {}, understanding: "",
    requirements_diff: {}, design_diff: {}, unexpected_changes: {}, impact: [], affected_files: [], affected_classes: [],
    tests_to_run: [], tests_to_write: [], findings: [], risks: [], resolution_options: [], resolution: "", code_note: "",
    verification: null, repair_rounds: 0, steps: [], applied: [], partial: false, error: "", llm_calls: 0, llm_cached: 0,
    source: "studio", ...extra,
  };
}

test("every status maps to a step of the flow", () => {
  const statuses: ChangeStatus[] = ["draft", "analyzing", "awaiting_approval", "applying", "awaiting_code_approval", "verifying", "completed",
    "verification_failed", "failed", "rejected", "conflict", "restored"];
  for (const s of statuses) {
    const p = positionOf(plan(s));
    assert.ok(p.current >= 0 && p.current < CHANGE_STEPS.length, s);
  }
  assert.deepEqual(positionOf(plan("awaiting_approval")), { current: 2, state: "waiting" });
  assert.deepEqual(positionOf(plan("completed")), { current: 4, state: "done" });
});

test("a failure after a partial write is shown at execution, before any write at analysis", () => {
  assert.equal(positionOf(plan("failed", { applied: ["requirements v3"] })).current, 3);
  assert.equal(positionOf(plan("failed")).current, 0);
});

test("waiting plans offer approve and reject; code plans offer their resolutions", () => {
  assert.deepEqual(actionsFor(plan("awaiting_approval")).map((a) => a.id), ["approve", "reject", "reanalyze"]);
  const code = actionsFor(plan("awaiting_approval", { kind: "code", resolution_options: ["code_to_design", "design_to_code", "defer"] }));
  assert.deepEqual(code.filter((a) => a.id === "approve").map((a) => (a as { resolution?: string }).resolution), ["code_to_design", "design_to_code", "defer"]);
  assert.match(actionsFor(plan("awaiting_code_approval", { code_files: 2 }))[0].label, /2 file changes/);
});

test("repair is offered until the limit, restore only when something was applied", () => {
  assert.deepEqual(actionsFor(plan("verification_failed", { restorable: true })).map((a) => a.id), ["repair", "restore"]);
  assert.deepEqual(actionsFor(plan("verification_failed", { repair_rounds: 2, restorable: true })).map((a) => a.id), ["restore"]);
  assert.deepEqual(actionsFor(plan("completed")).map((a) => a.id), []);
  assert.deepEqual(actionsFor(plan("analyzing")), []);
});

test("the headline says whether the developer must act and never claims an unapplied change", () => {
  assert.equal(headline(plan("awaiting_approval")).needsYou, true);
  assert.match(headline(plan("awaiting_approval")).text, /Nothing has been applied/);
  assert.equal(headline(plan("verifying")).needsYou, false);
  assert.match(headline(plan("failed", { partial: true })).text, /partial/);
});

// --- intent-first Change Studio: blocked plans, honest completion (regression cases CH-1 and CH-2) -------------

test("a missing precondition offers the way forward, never a retry that cannot help", () => {
  // CH-2 as recorded before "blocked" existed: failed, the API derives the blocker from the stored message.
  const ch2 = plan("failed", { kind: "tests", blocker: "no_tests", error: "There are no generated tests yet; generate them in P5 first." });
  const ids = actionsFor(ch2).map((a) => a.id);
  assert.ok(!ids.includes("reanalyze"), "no 'Try again'");
  assert.deepEqual(ids, ["open", "choose-kind", "reject"]);
  assert.equal((actionsFor(ch2)[0] as { view: string }).view, "tests");
  assert.match(headline(ch2).text, /no generated tests yet\. Nothing was changed/);
  assert.equal(statusBadge(ch2).text, "Blocked");
});

test("a missing file asks to pick an existing file first", () => {
  const p = plan("blocked", { kind: "edit", blocker: "missing_file", candidates: ["pkg/templates/login.html"] });
  assert.deepEqual(actionsFor(p).map((a) => a.id), ["pick-file", "choose-kind", "reject"]);
  assert.equal((actionsFor(p)[0] as { primary?: boolean }).primary, true);
  assert.deepEqual(positionOf(p), { current: 0, state: "stopped" });
});

test("a real failure still offers a retry", () => {
  assert.deepEqual(actionsFor(plan("failed", { error: "The model timed out" })).map((a) => a.id), ["reanalyze", "reanalyze", "reject"]);
});

test("a completed design change without tests says exactly what was written and that nothing was tested", () => {
  // CH-1: routed as a design change; only the design was written, no file was edited, no test ran.
  const ch1 = plan("completed", { kind: "design", applied: ["design v6"], verification: { ran_at: 1, code_version: 1, tests_ran: false, runner: "", passed: 0, failed: 0, errors: 0, failing_tests: [], affected_requirements: {}, structural_differences: 0, note: "No tests exist yet, so behaviour is unverified." } });
  const text = headline(ch1).text;
  assert.match(text, /Applied: design v6\. No code file was changed\./);
  assert.match(text, /Behavioural tests were not run \(no tests exist yet\)/);
  assert.doesNotMatch(text, /verified/i);
  assert.equal(statusBadge(ch1).text, "Applied · not tested");
});

test("an applied edit reports the checked file and does not claim behavioural verification", () => {
  const edit = plan("completed", { kind: "edit", applied: ["code v3 (1 file(s))"], verification: { ran_at: 1, code_version: 3, tests_ran: false, runner: "", passed: 0, failed: 0, errors: 0, failing_tests: [], affected_requirements: {}, structural_differences: 0, files_checked: ["pkg/login.html"], note: "No tests exist yet, so behaviour is unverified." } });
  assert.match(completionText(edit), /^File edit applied: pkg\/login\.html\. The changed lines were verified on disk\. Behavioural tests were not run/);
  assert.equal(statusBadge(edit).text, "Applied · not tested");
  const tested = plan("completed", { kind: "edit", applied: ["code v3"], verification: { ...edit.verification!, tests_ran: true, passed: 12 } });
  assert.equal(statusBadge(tested).text, "Verified by tests");
  assert.match(completionText(tested), /The tests ran after the change: 12 passed/);
});

test("tests that failed before the change are not blamed on it", () => {
  const p = plan("completed", { kind: "edit", applied: ["code v3"], verification: { ran_at: 1, code_version: 3, tests_ran: true, runner: "docker", passed: 4, failed: 4, errors: 52, failing_tests: [], preexisting_failures: Array.from({ length: 56 }, (_, i) => `t${i}`), affected_requirements: {}, structural_differences: 0, files_checked: ["a.html"], note: "" } });
  assert.match(completionText(p), /56 were already failing before it, no new failure/);
  assert.equal(statusBadge(p).text, "Applied · no new failures");
});

test("repeated attempts collapse into one timeline entry with a count; the reason is not repeated", () => {
  const step = (action: string, detail = "") => ({ ts: 0, actor: "system", action, detail, status: "ok" });
  const steps = [step("Asked"), ...Array.from({ length: 5 }, () => [step("Analysis started"), step("Analysis failed", "no tests")]).flat(), step("Changed the kind")];
  const compact = compactSteps(steps);
  assert.deepEqual(compact.map((c) => [c.step.action, c.repeats]), [["Asked", 1], ["Analysis started", 5], ["Analysis failed", 5], ["Changed the kind", 1]]);
  assert.match(blockerDetail({ blocker: "no_tests", error: "There are no generated tests yet; generate them in P5 first." }), /choose another kind of change/);
  assert.equal(blockerDetail({ blocker: "missing_file", error: "logon.html was not found in the generated code." }), "logon.html was not found in the generated code.");
});

test("an edit waiting for approval says the file is unchanged", () => {
  const p = plan("awaiting_code_approval", { kind: "edit", code_files: 1 });
  assert.match(headline(p).text, /file is unchanged until you apply it/);
  assert.equal(actionsFor(p)[0].label, "Apply the edit");
});

test("the code update after an Architecture approval requests a proposal; it never re-approves the design", () => {
  const p = plan("awaiting_approval", { kind: "design", source: "design_approval", design_from: 6, design_to: 7, resolution_options: ["propose_code", "keep_code"] });
  const actions = actionsFor(p);
  assert.deepEqual(actions.map((a) => a.id), ["approve", "approve", "reject"]);
  assert.match(actions[0].label, /focused code proposal \(1 AI call\)/);
  assert.ok((actions[0] as { primary?: boolean }).primary);
  assert.match(headline(p).text, /Design v7 is approved, but the code was built from design v6/);
  const diff = plan("awaiting_code_approval", { kind: "design", source: "design_approval", design_to: 7, code_files: 1 });
  assert.deepEqual(actionsFor(diff).map((a) => a.id), ["approve-code", "reject"]);
  assert.match(headline(diff).text, /already approved/);
});

test("passing regression tests with untested new behaviour is not 'verified by tests'", () => {
  const verification = { ran_at: 0, code_version: 15, tests_ran: true, runner: "docker", passed: 120, failed: 0, errors: 0, failing_tests: [],
    affected_requirements: {}, structural_differences: 0, note: "", evidence: "executed" as const, untested_symbols: ["BookingService.get_active_booking_count"] };
  const done = plan("completed", { kind: "design", applied: ["design v8", "code v15 (1 file(s))"], verification });
  assert.notEqual(statusBadge(done).text, "Verified by tests");
  assert.match(statusBadge(done).text, /Regression passed/);
  assert.match(completionText(done), /no test covers the new BookingService\.get_active_booking_count/);
});

test("B5: a plan superseded by a newer approved design is not shown as an actionable update", () => {
  const stale = plan("conflict", { kind: "design", error: "Design v9 was approved in Architecture after this plan was made … The current code update is CH-6.",
    steps: [{ ts: 0, actor: "system", action: "Superseded by CH-6", detail: "", status: "warning" }] });
  assert.equal(statusBadge(stale).text, "Superseded");
  assert.equal(headline(stale).needsYou, false);
  assert.match(headline(stale).text, /CH-6/);
  const plain = plan("conflict");
  assert.equal(statusBadge(plain).text, "Version conflict");
  assert.equal(headline(plain).needsYou, true);
});

test("a user-visible change says whether the page that shows it changed", () => {
  const verification = { ran_at: 0, code_version: 5, tests_ran: true, runner: "docker", passed: 10, failed: 0, errors: 0, failing_tests: [],
    affected_requirements: {}, structural_differences: 0, note: "", evidence: "executed" as const,
    ui_check: "updated" as const, ui_files_changed: ["game/main.py"] };
  const done = plan("completed", { kind: "requirement", applied: ["requirements v3", "code v5 (2 file(s))"], verification });
  assert.match(completionText(done), /The page that shows it changed too \(game\/main\.py\)/);
  const unknown = plan("completed", { kind: "requirement", applied: ["code v5 (1 file(s))"], verification: { ...verification, ui_check: "not_found" as const, ui_files_changed: [] } });
  assert.match(completionText(unknown), /found no file that renders the page/);
});
