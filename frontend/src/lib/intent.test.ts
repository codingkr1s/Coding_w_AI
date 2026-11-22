import assert from "node:assert/strict";
import { test } from "node:test";

import { guessIntent } from "./intent.ts";

test("natural requests map to the expected workflow", () => {
  assert.equal(guessIntent("Add a priority field to tasks.").kind, "requirement");
  assert.equal(guessIntent("Users should be able to cancel reservations.").kind, "requirement");
  assert.equal(guessIntent("Fix an error when deleting an item.").kind, "bug");
  assert.equal(guessIntent("A task with an empty title is accepted although it should be rejected").kind, "bug");
  assert.equal(guessIntent("A task with an empty title is accepted, but it must be rejected.").kind, "bug");
  assert.equal(guessIntent("Deleting a done task should not be possible").kind, "bug");
  assert.equal(guessIntent("Update the architecture to use SQLite.").kind, "design");
  assert.equal(guessIntent("Make the shipping provider a replaceable adapter behind an interface").kind, "design");
  assert.equal(guessIntent("I edited the code by hand, reconcile it with the design").kind, "code");
  assert.equal(guessIntent("Improve the test coverage of the CLI").kind, "tests");
});

test("the guess explains itself and an empty request falls back to a requirement change", () => {
  const g = guessIntent("The export crashes on empty lists");
  assert.equal(g.kind, "bug");
  assert.match(g.reason, /crashes/);
  assert.equal(guessIntent("").kind, "requirement");
});
