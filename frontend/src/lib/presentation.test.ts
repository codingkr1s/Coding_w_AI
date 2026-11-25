import assert from "node:assert/strict";
import { test } from "node:test";

import { assistantSuggestions, contextMessages, conversation, dedupeConsecutive, displayStatus, elementLabel, generationState, nextAction, phaseStatuses, provenance } from "./presentation.ts";
import type { ChatMessage, ProjectMeta } from "./types.ts";

const IDS = ["requirements", "design", "refinement", "code", "tests", "deploy", "maintenance"] as const;

function meta(overrides: Record<string, { status: string; note?: string }> = {}, versions: Record<string, number> = {}): ProjectMeta {
  const phases: Record<string, { status: string; updated_at: number; note: string }> = {};
  for (const id of IDS) phases[id] = { status: "locked", updated_at: 0, note: "", ...(overrides[id] ?? {}) };
  return { id: "p", name: "P", description: "", created_at: 0, phases, cost: { usd: 0, input_tokens: 0, output_tokens: 0, calls: 0 }, versions, approved_versions: {}, basis: {} } as never;
}

const idle = { busy: false };

test("a phase that is ready is never shown as in progress", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "approved" }, code: { status: "active", note: "Ready to generate code" } });
  assert.equal(phaseStatuses(m, idle).code, "ready");
  assert.equal(phaseStatuses(m, { busy: true, jobPhase: "tests" }).code, "ready");
  assert.equal(phaseStatuses(m, { busy: true, jobPhase: "code" }).code, "working");
});

test("working only while a job runs; an interrupted active phase is not reported as working", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "active", note: "The Architect is designing" } });
  assert.equal(phaseStatuses(m, { busy: true, jobPhase: "" }).design, "working");
  assert.equal(phaseStatuses(m, idle).design, "ready");
});

test("open questions need input; refinement follows the design until it is approved", () => {
  assert.equal(displayStatus("requirements", { status: "active", note: "Waiting for your answers", updated_at: 0 }, idle), "needs_input");
  const review = meta({ requirements: { status: "approved" }, design: { status: "review" }, refinement: { status: "active", note: "0 errors, 2 warnings" } });
  assert.equal(phaseStatuses(review, idle).refinement, "needs_review");
  const done = meta({ design: { status: "approved" }, refinement: { status: "approved" } });
  assert.equal(phaseStatuses(done, idle).refinement, "approved");
});

