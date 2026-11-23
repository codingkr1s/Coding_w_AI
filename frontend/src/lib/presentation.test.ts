import assert from "node:assert/strict";
import { test } from "node:test";

import { assistantSuggestions, contextMessages, dedupeConsecutive, displayStatus, nextAction, phaseStatuses, provenance } from "./presentation.ts";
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

test("the assistant never suggests approving or generating, and adapts to the view", () => {
  const approved = meta({ requirements: { status: "approved" }, design: { status: "approved" }, refinement: { status: "approved" } }, { requirements: 2, design: 3 });
  const all = ["overview", "requirements", "design", "code", "tests", "deploy", "changes", "blueprint"].flatMap((v) => assistantSuggestions(v, approved, idle));
  assert.ok(all.every((s) => !/approve|generate/i.test(s.label)));
  assert.ok(assistantSuggestions("design", approved, idle).every((s) => !/Change the design/.test(s.label)));   // approved: changes go to the Change Studio
  assert.deepEqual(assistantSuggestions("design", approved, { busy: true }), []);
  assert.deepEqual(assistantSuggestions("requirements", meta(), idle), []);                                 // nothing to ask about yet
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
