import assert from "node:assert/strict";
import { test } from "node:test";

import { architectureStage, isArchitectureView, revisionLabel } from "./architecture.ts";

test("old P2/P3 links open the right part of the one Architecture workspace", () => {
  assert.equal(architectureStage("review"), "review");          // #/…/review (P3) opens review & refine
  assert.equal(architectureStage("classes"), "explore");
  assert.equal(architectureStage("revisions"), "revisions");
  assert.ok(isArchitectureView("design") && isArchitectureView("review") && !isArchitectureView("code"));
});

test("scenario C: the developer can tell the original design from a revision", () => {
  assert.equal(revisionLabel({ version: 1, agent: "architect", summary: "Initial design" }, 0), "original design");
  assert.equal(revisionLabel({ version: 3, agent: "architect", summary: "Targeted fix: added Librarian" }, 3), "revision (approved)");
  assert.equal(revisionLabel({ version: 4, agent: "architect", summary: "CH-2: shipping adapter" }, 3), "changed by CH-2");
  assert.equal(revisionLabel({ version: 5, agent: "system", summary: "Repaired: restored the actor" }, 3), "repaired without AI");
});