test("next action precedence: running > failure > pending changes > blocking issues > review > stale > ready", () => {
  const base = { requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" } };
  assert.equal(nextAction({ meta: meta(base), busy: true, busyLabel: "generating code" }).kind, "working");
  assert.equal(nextAction({ meta: meta({ ...base, tests: { status: "failed", note: "2 failing" } }), busy: false, pendingChanges: 1 }).kind, "fix");
  assert.equal(nextAction({ meta: meta({ ...base, code: { status: "review" } }), busy: false, pendingChanges: 2 }).kind, "changes");
  const issues = nextAction({ meta: meta({ ...base, code: { status: "review" } }), busy: false, codeBlocking: 4 });
  assert.equal(issues.kind, "issues");
  assert.match(issues.title, /4 issues must be resolved/);
  assert.equal(issues.cta, "Review issues");
  assert.equal(nextAction({ meta: meta({ ...base, code: { status: "review" } }), busy: false }).cta, "Review code");
  const designReview = { requirements: { status: "approved" }, design: { status: "review" }, refinement: { status: "active" } };
  const blocked = nextAction({ meta: meta(designReview), busy: false, designBlocking: { findings: 11, causes: 1 } });
  assert.equal(blocked.kind, "issues");
  assert.match(blocked.title, /11 blocking issues from 1 root cause/);
  assert.equal(blocked.cta, "Resolve design issues");  // not "Review design": approving is not the next step
  assert.equal(blocked.view, "review");
  assert.equal(nextAction({ meta: meta(designReview), busy: false, designBlocking: { findings: 0, causes: 0 } }).cta, "Review design");
  const ready = nextAction({ meta: meta({ ...base, code: { status: "active", note: "Ready to generate code" } }), busy: false });
  assert.equal(ready.kind, "start");
  assert.equal(ready.cta, "Go to code generation");   // a button only promises what it does: it opens the phase
  const stale = nextAction({ meta: meta({ ...base, code: { status: "approved" }, tests: { status: "approved" }, deploy: { status: "stale", note: "Code changed by CH-2" } }), busy: false });
  assert.match(stale.title, /changed since its last deployment validation/);
});

test("the assistant suggests nothing generic; only an explanation of the selected element", () => {
  const approved = meta({ requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" } }, { requirements: 2, design: 3 });
  const views = ["overview", "requirements", "design", "review", "code", "tests", "deploy", "changes", "blueprint"];
  assert.deepEqual(views.flatMap((v) => assistantSuggestions(v, approved, idle)), []);                       // no element selected
  const s = assistantSuggestions("design", approved, idle, "class:BookService");
  assert.equal(s.length, 1);
  assert.equal(s[0].label, "Explain class BookService");
  assert.ok(!/approve|generate|alternative/i.test(s[0].text));
  assert.deepEqual(assistantSuggestions("design", approved, { busy: true }, "class:BookService"), []);
  assert.deepEqual(assistantSuggestions("requirements", approved, idle, "REQ-2"), []);                      // own focus panel
  assert.deepEqual(assistantSuggestions("design", meta(), idle, "class:X"), []);                            // nothing designed yet
  assert.equal(elementLabel("UC-3"), "UC-3");
});

test("scenario D: one conversation across views; status lines are hidden, not deleted", () => {
  const history = [msg("1", "developer", "why this layering?", {}, "developer"), msg("2", "architect", "Because"),
    msg("3", "system", "CH-1 is ready for review", { change_id: "CH-1" }, "system"), { ...msg("4", "system", "Design v3 approved.", {}, "system"), kind: "approval" },
    { ...msg("5", "system", "Something went wrong while generating code", {}, "system"), kind: "error" }, msg("6", "engineer", "I generated 8 files", { artefact: "code" })];
  const { shown, hidden } = conversation(history, false);
  assert.deepEqual(shown.map((m) => m.id), ["1", "2", "5", "6"]);          // the same in every view
  assert.equal(hidden, 2);
  assert.equal(conversation(history, true).shown.length, 6);
});

function msg(id: string, agent: string, text: string, payload: Record<string, unknown> = {}, role: ChatMessage["role"] = "agent"): ChatMessage {
  return { id, ts: 0, role, agent, kind: "text", text, payload };
}

test("the assistant shows the messages of the current context, not old design reviews in the code view", () => {
  const history = [msg("1", "reviewer", "Review result"), msg("2", "developer", "why?", {}, "developer"), msg("3", "architect", "Because"),
    msg("4", "engineer", "I generated 8 files", { artefact: "code" }), msg("5", "system", "CH-1 ready", { change_id: "CH-1" })];
  assert.deepEqual(contextMessages(history, "code").map((m) => m.id), ["4"]);
  assert.deepEqual(contextMessages(history, "design").map((m) => m.id), ["1", "2", "3"]);
  assert.deepEqual(contextMessages(history, "changes").map((m) => m.id), ["5"]);
  assert.equal(contextMessages(history, "blueprint").length, 5);                         // no phase context: full history
});

test("exact consecutive repeats are dropped, different messages stay", () => {
  const list = [msg("1", "system", "CH-1 ready"), msg("2", "system", "CH-1 ready"), msg("3", "system", "CH-2 ready")];
  assert.deepEqual(dedupeConsecutive(list).map((m) => m.id), ["1", "3"]);
});

test("provenance tells simulated artefacts from real ones", () => {
  assert.equal(provenance([{ task: "developer.models", model: "mock:fixtures", status: "ok" }], "developer."), "mock");
  assert.equal(provenance([{ task: "developer.models", model: "openrouter:deepseek", status: "ok" }], "developer."), "real");
  assert.equal(provenance([], "developer."), "none");
});

// --- code generation: one truthful state (regression: "Ready to generate code" was shown while generating) ---------

test("scenario F: while code is generated the screen says so, never 'Ready to generate'", () => {
  const phase = { status: "active", note: "The Developer is implementing the design", updated_at: 0 } as const;
  const base = { id: "code", phase, jobLabel: /generating code/i, hasResult: false, prerequisiteMet: true, noun: "application" };
  assert.equal(generationState({ ...base, busy: true, busyLabel: "generating code", jobPhase: "code" }).stage, "running");
  // after a reload the SSE label is gone; the persisted job still says it is this phase's job
  assert.equal(generationState({ ...base, busy: true, busyLabel: "", jobPhase: "code" }).stage, "running");
  // busy with something else (e.g. the chat): the phase is ready, not running
  const ready = { ...base, phase: { status: "active", note: "Ready to generate code", updated_at: 0 } as const };
  assert.equal(generationState({ ...ready, busy: true, busyLabel: "handling your message", jobPhase: "" }).stage, "ready");
  assert.equal(generationState({ ...ready, busy: false }).title, "Ready to generate application");
});

test("after generation, failure and interruption the state is explicit", () => {
  const base = { id: "code", busy: false, jobLabel: /generating code/i, prerequisiteMet: true, noun: "application" };
  assert.equal(generationState({ ...base, phase: { status: "review", note: "", updated_at: 0 }, hasResult: true }).stage, "done");
  const failed = generationState({ ...base, phase: { status: "failed", note: "Something went wrong while generating code: timeout", updated_at: 0 }, hasResult: false });
  assert.equal(failed.stage, "failed");
  assert.equal(failed.title, "Application generation failed");
  const interrupted = generationState({ ...base, phase: { status: "failed", note: "Interrupted while generating code; retry", updated_at: 0 }, hasResult: false });
  assert.equal(interrupted.stage, "interrupted");
  assert.match(interrupted.title, /Generation interrupted/);
  assert.equal(generationState({ ...base, phase: { status: "locked", note: "", updated_at: 0 }, hasResult: false, prerequisiteMet: false }).stage, "blocked");
});

test("scenario 8: a classified failure becomes the next action with its recovery", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" }, code: { status: "failed", note: "budget" } });
  m.last_failure = { label: "generating code", phase: "code", at: 0, category: "budget", title: "Wingman's AI budget for this project is reached", detail: "", recovery: "Raise the limit under Activity & budget, then run the step again.", retry: false, resumable: true, resets_at: null };
  const next = nextAction({ meta: m, busy: false });
  assert.equal(next.kind, "fix");
  assert.equal(next.title, "Wingman's AI budget for this project is reached");
  assert.equal(next.cta, "Open Activity & budget");
  assert.equal(next.view, "activity");
  m.last_failure = { ...m.last_failure, category: "interrupted", title: "The previous job (generating code) was interrupted by a restart" };
  assert.equal(nextAction({ meta: m, busy: false }).cta, "Open Code");
  assert.equal(nextAction({ meta: m, busy: true }).kind, "working");      // a running job wins over an old failure
});

test("screen questions appear only where there is evidence to explain, and never while the agents work", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "approved" }, code: { status: "approved" }, tests: { status: "failed" }, deploy: { status: "failed" } }, { requirements: 1, design: 1, code: 3, testrun: 2, deploy: 1 });
  assert.deepEqual(assistantSuggestions("tests", m, idle).map((s) => s.label), ["Explain the failing tests", "What is not verified yet?"]);
  assert.deepEqual(assistantSuggestions("deploy", m, idle).map((s) => s.label), ["Why did the deployment fail?", "How do I run it?"]);
  assert.deepEqual(assistantSuggestions("tests", m, { busy: true }), []);
  assert.deepEqual(assistantSuggestions("overview", m, idle), []);                     // no generic prompts
  assert.ok(assistantSuggestions("tests", m, idle).every((s) => !/approve|generate|run the tests|apply/i.test(s.text))); // explain only
});

