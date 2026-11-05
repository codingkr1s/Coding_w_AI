import assert from "node:assert/strict";
import { test } from "node:test";

import { reqFlow } from "./reqflow.ts";

const q = { understanding: "u", questions: [{ id: "Q1", question: "?", why: "w", options: [], default: "d" }], answers: [] };
const base = { status: "active" as const, note: "", hasDoc: false, pendingQuestions: false, clarifications: null };
const states = (f: ReturnType<typeof reqFlow>) => f.steps.map((s) => s.state).join(",");

test("a new project is still understanding the idea", () => {
  const f = reqFlow(base);
  assert.equal(f.stage, "understanding");
  assert.equal(states(f), "current,upcoming,upcoming,upcoming");
});

test("open questions make step 2 the current one", () => {
  const f = reqFlow({ ...base, pendingQuestions: true, clarifications: { rounds: [q] } });
  assert.equal(f.stage, "clarify");
  assert.equal(states(f), "done,current,upcoming,upcoming");
});

test("after the answers the Analyst is drafting (step 3)", () => {
  const f = reqFlow({ ...base, clarifications: { rounds: [{ ...q, answers: [{ question_id: "Q1", question: "?", answer: "a", used_default: false }] }] } });
  assert.equal(f.stage, "drafting");
  assert.equal(states(f), "done,done,current,upcoming");
});

test("a document in review is step 3; approval is still ahead", () => {
  const f = reqFlow({ ...base, status: "review", hasDoc: true, clarifications: { rounds: [q] } });
  assert.equal(f.stage, "review");
  assert.equal(states(f), "done,done,current,upcoming");
});

test("no questions were asked: step 2 is shown as skipped, not as done", () => {
  const f = reqFlow({ ...base, status: "review", hasDoc: true, clarifications: { rounds: [{ understanding: "u", questions: [], answers: [] }] } });
  assert.equal(f.steps[1].state, "skipped");
});

test("approved means all four steps are finished", () => {
  const f = reqFlow({ ...base, status: "approved", hasDoc: true, clarifications: { rounds: [q] } });
  assert.equal(f.stage, "approved");
  assert.equal(states(f), "done,done,done,done");
});

test("an edit after approval reopens the review and says so", () => {
  const f = reqFlow({ ...base, status: "review", note: "Changed after approval", hasDoc: true, clarifications: { rounds: [q] } });
  assert.equal(f.stage, "reopened");
  assert.equal(f.steps[2].state, "current");
  assert.equal(f.steps[3].state, "upcoming");
});

test("a failed phase never shows later steps as reached", () => {
  const f = reqFlow({ ...base, status: "failed" });
  assert.equal(f.stage, "failed");
  assert.equal(states(f), "done,upcoming,upcoming,upcoming");
});
