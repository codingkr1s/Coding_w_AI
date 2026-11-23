import assert from "node:assert/strict";
import { test } from "node:test";

import { flatGrouping, groupRequirements, isGroupOpen, visibleIds } from "./groups.ts";

let n = 0;
const req = (title: string, type = "functional") => ({ id: `REQ-${++n}`, title, statement: "The system shall x.", type, priority: "must", acceptance_criteria: [], source: [] });
const make = (titles: string[], nfr: string[] = []) => {
  n = 0;
  return [...titles.map((t) => req(t)), ...nfr.map((t) => req(t, "non-functional"))] as never[];
};
const partition = (reqs: { id: string }[], g: ReturnType<typeof groupRequirements>) => {
  const ids = g.groups.flatMap((x) => x.ids);
  assert.equal(ids.length, reqs.length, "no requirement lost or duplicated");
  assert.deepEqual([...ids].sort(), reqs.map((r) => r.id).sort());
};

// Titles of the real ExpenseTracker project in workspace/ (10 functional, 0 non-functional).
const EXPENSE = ["Interactive Menu Navigation", "Add Expense Record", "Expense Amount Validation", "Optional Expense Date Input", "Unique Numeric ID Assignment", "List All Expenses", "Delete Expense by ID", "Total Spending by Category", "CSV Data Persistence", "CSV Data Loading"];

test("ExpenseTracker: shared subjects become groups and nothing is lost", () => {
  const reqs = make(EXPENSE);
  const g = groupRequirements(reqs);
  assert.equal(g.mode, "grouped");
  partition(reqs, g);
  const labels = g.groups.map((x) => x.label);
  assert.ok(labels.includes("Expense"));
  assert.ok(labels.includes("CSV"));
  assert.equal(g.groups.find((x) => x.label === "Expense")!.ids.length, 5);
  assert.equal(g.groups.find((x) => x.label === "CSV")!.ids.length, 2);
  assert.equal(g.groups.at(-1)!.kind, "other");
});

test("verbs at the start of titles do not glue unrelated requirements together", () => {
  const reqs = make(["Add Expense", "Add Category", "Edit Expense", "Edit Category", "Delete Expense", "Delete Category"]);
  const g = groupRequirements(reqs);
  partition(reqs, g);
  assert.equal(g.mode, "grouped");
  assert.deepEqual(g.groups.map((x) => x.label).sort(), ["Category", "Expense"]);
});

test("non-functional requirements form one quality group", () => {
  const reqs = make([...EXPENSE], ["Response within one second", "Works offline"]);
  const g = groupRequirements(reqs);
  partition(reqs, g);
  const q = g.groups.find((x) => x.kind === "quality")!;
  assert.equal(q.ids.length, 2);
  assert.equal(q.label, "Quality & constraints");
});

test("a project without a trustworthy structure is shown as a plain list", () => {
  const titles = ["Add Task with Title", "Reject Empty Task Title", "Optional Task Due Date", "List Open Tasks", "List Completed and All Tasks", "Mark Task as Done", "Delete Task", "Persistent SQLite Storage", "CLI Subcommand Interface"];
  const reqs = make(titles);
  const g = groupRequirements(reqs);
  partition(reqs, g);
  assert.equal(g.mode, "flat");
  assert.equal(g.groups.length, 1);
});

test("too few requirements, or none: flat, never an error", () => {
  assert.equal(groupRequirements(make(["A one", "A two"])).mode, "flat");
  const empty = groupRequirements([]);
  assert.equal(empty.mode, "flat");
  assert.deepEqual(empty.groups[0].ids, []);
});

test("grouping is deterministic and keeps document order inside groups", () => {
  const reqs = make(EXPENSE);
  const a = groupRequirements(reqs);
  const b = groupRequirements(reqs);
  assert.deepEqual(a, b);
  const nums = a.groups.find((x) => x.label === "Expense")!.ids.map((id) => Number(id.slice(4)));
  assert.deepEqual(nums, [...nums].sort((x, y) => x - y));
});

test("random titles always produce a partition (no loss, no duplicates)", () => {
  const words = ["alpha", "beta", "gamma", "delta", "report", "export", "import", "login", "search", "filter", "store", "load"];
  let seed = 7;
  const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
  for (let run = 0; run < 200; run++) {
    const count = 1 + Math.floor(rnd() * 14);
    const titles = Array.from({ length: count }, () => Array.from({ length: 1 + Math.floor(rnd() * 3) }, () => words[Math.floor(rnd() * words.length)]).join(" "));
    const reqs = make(titles, rnd() > 0.5 ? ["Fast"] : []);
    partition(reqs, groupRequirements(reqs));
  }
});

// --- "By topic" / "All" (regression: "All" showed an empty list because the flat group was never marked open) ---

const LIBRARY = ["Log in", "Log out", "Search the catalogue", "View book details", "Borrow a copy", "Return a copy", "Renew a loan", "View own loans",
  "Flag overdue loans", "Overdue loans dashboard", "Create a book", "Edit a book", "Delete a book", "Add a copy", "Remove a copy", "Create member account",
  "Deactivate member account", "Create librarian account", "Seed the first administrator", "Loan limit per member"];
const LIBRARY_NFR = ["Response time", "Password hashing", "Runs in one Docker container", "Data survives restarts", "Accessible forms"];

test("scenario A: with 25 requirements, every requirement is reachable in both views", () => {
  const reqs = make(LIBRARY, LIBRARY_NFR) as { id: string }[];
  assert.equal(reqs.length, 25);
  const topics = groupRequirements(reqs as never[]);
  partition(reqs, topics);
  const all = flatGrouping(reqs.map((r) => r.id));
  // "All" right after "By topic", with no topic expanded: the open set of the topic view must not hide anything.
  assert.deepEqual(visibleIds(all, new Set()), reqs.map((r) => r.id));
  assert.deepEqual(visibleIds(all, new Set(["Expense"])), reqs.map((r) => r.id));
  // "By topic" with everything expanded shows every requirement once.
  assert.equal(visibleIds(topics, new Set(topics.groups.map((g) => g.key))).length, 25);
  assert.equal(visibleIds(topics, new Set()).length, topics.mode === "flat" ? 25 : 0);
});

test("the All view keeps functional and non-functional requirements in document order", () => {
  const reqs = make(["Add task", "List tasks"], ["Fast startup"]) as { id: string }[];
  assert.deepEqual(visibleIds(flatGrouping(reqs.map((r) => r.id)), new Set()), ["REQ-1", "REQ-2", "REQ-3"]);
});

test("one requirement and no requirements are handled", () => {
  assert.deepEqual(visibleIds(flatGrouping(["REQ-1"]), new Set()), ["REQ-1"]);
  assert.deepEqual(visibleIds(flatGrouping([]), new Set()), []);
  assert.equal(groupRequirements([]).mode, "flat");
  assert.ok(isGroupOpen(flatGrouping(["REQ-1"]), new Set(), "all"));
});
