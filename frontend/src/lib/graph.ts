// Pure graph helpers for the Living Blueprint: which nodes to show, where to put them, and what an impact reaches.
// The graph itself always comes from the stored trace (backend); nothing here invents links.
import type { BlueprintNode, TraceEdge } from "./types";

export const COLUMNS = [
  { layer: 0, title: "Requirements" },
  { layer: 1, title: "Use cases & decisions" },
  { layer: 2, title: "Design" },
  { layer: 3, title: "Code" },
  { layer: 4, title: "Tests" },
] as const;

export const NODE_W = 220;
export const NODE_H = 58;
export const COL_GAP = 90;
export const ROW_GAP = 14;

export interface GraphOptions {
  /** show method-level code symbols ("code:Task.complete"); off by default to keep the graph readable */
  symbols: boolean;
  /** show actors and design decisions */
  context: boolean;
  /** case-insensitive text filter on id and label */
  query: string;
}

export function isVisible(node: BlueprintNode, options: GraphOptions): boolean {
  if (!options.symbols && node.type === "code") return false;
  if (!options.context && (node.type === "actor" || node.type === "decision")) return false;
  return true;
}

export function adjacency(edges: TraceEdge[]): Map<string, Set<string>> {
  const adj = new Map<string, Set<string>>();
  const link = (a: string, b: string) => {
    if (!adj.has(a)) adj.set(a, new Set());
    adj.get(a)!.add(b);
  };
  for (const e of edges) {
    link(e.source, e.target);
    link(e.target, e.source);
  }
  return adj;
}

/**
 * Hubs connect many unrelated things: a component contains every class of a layer and is deployed by every deployment
 * file, an actor takes part in every use case, a file contains every class of its module. Like the backend impact
 * analysis (tools/codetrace.py), a walk reaches a hub but never passes THROUGH one that is not a seed; requirements
 * are never even entered (crossing them would drag in unrelated work). Deployment links are only followed from a
 * deployment file.
 */
export const HUB_TYPES = new Set(["requirement", "component", "actor", "file"]);

export function reach(edges: TraceEdge[], types: Map<string, string>, seeds: string[], maxDepth = 4): Map<string, number> {
  const deploySeed = seeds.some((s) => edges.some((e) => e.kind === "deploys" && e.source === s));
  const adj = adjacency(deploySeed ? edges : edges.filter((e) => e.kind !== "deploys"));
  const seen = new Map<string, number>(seeds.map((s) => [s, 0]));
  const queue = [...seeds];
  while (queue.length) {
    const current = queue.shift()!;
    const d = seen.get(current)!;
    if (d >= maxDepth) continue;
    if (!seeds.includes(current) && HUB_TYPES.has(types.get(current) ?? "")) continue;   // reached, not crossed
    for (const next of adj.get(current) ?? []) {
      if (seen.has(next)) continue;
      if (types.get(next) === "requirement" && !seeds.includes(next)) continue;
      seen.set(next, d + 1);
      queue.push(next);
    }
  }
  return seen;
}

/** The nodes to draw: everything (filtered by options), or the neighbourhood of a focus node. */
export function visibleNodes(nodes: BlueprintNode[], edges: TraceEdge[], options: GraphOptions, focus: string | null): BlueprintNode[] {
  let shown = nodes.filter((n) => isVisible(n, options));
  if (focus) {
    const types = new Map(nodes.map((n) => [n.id, n.type]));
    const near = reach(edges, types, [focus]);
    shown = shown.filter((n) => near.has(n.id));
  }
  const q = options.query.trim().toLowerCase();
  if (q) shown = shown.filter((n) => n.id.toLowerCase().includes(q) || n.label.toLowerCase().includes(q));
  return shown;
}

/** Column layout: one column per layer, rows sorted by type then id (numeric ids in numeric order). */
export function layout(nodes: BlueprintNode[]): Map<string, { x: number; y: number }> {
  const byLayer = new Map<number, BlueprintNode[]>();
  for (const n of nodes) {
    const layer = Math.max(0, Math.min(4, n.layer));
    if (!byLayer.has(layer)) byLayer.set(layer, []);
    byLayer.get(layer)!.push(n);
  }
  const positions = new Map<string, { x: number; y: number }>();
  for (const [layer, list] of byLayer) {
    list.sort((a, b) => a.type.localeCompare(b.type) || naturalCompare(a.id, b.id));
    list.forEach((n, i) => positions.set(n.id, { x: layer * (NODE_W + COL_GAP), y: i * (NODE_H + ROW_GAP) }));
  }
  return positions;
}

