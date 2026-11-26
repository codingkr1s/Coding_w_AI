import assert from "node:assert/strict";
import { test } from "node:test";

import { parse } from "./useHashRoute.ts";

test("an unknown view in the URL falls back to the overview (QA FE-10)", () => {
  assert.deepEqual(parse("#/p/todo/foo"), { projectId: "todo", view: "overview" });
  assert.deepEqual(parse("#/p/todo/tests"), { projectId: "todo", view: "tests" });
  assert.deepEqual(parse("#/p/todo/trace"), { projectId: "todo", view: "blueprint" });
  assert.deepEqual(parse("#/"), { projectId: null, view: "home" });
});
