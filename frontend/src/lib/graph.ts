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
 * Nodes reachable from `seeds` (undirected), with their distance. Like the backend impact analysis, a walk never
 * passes THROUGH another requirement: requirements are hubs, and crossing them would drag in unrelated work.
 */
export function reach(edges: TraceEdge[], types: Map<string, string>, seeds: string[], maxDepth = 4): Map<string, number> {
  const adj = adjacency(edges);
  const seen = new Map<string, number>(seeds.map((s) => [s, 0]));
  const queue = [...seeds];
  while (queue.length) {
    const current = queue.shift()!;
    const d = seen.get(current)!;
    if (d >= maxDepth) continue;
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
