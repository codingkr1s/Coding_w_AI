import type { Trace, TraceNode } from "./types";

// Element references use the trace-graph ids: "REQ-1", "UC-2", "SEQ-1", "DD-3",
// "class:Task", "component:Task API", "actor:User", "node:Browser".

export function nodeKind(ref: string): TraceNode["type"] | "node" | "unknown" {
  if (/^REQ-\d+$/.test(ref)) return "requirement";
  if (/^UC-\d+$/.test(ref)) return "use-case";
  if (/^SEQ-\d+$/.test(ref)) return "sequence";
  if (/^DD-\d+$/.test(ref)) return "decision";
  if (ref.startsWith("class:")) return "class";
  if (ref.startsWith("component:")) return "component";
  if (ref.startsWith("actor:")) return "actor";
  if (ref.startsWith("node:")) return "node";
  if (ref.startsWith("file:")) return "file";
  if (ref.startsWith("code:")) return "code";
  if (ref.startsWith("test:")) return "test";
  return "unknown";
}

export function refLabel(ref: string): string {
  const colon = ref.indexOf(":");
  return colon > 0 && !/^[A-Z]+-\d+$/.test(ref) ? ref.slice(colon + 1) : ref;
}

const CHIP: Record<string, string> = {
  requirement: "bg-sky-500/10 text-sky-300 ring-sky-400/25 hover:bg-sky-500/20",
  "use-case": "bg-violet-500/10 text-violet-300 ring-violet-400/25 hover:bg-violet-500/20",
  sequence: "bg-indigo-500/10 text-indigo-300 ring-indigo-400/25 hover:bg-indigo-500/20",
  decision: "bg-amber-500/10 text-amber-300 ring-amber-400/25 hover:bg-amber-500/20",
  class: "bg-emerald-500/10 text-emerald-300 ring-emerald-400/25 hover:bg-emerald-500/20",
  component: "bg-teal-500/10 text-teal-300 ring-teal-400/25 hover:bg-teal-500/20",
  actor: "bg-pink-500/10 text-pink-300 ring-pink-400/25 hover:bg-pink-500/20",
  node: "bg-slate-500/10 text-slate-300 ring-slate-400/25 hover:bg-slate-500/20",
  file: "bg-orange-500/10 text-orange-300 ring-orange-400/25 hover:bg-orange-500/20",
  code: "bg-lime-500/10 text-lime-300 ring-lime-400/25 hover:bg-lime-500/20",
  test: "bg-cyan-500/10 text-cyan-300 ring-cyan-400/25 hover:bg-cyan-500/20",
  unknown: "bg-slate-500/10 text-slate-300 ring-slate-400/25 hover:bg-slate-500/20",
};

export function chipClasses(ref: string): string {
  return CHIP[nodeKind(ref)];
}

export const KIND_LABEL: Record<string, string> = {
  requirement: "Requirement",
  "use-case": "Use case",
  sequence: "Sequence diagram",
  decision: "Design decision",
  class: "Class",
  component: "Component",
  actor: "Actor",
  node: "Deployment node",
  file: "File",
  code: "Code symbol",
  test: "Test",
};

/** Map a diagram hyperlink (#wm:<kind>:<id>) to a trace node id. */
export function linkToRef(href: string): string | null {
  const match = /^#wm:([a-z]+):(.+)$/.exec(href);
  if (!match) return null;
  const [, kind, raw] = match;
  const ident = decodeURIComponent(raw);
  if (kind === "uc") return ident;
  return `${kind}:${ident}`;
}

/** Resolve loose references from LLM output ("Task", "UC-2") to trace node ids. */
export function resolveRef(ref: string, trace: Trace | null): string {
  if (!trace) return ref;
  const ids = new Set(trace.nodes.map((n) => n.id));
  if (ids.has(ref)) return ref;
  for (const prefix of ["class:", "component:", "actor:"]) {
    if (ids.has(prefix + ref)) return prefix + ref;
  }
  return ref;
}
