import assert from "node:assert/strict";
import { test } from "node:test";

import { layout, NODE_H, NODE_W, overlay, reach, ROW_GAP, visibleEdges, visibleNodes } from "./graph.ts";
import type { BlueprintNode, TraceEdge } from "./types.ts";

const node = (id: string, type: BlueprintNode["type"], layer: number, label = id): BlueprintNode => ({ id, type, label, detail: "", status: "approved", reasons: [], layer });

const nodes: BlueprintNode[] = [
  node("REQ-1", "requirement", 0, "Add task"),
  node("REQ-2", "requirement", 0, "Delete task"),
  node("REQ-10", "requirement", 0, "Persist"),
  node("UC-1", "use-case", 1),
  node("class:Task", "class", 2),
  node("class:TaskService", "class", 2),
  node("code:TaskService.add", "code", 3),
  node("file:app/services.py", "file", 3),
  node("test:t.py::test_add", "test", 4),
  node("actor:User", "actor", 1),
];
const edge = (source: string, target: string, kind = "x"): TraceEdge => ({ source, target, kind, detail: "" });
const edges: TraceEdge[] = [
  edge("UC-1", "REQ-1", "realizes"),
  edge("UC-1", "REQ-2", "realizes"),
  edge("class:TaskService", "REQ-1", "implements"),
  edge("code:TaskService.add", "class:TaskService", "implements"),
  edge("file:app/services.py", "code:TaskService.add", "contains"),
  edge("test:t.py::test_add", "REQ-1", "verifies"),
  edge("actor:User", "UC-1", "participates in"),
];

test("method symbols, actors and decisions are hidden unless asked for", () => {
  const shown = visibleNodes(nodes, edges, { symbols: false, context: false, query: "" }, null).map((n) => n.id);
  assert.ok(!shown.includes("code:TaskService.add"));
  assert.ok(!shown.includes("actor:User"));
  assert.equal(visibleNodes(nodes, edges, { symbols: true, context: true, query: "" }, null).length, nodes.length);
});

test("focus shows the neighbourhood without crossing other requirements", () => {
  const shown = new Set(visibleNodes(nodes, edges, { symbols: true, context: true, query: "" }, "REQ-1").map((n) => n.id));
  assert.ok(shown.has("UC-1") && shown.has("class:TaskService") && shown.has("test:t.py::test_add") && shown.has("file:app/services.py"));
  assert.ok(!shown.has("REQ-2"), "REQ-2 is only reachable through UC-1 and is another requirement");
});

test("reach reports distances from the seed", () => {
  const types = new Map(nodes.map((n) => [n.id, n.type]));
  const d = reach(edges, types, ["REQ-1"]);
  assert.equal(d.get("REQ-1"), 0);
  assert.equal(d.get("class:TaskService"), 1);
  assert.equal(d.get("code:TaskService.add"), 2);
});

test("layout puts layers in columns and sorts ids naturally", () => {
  const pos = layout(nodes.filter((n) => n.type === "requirement" || n.type === "class"));
  assert.equal(pos.get("REQ-1")!.x, 0);
  assert.equal(pos.get("class:Task")!.x, 2 * (NODE_W + 90));
  assert.deepEqual([pos.get("REQ-1")!.y, pos.get("REQ-2")!.y, pos.get("REQ-10")!.y], [0, NODE_H + ROW_GAP, 2 * (NODE_H + ROW_GAP)]);
});

test("edges are kept only between visible nodes", () => {
  const visible = new Set(["UC-1", "REQ-1"]);
  assert.deepEqual(visibleEdges([...edges, edges[0]], visible).map((e) => `${e.source}>${e.target}`), ["UC-1>REQ-1"]);
});

test("search filters by id and label", () => {
  const shown = visibleNodes(nodes, edges, { symbols: false, context: false, query: "delete" }, null).map((n) => n.id);
  assert.deepEqual(shown, ["REQ-2"]);
});

test("overlay keeps the strongest relation and marks the selection", () => {
  const map = overlay([{ id: "a", relation: "inferred" }, { id: "a", relation: "confirmed" }, { id: "b", relation: "direct" }], "c");
  assert.equal(map.get("a"), "confirmed");
  assert.equal(map.get("b"), "direct");
  assert.equal(map.get("c"), "selected");
});

import { crossings, orderedLayout, requirementPath } from "./graph.ts";

test("barycenter ordering never increases crossings and lines related nodes up", () => {
  const ns = [node("REQ-1", "requirement", 0), node("REQ-2", "requirement", 0), node("UC-1", "use-case", 1), node("UC-2", "use-case", 1)];
  const es = [edge("UC-2", "REQ-1"), edge("UC-1", "REQ-2")];
  const naive = layout(ns);
  const ordered = orderedLayout(ns, es);
  assert.ok(crossings(es, ordered) <= crossings(es, naive));
  assert.equal(crossings(es, ordered), 0);
});

test("hubs are reached but not crossed, and deployment links are not followed", () => {
  const ns = [...nodes, node("component:Domain", "component", 2), node("file:Dockerfile", "file", 3)];
  const es = [...edges, edge("component:Domain", "class:TaskService", "contains"), edge("component:Domain", "class:Task", "contains"),
    edge("file:Dockerfile", "component:Domain", "deploys")];
  const d = reach(es, new Map(ns.map((n) => [n.id, n.type])), ["REQ-1"]);
  assert.ok(d.has("component:Domain"));
  assert.ok(!d.has("class:Task"), "Task is only reachable through the shared component");
  assert.ok(!d.has("file:Dockerfile"), "deployment files are not reached from a requirement");
});

test("the requirement path separates direct implementation, supporting dependencies and indirect links", () => {
  const ns = [...nodes, node("component:Domain", "component", 2), node("class:Booking", "class", 2), node("SEQ-1", "sequence", 2),
    node("class:Repo", "class", 2), node("code:Repo", "code", 3), node("file:app/repo.py", "file", 3),
    { ...node("file:.dockerignore", "file", 3), detail: "deployment artefact" }];
  const es = [...edges, edge("component:Domain", "class:TaskService", "contains"), edge("component:Domain", "class:Booking", "contains"),
    edge("file:.dockerignore", "component:Domain", "deploys"), edge("SEQ-1", "UC-1", "illustrates"), edge("SEQ-1", "class:Repo", "involves"),
    edge("code:Repo", "class:Repo", "implements"), edge("file:app/repo.py", "code:Repo", "contains")];
  const path = requirementPath(ns, es, "REQ-1");
  assert.deepEqual(path.design, ["class:TaskService"]);
  assert.deepEqual(path.code, ["file:app/services.py"]);
  assert.deepEqual(path.supporting.design, ["component:Domain", "class:Repo"]);
  assert.deepEqual(path.supporting.code, ["file:app/repo.py"]);
  assert.ok(!path.code.includes("file:.dockerignore") && !path.indirect.includes("file:.dockerignore"));
  assert.ok(!path.design.includes("class:Booking") && !path.supporting.design.includes("class:Booking"));
});

test("the requirement path collects use cases, design, code files and tests", () => {
  const ns = [...nodes, node("file:app/services.py", "file", 3)];
  const path = requirementPath(ns, edges, "REQ-1");
  assert.deepEqual(path.useCases, ["UC-1"]);
  assert.deepEqual(path.design, ["class:TaskService"]);
  assert.deepEqual(path.code, ["file:app/services.py"]);
  assert.deepEqual(path.tests, ["test:t.py::test_add"]);
});