export function naturalCompare(a: string, b: string): number {
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
}

/** Edges between visible nodes only, de-duplicated. */
export function visibleEdges(edges: TraceEdge[], visible: Set<string>): TraceEdge[] {
  const seen = new Set<string>();
  return edges.filter((e) => {
    const key = `${e.source}>${e.target}>${e.kind}`;
    if (!visible.has(e.source) || !visible.has(e.target) || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export type Highlight = "selected" | "confirmed" | "direct" | "inferred";

/** Merge an impact overlay into one lookup: a node's strongest relation wins. */
export function overlay(items: { id: string; relation: "confirmed" | "direct" | "inferred" }[], selected: string | null): Map<string, Highlight> {
  const rank: Record<Highlight, number> = { selected: 0, confirmed: 1, direct: 2, inferred: 3 };
  const map = new Map<string, Highlight>();
  for (const item of items) {
    const prev = map.get(item.id);
    if (!prev || rank[item.relation] < rank[prev]) map.set(item.id, item.relation);
  }
  if (selected) map.set(selected, "selected");
  return map;
}

/**
 * Crossing reduction without a layout dependency: a few barycenter sweeps order every column by the mean position of
 * its neighbours in the adjacent column, so related nodes line up and edges cross less. Deterministic (ties keep the
 * natural id order).
 */
export function orderedLayout(nodes: BlueprintNode[], edges: TraceEdge[], sweeps = 4): Map<string, { x: number; y: number }> {
  const byLayer = new Map<number, BlueprintNode[]>();
  for (const n of nodes) {
    const layer = Math.max(0, Math.min(4, n.layer));
    if (!byLayer.has(layer)) byLayer.set(layer, []);
    byLayer.get(layer)!.push(n);
  }
  const layers = [...byLayer.keys()].sort((a, b) => a - b);
  const order = new Map<number, string[]>();
  for (const l of layers) order.set(l, byLayer.get(l)!.sort((a, b) => a.type.localeCompare(b.type) || naturalCompare(a.id, b.id)).map((n) => n.id));
  const adj = adjacency(edges);
  const rank = new Map<string, number>();
  const refresh = () => order.forEach((ids) => ids.forEach((id, i) => rank.set(id, i)));
  refresh();
  const layerOf = new Map(nodes.map((n) => [n.id, Math.max(0, Math.min(4, n.layer))]));
  for (let s = 0; s < sweeps; s++) {
    const sequence = s % 2 === 0 ? layers.slice(1) : layers.slice(0, -1).reverse();
    for (const l of sequence) {
      const neighbourLayer = s % 2 === 0 ? l - 1 : l + 1;
      const ids = order.get(l)!;
      const score = new Map<string, number>();
      ids.forEach((id, i) => {
        const ns = [...(adj.get(id) ?? [])].filter((o) => layerOf.get(o) === neighbourLayer && rank.has(o));
        score.set(id, ns.length ? ns.reduce((sum, o) => sum + rank.get(o)!, 0) / ns.length : i);
      });
      ids.sort((a, b) => score.get(a)! - score.get(b)! || naturalCompare(a, b));
      refresh();
    }
  }
  const positions = new Map<string, { x: number; y: number }>();
  for (const l of layers) order.get(l)!.forEach((id, i) => positions.set(id, { x: l * (NODE_W + COL_GAP), y: i * (NODE_H + ROW_GAP) }));
  return positions;
}

/** Counts edge crossings between adjacent columns (used to check that ordering helps). */
export function crossings(edges: TraceEdge[], positions: Map<string, { x: number; y: number }>): number {
  const segs = edges.map((e) => [positions.get(e.source), positions.get(e.target)]).filter((p): p is [{ x: number; y: number }, { x: number; y: number }] => !!p[0] && !!p[1])
    .map(([a, b]) => (a.x <= b.x ? [a, b] : [b, a])).filter(([a, b]) => b.x - a.x === NODE_W + COL_GAP);
  let count = 0;
  for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) {
    const [a1, b1] = segs[i];
    const [a2, b2] = segs[j];
    if (a1.x !== a2.x) continue;
    if ((a1.y - a2.y) * (b1.y - b2.y) < 0) count++;
  }
  return count;
}

export interface RequirementPath {
  /** direct: linked to the requirement itself (its id is on the element, or the element implements such a class) */
  useCases: string[];
  design: string[];
  code: string[];
  tests: string[];
  /** supporting dependencies: components holding the direct classes, classes taking part in its use-case sequences */
  supporting: { design: string[]; code: string[] };
  /** reachable through longer stored paths (bounded, hubs not crossed): related, not responsible */
  indirect: string[];
}

/**
 * The artefacts behind one requirement, in three tiers. Transitive reachability is never shown as implementation
 * responsibility: REQ-1 "Register a customer" used to list the booking classes (through the shared Domain component)
 * and .dockerignore (through "deploys") as its implementation.
 */
export function requirementPath(nodes: BlueprintNode[], edges: TraceEdge[], requirementId: string): RequirementPath {
  const types = new Map(nodes.map((n) => [n.id, n.type]));
  const typeOf = (id: string) => types.get(id) ?? "";
  const linked = (id: string) => edges.filter((e) => e.source === id || e.target === id).map((e) => (e.source === id ? e.target : e.source));
  const toReq = linked(requirementId);
  const sort = (ids: Iterable<string>) => [...new Set(ids)].filter((id) => types.has(id)).sort(naturalCompare);

  const useCases = sort(toReq.filter((id) => typeOf(id) === "use-case"));
  const classes = sort(toReq.filter((id) => typeOf(id) === "class"));
  const tests = sort(toReq.filter((id) => typeOf(id) === "test"));
  // code: symbols linked to the requirement, or implementing a direct class (and their methods), and their files
  const symbols = new Set(toReq.filter((id) => typeOf(id) === "code"));
  for (const e of edges) {
    if (e.kind === "implements" && classes.includes(e.target) && typeOf(e.source) === "code") symbols.add(e.source);
  }
  for (const e of edges) {
    if (e.kind === "member of" && symbols.has(e.target) && typeOf(e.source) === "code") symbols.add(e.source);
  }
  const isDeploy = (id: string) => nodes.find((n) => n.id === id)?.detail === "deployment artefact";
  const filesOf = (syms: Set<string>) => sort(edges.filter((e) => e.kind === "contains" && syms.has(e.target) && typeOf(e.source) === "file" && !isDeploy(e.source)).map((e) => e.source));
  const code = filesOf(symbols);

  // supporting: components holding direct classes or naming the requirement; classes in the use cases' sequences
  const components = sort([...toReq.filter((id) => typeOf(id) === "component"),
    ...edges.filter((e) => e.kind === "contains" && classes.includes(e.target) && typeOf(e.source) === "component").map((e) => e.source)]);
  const sequences = new Set(edges.filter((e) => e.kind === "illustrates" && useCases.includes(e.target)).map((e) => e.source));
  const helperClasses = sort(edges.filter((e) => e.kind === "involves" && sequences.has(e.source) && !classes.includes(e.target)).map((e) => e.target));
  const helperSymbols = new Set(edges.filter((e) => e.kind === "implements" && helperClasses.includes(e.target) && typeOf(e.source) === "code").map((e) => e.source));
  const supportingCode = filesOf(helperSymbols).filter((f) => !code.includes(f));

  const shown = new Set([requirementId, ...useCases, ...classes, ...tests, ...code, ...components, ...helperClasses, ...supportingCode, ...sequences]);
  const near = reach(edges, types, [requirementId]);
  const indirect = sort([...near.keys()].filter((id) => !shown.has(id) && ["class", "component", "file", "use-case"].includes(typeOf(id)) && !isDeploy(id)));
  return { useCases, design: classes, code, tests, supporting: { design: [...components, ...helperClasses], code: supportingCode }, indirect };
}
