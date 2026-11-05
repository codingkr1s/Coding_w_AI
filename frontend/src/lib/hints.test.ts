import assert from "node:assert/strict";
import { test } from "node:test";

import { hintsFor } from "./hints.ts";

const base = { summary: "s", user_roles: [], assumptions: [], out_of_scope: [] };
const req = (over: Record<string, unknown> = {}) => ({ id: "REQ-1", title: "t", statement: "The system shall do it.", type: "functional", priority: "must", acceptance_criteria: ["Given a, when b, then c."], source: [], ...over });

test("a clean document has no hints except the missing non-functional notice", () => {
  const hints = hintsFor({ ...base, requirements: [req()] } as never);
  assert.equal(hints.length, 1);
  assert.match(hints[0].text, /non-functional/);
});

test("it never invents requirements: hints only describe what is stored", () => {
  const hints = hintsFor({ ...base, requirements: [req(), req({ id: "REQ-2", type: "non-functional" })] } as never);
  assert.deepEqual(hints, []);
});

test("missing or malformed acceptance criteria are flagged per requirement", () => {
  const hints = hintsFor({ ...base, requirements: [req({ acceptance_criteria: [] }), req({ id: "REQ-2", acceptance_criteria: ["It works"] }), req({ id: "REQ-3", type: "non-functional" })] } as never);
  assert.ok(hints.some((h) => h.id === "REQ-1" && /no acceptance criteria/.test(h.text)));
  assert.ok(hints.some((h) => h.id === "REQ-2" && /Given \/ When \/ Then/.test(h.text)));
});

test("statements that do not say what the system shall do are flagged", () => {
  const hints = hintsFor({ ...base, requirements: [req({ statement: "Users like tasks." }), req({ id: "REQ-2", type: "non-functional" })] } as never);
  assert.ok(hints.some((h) => h.id === "REQ-1" && /shall/.test(h.text)));
});

test("no must requirement is called out", () => {
  const hints = hintsFor({ ...base, requirements: [req({ priority: "should" }), req({ id: "REQ-2", type: "non-functional", priority: "should" })] } as never);
  assert.ok(hints.some((h) => /must/.test(h.text)));
});