test("a fallback offer points to the budget panel where the developer decides", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "approved" }, code: { status: "failed" } }, { requirements: 1, design: 1 });
  m.last_failure = { label: "generating code", phase: "code", at: 0, category: "fallback_offer", title: "The primary model could not take this step; g:flash could", detail: "", recovery: "Allow g:flash once…", retry: true, resumable: true, resets_at: null, offer: { model: "g:flash", reason: "provider_unavailable", reason_text: "", from: "a:m" } };
  const n = nextAction({ meta: m, busy: false });
  assert.equal(n.view, "activity");
  assert.equal(n.cta, "Decide on the fallback");
});

test("B8: the deployment phase says 'approved · not verified' and asks for the checks", () => {
  const m = meta({ requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" }, code: { status: "approved" },
    tests: { status: "approved" }, deploy: { status: "approved" }, maintenance: { status: "active", note: "Watching for drift and changes" } });
  assert.equal(phaseStatuses(m, { busy: false, deployVerified: false }).deploy, "approved_unverified");
  assert.equal(phaseStatuses(m, { busy: false, deployVerified: true }).deploy, "approved");
  assert.equal(phaseStatuses(m, { busy: false }).deploy, "approved");             // no deployment info: unchanged
  const next = nextAction({ meta: m, busy: false, deployVerified: false });
  assert.equal(next.cta, "Verify the deployment");
  assert.equal(next.view, "deploy");
});
