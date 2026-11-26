import assert from "node:assert/strict";
import { test } from "node:test";

import { chatContextOf, draftProblem, keepsRequirementFocus, MAX_MESSAGE } from "./assistant.ts";

test("the context carries the page and only what the page shows", () => {
  assert.deepEqual(chatContextOf("tests", null, null, {}), { view: "tests" });
  assert.deepEqual(chatContextOf("code", null, "class:Task", { file: "taskflow/services.py" }),
    { view: "code", element: "class:Task", file: "taskflow/services.py" });
  assert.deepEqual(chatContextOf("changes", null, null, { change_id: "CH-3" }), { view: "changes", change_id: "CH-3" });
  // a requirement in focus wins over a selected graph element
  assert.deepEqual(chatContextOf("requirements", "REQ-1", "class:Task", {}), { view: "requirements", requirement_id: "REQ-1" });
});

test("a draft is checked before it is sent; nothing is cleared for a problem", () => {
  assert.equal(draftProblem("   ", false, false), "empty");
  assert.equal(draftProblem("why?", true, false), "busy");
  assert.equal(draftProblem("why?", false, true), "busy");          // a second click while sending
  assert.match(draftProblem("x".repeat(MAX_MESSAGE + 1), false, false) ?? "", /limit is 8000.*kept/);
  assert.equal(draftProblem("x".repeat(MAX_MESSAGE), false, false), null);
});

test("a requirement focus ends when the developer leaves P1 unless it was kept", () => {
  assert.equal(keepsRequirementFocus("requirements", false), true);
  assert.equal(keepsRequirementFocus("tests", false), false);
  assert.equal(keepsRequirementFocus("tests", true), true);
});

test("a selected element the server would reject is not sent; the message still goes through (QA FE-11)", () => {
  assert.deepEqual(chatContextOf("design", null, "component:Web UI (React)", {}), { view: "design" });
  assert.deepEqual(chatContextOf("design", null, "class:Task", {}), { view: "design", element: "class:Task" });
});
