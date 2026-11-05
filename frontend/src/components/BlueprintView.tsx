import { AlertTriangle, ArrowUpRight, Check, ChevronLeft, ChevronRight, ListTree, Waypoints } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { nodeKind } from "../lib/refs";
import type { Trace, TraceEdge, TraceNode, TraceRow } from "../lib/types";
import { ViewHeader } from "./ViewHeader";
import { Badge, Card, cn, EmptyState, FIELD, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

/**
 * Living Blueprint: pick a requirement and follow it through the design into code and tests.
 * Every node and every line comes from the stored trace graph (requirement ids on use cases, classes, methods,
 * code symbols found by AST, and @pytest.mark.requirement markers on tests). A missing link is shown as a gap, never filled in.
 */

interface Col {
  key: string;
  title: string;
  hint: string;
  ids: string[];
  empty: string;
  stripe: string;
}

const NODE_W = 176;
const NODE_H = 46;
const GAP_Y = 10;
const COL_X = [0, 214, 428, 642];
const TOP = 34;

const STRIPE = { requirement: "bg-sky-500", "use-case": "bg-violet-500", class: "bg-emerald-500", file: "bg-orange-500", test: "bg-cyan-500" } as Record<string, string>;
const VIEW_FOR: Record<string, string> = { requirement: "requirements", "use-case": "design", class: "design", sequence: "design", component: "design", decision: "design", file: "code", code: "code", test: "tests" };

function columns(row: TraceRow): Col[] {
  return [
    { key: "req", title: "Requirement", hint: "What was asked for", ids: [row.id], empty: "", stripe: STRIPE.requirement },
    { key: "design", title: "Design", hint: "Use cases and classes that realise it", ids: [...row.use_cases, ...row.classes.map((c) => `class:${c}`)], empty: "No use case or class references this requirement yet.", stripe: STRIPE.class },
    { key: "code", title: "Code", hint: "Files that implement those classes", ids: row.code.map((f) => `file:${f}`), empty: "No code yet. Generate it in P4 once the design is approved.", stripe: STRIPE.file },
    { key: "tests", title: "Tests", hint: "Tests tagged with this requirement", ids: row.tests, empty: "No test verifies this requirement.", stripe: STRIPE.test },
  ];
}

function labelOf(id: string, nodes: Map<string, TraceNode>): string {
  const n = nodes.get(id);
  if (n) return id.startsWith("file:") ? n.label.split("/").pop()! : id.startsWith("test:") ? n.label.replace(/ \(.*\)$/, "") : n.label;
  return id.includes(":") ? id.split(":").slice(1).join(":") : id;
}

export function BlueprintView({ state, selected, onSelect, goto }: ViewProps) {
  const trace = state.trace;
  const rows = trace?.matrix ?? [];
  const [pick, setPick] = useState<string | null>(null);
  const [mode, setMode] = useState<"graph" | "list">("graph");
  const [gapsOnly, setGapsOnly] = useState(false);
  const [focus, setFocus] = useState<string | null>(null);

  const nodes = useMemo(() => new Map((trace?.nodes ?? []).map((n) => [n.id, n])), [trace]);
  if (!trace || rows.length === 0) {
    return (
      <EmptyState icon={<Waypoints className="size-5" />} title="Nothing to follow yet">
        The blueprint is built from the stored links between requirements, design, code and tests. It appears once requirements exist.
      </EmptyState>
    );
  }

  const full = (r: TraceRow) => r.use_cases.length + r.classes.length > 0 && r.code.length > 0 && r.tests.length > 0;
  const gaps = (r: TraceRow) => (r.type === "functional" ? ["design", "code", "tests"].filter((k) => (k === "design" ? r.use_cases.length + r.classes.length === 0 : k === "code" ? r.code.length === 0 : r.tests.length === 0)) : []);
  const visible = gapsOnly ? rows.filter((r) => gaps(r).length > 0) : rows;
  const row = rows.find((r) => r.id === pick) ?? visible[0] ?? rows[0];
  const index = visible.findIndex((r) => r.id === row.id);
  const step = (d: number) => {
    const next = visible[index + d];
    if (next) { setPick(next.id); setFocus(null); }
  };
  const withCode = rows.filter((r) => r.code.length).length;
  const withTests = rows.filter((r) => r.tests.length).length;

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="C5"
        title="Living Blueprint"
        subtitle="Follow any requirement through the design into code and tests. Every link shown is stored in the project; missing links are shown as gaps."
        actions={
          <div className="flex rounded-lg p-0.5 ring-1 ring-inset ring-[var(--line-strong)]" role="group" aria-label="View mode">
            {(["graph", "list"] as const).map((m) => (
              <button key={m} onClick={() => setMode(m)} aria-pressed={mode === m} className={cn("flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium", mode === m ? "bg-[var(--accent-soft)] text-[var(--accent)]" : "text-slate-400 hover:text-slate-200")}>
                {m === "graph" ? <Waypoints className="size-3.5" /> : <ListTree className="size-3.5" />} {m === "graph" ? "Graph" : "List"}
              </button>
            ))}
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-400">
        <span><b className="text-slate-100">{rows.filter(full).length}</b> of {rows.length} requirements are linked through design, code and tests</span>
        <span>{withCode} with code</span>
        <span>{withTests} with tests</span>
      </div>

      {mode === "list" ? (
        <ListMode rows={rows} nodes={nodes} onSelect={onSelect} selected={selected} gaps={gaps} />
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={() => step(-1)} disabled={index <= 0} aria-label="Previous requirement" className="grid size-9 place-items-center rounded-md ring-1 ring-inset ring-[var(--line-strong)] hover:bg-[var(--surface-2)] disabled:opacity-40">
              <ChevronLeft className="size-4" />
            </button>
            <select aria-label="Requirement" value={row.id} onChange={(e) => { setPick(e.target.value); setFocus(null); }} className={cn(FIELD.replace("w-full", ""), "min-w-[260px] max-w-full flex-1 sm:max-w-md")}>
              {visible.map((r) => (
                <option key={r.id} value={r.id}>{`${r.id} · ${r.title}${gaps(r).length ? `  (gaps: ${gaps(r).join(", ")})` : ""}`}</option>
              ))}
            </select>
            <button onClick={() => step(1)} disabled={index >= visible.length - 1} aria-label="Next requirement" className="grid size-9 place-items-center rounded-md ring-1 ring-inset ring-[var(--line-strong)] hover:bg-[var(--surface-2)] disabled:opacity-40">
              <ChevronRight className="size-4" />
            </button>
            <span className="flex items-center gap-1 text-xs text-slate-500" aria-label={gaps(row).length ? `Gaps: ${gaps(row).join(", ")}` : "No gaps"}>
              {(["design", "code", "tests"] as const).map((k) => (
                <span key={k} className={cn("rounded-full px-2 py-0.5 ring-1 ring-inset", gaps(row).includes(k) ? "text-slate-500 ring-[var(--line-strong)]" : "bg-emerald-500/10 text-emerald-700 ring-emerald-500/30")}>
                  {gaps(row).includes(k) ? `no ${k}` : k}
                </span>
              ))}
            </span>
            <label className="ml-auto flex items-center gap-2 text-xs text-slate-400">
              <input type="checkbox" checked={gapsOnly} onChange={(e) => setGapsOnly(e.target.checked)} /> Only requirements with gaps
            </label>
          </div>
          <div className="min-w-0 space-y-4">
            <Card className="p-4">
              <Graph row={row} trace={trace} nodes={nodes} focus={focus} onFocus={setFocus} />
              <p className="mt-3 text-[11px] text-slate-500">Solid lines are stored links; the dashed line means “verifies”. Click a node to inspect it and highlight its links.</p>
            </Card>
            <Details id={focus ?? row.id} trace={trace} nodes={nodes} onSelect={onSelect} selected={selected} onOpen={(view) => goto(view)} />
          </div>
        </div>
      )}
    </div>
  );
}

function Graph({ row, trace, nodes, focus, onFocus }: { row: TraceRow; trace: Trace; nodes: Map<string, TraceNode>; focus: string | null; onFocus: (id: string | null) => void }) {
  const cols = columns(row);
  const rowsMax = Math.max(1, ...cols.map((c) => Math.max(1, c.ids.length)));
  const height = TOP + rowsMax * (NODE_H + GAP_Y);
  const width = COL_X[3] + NODE_W;
  const pos = new Map<string, { x: number; y: number }>();
  cols.forEach((c, ci) => {
    const n = Math.max(1, c.ids.length);
    const startY = TOP + ((rowsMax - n) * (NODE_H + GAP_Y)) / 2;
    c.ids.forEach((id, i) => pos.set(id, { x: COL_X[ci], y: startY + i * (NODE_H + GAP_Y) }));
  });

  // Real edges only: requirement -> use case / class (stored), class -> file (via code symbols found in the AST), test -> requirement.
  const edgeSet = new Map<string, { a: string; b: string; label: string }>();
  const add = (a: string, b: string, label: string) => pos.has(a) && pos.has(b) && edgeSet.set(`${a}>${b}`, { a, b, label });
  for (const e of trace.edges) {
    if (e.target === row.id && (e.kind === "realizes" || e.kind === "supports" || e.kind === "implements")) {
      if (e.source.startsWith("UC-")) add(row.id, e.source, "realizes");
      if (e.source.startsWith("class:")) add(row.id, e.source, e.kind);
      if (e.source.startsWith("code:")) {
        const cls = `class:${e.source.slice(5).split(".")[0]}`;
        add(row.id, cls, "implements");
      }
    }
    if (e.kind === "verifies" && e.target === row.id) add(e.source, row.id, "verifies");
  }
  const fileOfCode = new Map<string, string>();
  for (const e of trace.edges) if (e.kind === "contains" && e.source.startsWith("file:") && e.target.startsWith("code:")) fileOfCode.set(e.target, e.source);
  for (const e of trace.edges) {
    if (e.kind === "implements" && e.source.startsWith("code:") && e.target.startsWith("class:")) {
      const file = fileOfCode.get(e.source);
      if (file) add(e.target, file, "implemented in");
    }
  }
  const edges = [...edgeSet.values()];
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => setScale(Math.min(1, el.clientWidth / width));
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [width]);
  const active = (e: { a: string; b: string }) => focus === null || e.a === focus || e.b === focus;
  const path = (a: string, b: string) => {
    const pa = pos.get(a)!, pb = pos.get(b)!;
    const forward = pa.x < pb.x;
    const x1 = forward ? pa.x + NODE_W : pa.x, x2 = forward ? pb.x : pb.x + NODE_W;
    const y1 = pa.y + NODE_H / 2, y2 = pb.y + NODE_H / 2;
    const dx = Math.max(40, Math.abs(x2 - x1) / 2) * (forward ? 1 : -1);
    return `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
  };

  return (
    <div ref={box} className="w-full" style={{ height: height * scale }}>
    <div className="relative origin-top-left" style={{ width, height, transform: `scale(${scale})` }}>
      {cols.map((c, ci) => (
        <div key={c.key} className="absolute text-xs" style={{ left: COL_X[ci], top: 0, width: NODE_W }}>
          <div className="font-semibold uppercase tracking-wider text-slate-500">{c.title}</div>
        </div>
      ))}
      <svg className="pointer-events-none absolute inset-0" width={width} height={height} aria-hidden>
        {edges.map((e) => (
          <path key={`${e.a}>${e.b}`} d={path(e.a, e.b)} fill="none" strokeWidth={active(e) ? 1.75 : 1} className={cn("transition-all", active(e) ? "stroke-[var(--accent)]" : "stroke-[var(--line-strong)]")} strokeDasharray={e.label === "verifies" ? "4 3" : undefined} opacity={active(e) ? 0.9 : 0.5}>
            <title>{`${labelOf(e.a, nodes)} ${e.label} ${labelOf(e.b, nodes)}`}</title>
          </path>
        ))}
      </svg>
      {cols.map((c, ci) =>
        c.ids.length === 0 ? (
          <div key={c.key} className="absolute flex items-center rounded-lg px-3 text-xs leading-snug text-slate-500 ring-1 ring-dashed ring-inset ring-[var(--line-strong)]" style={{ left: COL_X[ci], top: TOP + ((rowsMax - 1) * (NODE_H + GAP_Y)) / 2, width: NODE_W, height: NODE_H + 8 }}>
            <AlertTriangle className="mr-2 size-3.5 shrink-0 text-amber-500" />
            {c.empty}
          </div>
        ) : (
          c.ids.map((id) => {
            const p = pos.get(id)!;
            const kind = nodeKind(id) === "unknown" ? "test" : nodeKind(id);
            const on = focus === id;
            return (
              <button key={id} onClick={() => onFocus(on ? null : id)} className={cn("absolute flex items-stretch overflow-hidden rounded-lg bg-[var(--surface)] text-left shadow-[var(--shadow)] ring-1 ring-inset transition-shadow hover:ring-[var(--accent)]/60", on ? "ring-2 ring-[var(--accent)]" : "ring-[var(--line-strong)]")} style={{ left: p.x, top: p.y, width: NODE_W, height: NODE_H }} aria-pressed={on} title={nodes.get(id)?.detail || id}>
                <span className={cn("w-1 shrink-0", STRIPE[kind] ?? STRIPE.test)} />
                <span className="min-w-0 flex-1 px-2.5 py-1.5">
                  <span className="block truncate font-mono text-[10px] text-slate-500">{id.startsWith("file:") ? "file" : id.startsWith("test:") ? "test" : id.startsWith("class:") ? "class" : id}</span>
                  <span className="block truncate text-[13px] font-medium text-slate-100">{labelOf(id, nodes)}</span>
                </span>
              </button>
            );
          })
        ),
      )}
    </div>
    </div>
  );
}

function Details({ id, trace, nodes, onSelect, selected, onOpen }: { id: string; trace: Trace; nodes: Map<string, TraceNode>; onSelect: (id: string) => void; selected: string | null; onOpen: (view: string) => void }) {
  const node = nodes.get(id);
  const kind = nodeKind(id);
  const related: { dir: string; other: string; kind: string }[] = [];
  trace.edges.forEach((e: TraceEdge) => {
    if (e.source === id) related.push({ dir: "to", other: e.target, kind: e.kind });
    else if (e.target === id) related.push({ dir: "from", other: e.source, kind: e.kind });
  });
  const symbols = id.startsWith("file:") ? trace.edges.filter((e) => e.source === id && e.kind === "contains").map((e) => e.target) : [];
  const view = VIEW_FOR[kind] ?? "design";
  return (
    <Card className="self-start p-4" aria-live="polite">
      <div className="flex items-center gap-2">
        <Badge tone="slate">{kind === "unknown" ? "item" : kind}</Badge>
        <span className="min-w-0 truncate font-mono text-xs text-slate-500">{id}</span>
      </div>
      <h3 className="mt-2 text-sm font-semibold leading-snug text-slate-100">{node?.label ?? id}</h3>
      {node?.detail && <p className="mt-1 text-sm leading-relaxed text-slate-400">{node.detail}</p>}
      {symbols.length > 0 && (
        <div className="mt-3">
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Symbols found in the file</div>
          <ul className="space-y-0.5 text-xs text-slate-300">{symbols.map((s) => <li key={s} className="truncate font-mono">{s.replace("code:", "")}</li>)}</ul>
        </div>
      )}
      <div className="mt-3">
        <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Stored links ({related.length})</div>
        {related.length === 0 ? (
          <p className="text-sm text-slate-500">No stored links.</p>
        ) : (
          <ul className="max-h-56 space-y-1 overflow-y-auto">
            {related.map((r, i) => (
              <li key={i} className="flex items-center gap-1.5 text-xs text-slate-400">
                <span className="w-[96px] shrink-0">{r.dir === "to" ? r.kind : `${r.kind} ←`}</span>
                <RefChip id={r.other} onSelect={onSelect} active={selected === r.other} />
              </li>
            ))}
          </ul>
        )}
      </div>
      <button onClick={() => onOpen(view)} className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
        Open in {view === "design" ? "Design" : view === "code" ? "Code" : view === "tests" ? "Tests" : "Requirements"} <ArrowUpRight className="size-3.5" />
      </button>
    </Card>
  );
}

function ListMode({ rows, nodes, onSelect, selected, gaps }: { rows: TraceRow[]; nodes: Map<string, TraceNode>; onSelect: (id: string) => void; selected: string | null; gaps: (r: TraceRow) => string[] }) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full min-w-[820px] text-left text-sm">
        <caption className="sr-only">Requirements and the artefacts linked to them</caption>
        <thead>
          <tr className="border-b border-[var(--line)] text-[11px] uppercase tracking-wider text-slate-500">
            {["Requirement", "Use cases", "Classes", "Code files", "Tests", "Gaps"].map((h) => (
              <th key={h} scope="col" className="px-3 py-2.5 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className="border-t border-[var(--line)] align-top">
              <th scope="row" className="px-3 py-2.5 text-left font-normal">
                <RefChip id={r.id} onSelect={onSelect} active={selected === r.id} />
                <div className="mt-1 max-w-[220px] text-xs text-slate-400">{r.title}</div>
              </th>
              <Cell ids={r.use_cases} onSelect={onSelect} selected={selected} />
              <Cell ids={r.classes.map((c) => `class:${c}`)} onSelect={onSelect} selected={selected} />
              <Cell ids={r.code.map((f) => `file:${f}`)} onSelect={onSelect} selected={selected} nodes={nodes} />
              <Cell ids={r.tests} onSelect={onSelect} selected={selected} nodes={nodes} />
              <td className="px-3 py-2.5 text-xs">
                {gaps(r).length === 0 ? <span className="inline-flex items-center gap-1 text-emerald-600"><Check className="size-3.5" /> none</span> : <span className="text-amber-300">{gaps(r).join(", ")}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function Cell({ ids, onSelect, selected }: { ids: string[]; onSelect: (id: string) => void; selected: string | null; nodes?: Map<string, TraceNode> }) {
  return (
    <td className="px-3 py-2.5">
      {ids.length === 0 ? <span className="text-xs text-slate-500">none</span> : <div className="flex flex-wrap gap-1">{ids.map((id) => <RefChip key={id} id={id} onSelect={onSelect} active={selected === id} />)}</div>}
    </td>
  );
}
