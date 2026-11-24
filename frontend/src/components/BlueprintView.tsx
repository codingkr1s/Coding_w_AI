import "@xyflow/react/dist/style.css";

import { Background, Controls, Handle, MiniMap, Position, ReactFlow, type Edge, type Node, type NodeProps, type ReactFlowInstance } from "@xyflow/react";
import { ArrowRight, ArrowUpRight, Check, CircleDashed, Crosshair, GitCompareArrows, ListTree, Network, RotateCcw, Route, Search, Waypoints, X } from "lucide-react";
import { memo, useEffect, useMemo, useState } from "react";

import { api } from "../lib/api";
import { COLUMNS, NODE_H, NODE_W, naturalCompare, orderedLayout, overlay, reach, requirementPath, visibleEdges, visibleNodes, type GraphOptions, type Highlight } from "../lib/graph";
import { KIND_LABEL } from "../lib/refs";
import { STATUS_META, statusMeta } from "../lib/status";
import type { BlueprintNode, BlueprintResponse, CompareResponse, ImpactItem, SemanticChange, TraceNode, TraceRow } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { StatusIcon, StatusPill } from "./StatusPill";
import { ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, FIELD, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const VIEW_FOR: Record<string, string> = { requirement: "requirements", "use-case": "design", class: "design", sequence: "design", component: "design", decision: "design", actor: "design", file: "code", code: "code", test: "tests" };
const STRIPE: Record<string, string> = { requirement: "#0ea5e9", "use-case": "#8b5cf6", decision: "#f59e0b", actor: "#ec4899", class: "#10b981", sequence: "#6366f1", component: "#14b8a6", file: "#f97316", code: "#84cc16", test: "#06b6d4" };
const HIGHLIGHT_RING: Record<Highlight, string> = { selected: "ring-2 ring-[var(--accent)]", confirmed: "ring-2 ring-violet-500", direct: "ring-2 ring-amber-500", inferred: "ring-2 ring-dashed ring-amber-400/70" };
const LARGE = 160;

type Overlay = { kind: "none" } | { kind: "selection" } | { kind: "change"; id: string };

interface ArtifactData extends Record<string, unknown> {
  node: BlueprintNode;
  highlight?: Highlight;
  dim: boolean;
}

const ArtifactNode = memo(function ArtifactNode({ data }: NodeProps<Node<ArtifactData>>) {
  const { node, highlight, dim } = data;
  const meta = statusMeta(node.status);
  return (
    <div
      className={cn("flex overflow-hidden rounded-lg bg-[var(--surface)] text-left shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line-strong)] transition-opacity",
        highlight && HIGHLIGHT_RING[highlight], dim && "opacity-35")}
      style={{ width: NODE_W, height: NODE_H }}
      title={`${node.id}\n${meta.label}: ${node.reasons[0] ?? meta.hint}`}
    >
      <Handle type="target" position={Position.Left} className="!size-1.5 !border-0 !bg-slate-400" />
      <span className="w-1 shrink-0" style={{ background: STRIPE[node.type] ?? "#94a3b8" }} />
      <div className="min-w-0 flex-1 px-2.5 py-1.5">
        <div className="flex items-center gap-1.5">
          <span className="truncate font-mono text-[10px] text-slate-500">{node.type === "requirement" || /^(UC|SEQ|DD)-/.test(node.id) ? node.id : KIND_LABEL[node.type] ?? node.type}</span>
          <span className={cn("ml-auto inline-flex shrink-0 items-center gap-0.5 rounded px-1 text-[10px] font-medium", toneText(meta.tone))}>
            <StatusIcon status={node.status} className="size-2.5" /> {meta.label}
          </span>
        </div>
        <div className="truncate text-[13px] font-medium text-slate-100">{shortLabel(node)}</div>
      </div>
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0 !bg-slate-400" />
    </div>
  );
});

const ColumnNode = memo(function ColumnNode({ data }: NodeProps<Node<{ title: string; count: number }>>) {
  return (
    <div className="flex items-baseline gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500" style={{ width: NODE_W }}>
      {data.title} <span className="font-normal normal-case tracking-normal">{data.count}</span>
    </div>
  );
});

const NODE_TYPES = { artifact: ArtifactNode, column: ColumnNode };

function toneText(tone: string): string {
  // theme-aware status colours (the old fixed shades were unreadable in dark mode)
  return { emerald: "bg-tone-success tone-success", rose: "bg-tone-danger tone-danger", amber: "bg-tone-warning tone-warning", violet: "bg-tone-accent tone-accent", sky: "bg-tone-info tone-info", slate: "bg-tone-neutral tone-neutral" }[tone] ?? "";
}

function shortLabel(n: TraceNode): string {
  if (n.type === "file") return n.label.split("/").pop() ?? n.label;
  if (n.type === "test") return n.label.replace(/ \(.*\)$/, "");
  return n.label;
}

function useDocTheme(): "light" | "dark" {
  const read = () => (document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light");
  const [theme, setTheme] = useState<"light" | "dark">(read);
  useEffect(() => {
    const obs = new MutationObserver(() => setTheme(read()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  return theme;
}

export function BlueprintView({ state, selected, onSelect, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const { data, error } = useRemote(() => api.blueprint(projectId), state.tick);
  const changes = useRemote(() => api.changes(projectId), state.tick).data ?? [];
  const [mode, setMode] = useState<"path" | "graph" | "list" | "compare">(() => {
    try {
      return sessionStorage.getItem("wingman-overlay") ? "graph" : "path";   // "show impact" links open the full graph
    } catch {
      return "path";
    }
  });
  const [focus, setFocus] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [options, setOptions] = useState<GraphOptions>({ symbols: false, context: false, query: "" });
  const [ov, setOv] = useState<Overlay>(() => {
    try {
      const id = sessionStorage.getItem("wingman-overlay");
      if (id) {
        sessionStorage.removeItem("wingman-overlay");
        return { kind: "change", id };
      }
    } catch {
      /* ignore */
    }
    return { kind: "none" };
  });
  const planId = ov.kind === "change" ? ov.id : null;
  const [planImpact, setPlanImpact] = useState<ImpactItem[] | null>(null);
  useEffect(() => {
    if (!planId) {
      setPlanImpact(null);
      return;
    }
    let alive = true;
    api.change(projectId, planId).then((p) => alive && setPlanImpact(p.impact)).catch(() => alive && setPlanImpact(null));
    return () => {
      alive = false;
    };
  }, [projectId, planId, state.tick]);

  if (error) return <EmptyState icon={<X className="size-5" />} title="The blueprint could not be loaded">{error}</EmptyState>;
  if (!data) return <div className="grid h-60 place-items-center text-sm text-slate-500">Loading the blueprint…</div>;
  if (data.nodes.length === 0) {
    return (
      <EmptyState icon={<Waypoints className="size-5" />} title="Nothing to show yet">
        The blueprint is built from the stored links between requirements, design, code and tests. It appears once requirements exist.
      </EmptyState>
    );
  }

  return (
    <div className="mx-auto max-w-[1500px] px-6 py-6">
      <ViewHeader
        title="Living Blueprint"
        subtitle="Pick a requirement and follow it into the design, the code and the tests. The full graph is there when you need the whole picture."
        actions={
          <div className="flex rounded-lg p-0.5 ring-1 ring-inset ring-[var(--line-strong)]" role="group" aria-label="View mode">
            {([["path", Route, "Requirement path"], ["graph", Network, "Full graph"], ["list", ListTree, "Matrix"], ["compare", GitCompareArrows, "Compare versions"]] as const).map(([m, Icon, label]) => (
              <button key={m} onClick={() => setMode(m)} aria-pressed={mode === m} className={cn("flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium", mode === m ? "bg-[var(--accent-soft)] text-[var(--accent)]" : "text-slate-400 hover:text-slate-200")}>
                <Icon className="size-3.5" /> {label}
              </button>
            ))}
          </div>
        }
      />
      <Summary data={data} />
      {mode === "path" && <PathMode data={data} onSelect={onSelect} goto={goto} />}
      {mode === "list" && <ListMode rows={data.matrix} nodes={data.nodes} changes={changes} projectId={projectId} onSelect={onSelect} selected={selected} />}
      {mode === "compare" && <CompareMode projectId={projectId} versions={data.versions} onSelect={onSelect} selected={selected} />}
      {mode === "graph" && (
        <GraphMode data={data} focus={focus} setFocus={setFocus} picked={picked} setPicked={setPicked} options={options} setOptions={setOptions}
          ov={ov} setOv={setOv} changes={changes.filter((c) => c.impact.length > 0)} planImpact={planImpact} onSelect={onSelect} goto={goto} />
      )}
    </div>
  );
}

function Summary({ data }: { data: BlueprintResponse }) {
  const reqs = data.nodes.filter((n) => n.type === "requirement");
  const count = (s: string) => reqs.filter((n) => n.status === s).length;
  return (
    <div className="mb-4 flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-400">
      <span><b className="text-slate-100">{count("verified")}</b> of {reqs.length} requirements verified by passing tests</span>
      {count("failing") > 0 && <span className="text-rose-300">{count("failing")} failing</span>}
      {count("modified") > 0 && <span>{count("modified")} modified since approval</span>}
      {count("missing") > 0 && <span>{count("missing")} without design</span>}
      <span className="text-slate-500">requirements v{data.versions.requirements} · design v{data.versions.design || "–"} · code v{data.versions.code || "–"}</span>
    </div>
  );
}

function GraphMode({ data, focus, setFocus, picked, setPicked, options, setOptions, ov, setOv, changes, planImpact, onSelect, goto }: {
  data: BlueprintResponse; focus: string | null; setFocus: (id: string | null) => void; picked: string | null; setPicked: (id: string | null) => void;
  options: GraphOptions; setOptions: (o: GraphOptions) => void; ov: Overlay; setOv: (o: Overlay) => void;
  changes: { id: string; request: string }[]; planImpact: ImpactItem[] | null; onSelect: (id: string) => void; goto: (view: string) => void;
}) {
  const theme = useDocTheme();
  const [flow, setFlow] = useState<ReactFlowInstance | null>(null);
  // A change overlay shows the change, not the whole project: what it changes and what is linked to that directly.
  // Possibly affected elements (longer paths) are added on request.
  const [onlyChange, setOnlyChange] = useState(true);
  const [withInferred, setWithInferred] = useState(false);
  const types = useMemo(() => new Map(data.nodes.map((n) => [n.id, n.type])), [data.nodes]);
  const changeIds = useMemo(() => (ov.kind === "change" && planImpact ? new Set(planImpact.filter((i) => withInferred || i.relation !== "inferred").map((i) => i.id)) : null), [ov, planImpact, withInferred]);
  const shown = useMemo(() => {
    const base = visibleNodes(data.nodes, data.edges, options, focus);
    return changeIds && onlyChange ? base.filter((n) => changeIds.has(n.id) || n.id === picked) : base;
  }, [data.nodes, data.edges, options, focus, changeIds, onlyChange, picked]);
  const shownIds = useMemo(() => new Set(shown.map((n) => n.id)), [shown]);
  const positions = useMemo(() => orderedLayout(shown, data.edges), [shown, data.edges]);

  const highlights = useMemo(() => {
    if (ov.kind === "change" && planImpact) return overlay(planImpact, picked);
    if (ov.kind === "selection" && picked) {
      const dist = reach(data.edges, types, [picked]);
      return overlay([...dist.entries()].filter(([id, d]) => d > 0 && id !== picked).map(([id, d]) => ({ id, relation: d === 1 ? "direct" : "inferred" })), picked);
    }
    return overlay([], picked);
  }, [ov, planImpact, picked, data.edges, types]);
  const dimming = ov.kind !== "none" && highlights.size > 1;

  const nodes = useMemo(() => {
    const artifacts: Node[] = shown.map((n) => ({ id: n.id, type: "artifact", position: positions.get(n.id)!, data: { node: n, highlight: highlights.get(n.id), dim: dimming && !highlights.has(n.id) }, draggable: false }));
    // Column titles live inside the canvas so they pan and zoom with the nodes.
    const headers: Node[] = COLUMNS.filter((c) => shown.some((n) => Math.min(4, n.layer) === c.layer)).map((c) => ({
      id: `column:${c.layer}`, type: "column", position: { x: c.layer * (NODE_W + 90), y: -40 }, selectable: false, draggable: false, focusable: false,
      data: { title: c.title, count: shown.filter((n) => Math.min(4, n.layer) === c.layer).length },
    }));
    return [...headers, ...artifacts];
  }, [shown, positions, highlights, dimming]);
  const edges: Edge[] = useMemo(
    () => visibleEdges(data.edges, shownIds).map((e) => {
      const lit = highlights.has(e.source) && highlights.has(e.target);
      return {
        id: `${e.source}>${e.target}>${e.kind}`, source: positions.get(e.source)!.x <= positions.get(e.target)!.x ? e.source : e.target,
        target: positions.get(e.source)!.x <= positions.get(e.target)!.x ? e.target : e.source, label: lit ? e.kind : undefined,
        style: { stroke: lit ? "var(--accent)" : "var(--line-strong)", strokeWidth: lit ? 1.8 : 1, strokeDasharray: e.kind === "verifies" ? "4 3" : undefined, opacity: lit ? 0.95 : dimming || highlights.size > 0 ? 0.15 : 0.45 },
        labelStyle: { fontSize: 10 }, focusable: false,
      };
    }),
    [data.edges, shownIds, highlights, positions, dimming],
  );
  useEffect(() => {
    // Fit, but never below a readable zoom: large graphs start at the top-left and are panned instead.
    flow?.fitView({ padding: 0.08, duration: 0, minZoom: 0.55, maxZoom: 1 });
    if (flow && flow.getZoom() <= 0.56) flow.setViewport({ x: 16, y: 56, zoom: 0.55 });
  }, [flow, shown.length, focus]);

  const node = picked ? data.nodes.find((n) => n.id === picked) ?? null : null;
  const reqs = data.nodes.filter((n) => n.type === "requirement");

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Blueprint controls">
        <select aria-label="Focus on a requirement" value={focus ?? ""} onChange={(e) => { setFocus(e.target.value || null); setPicked(e.target.value || null); }} className={cn(FIELD.replace("w-full", ""), "max-w-xs")}>
          <option value="">All requirements</option>
          {reqs.map((r) => <option key={r.id} value={r.id}>{`${r.id} · ${r.label}`}</option>)}
        </select>
        <label className="relative">
          <span className="sr-only">Search</span>
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-slate-500" aria-hidden />
          <input className={cn(FIELD.replace("w-full", ""), "w-48 pl-8")} placeholder="Search id or name" value={options.query} onChange={(e) => setOptions({ ...options, query: e.target.value })} />
        </label>
        <select aria-label="Highlight" value={ov.kind === "change" ? ov.id : ov.kind} onChange={(e) => setOv(e.target.value === "none" ? { kind: "none" } : e.target.value === "selection" ? { kind: "selection" } : { kind: "change", id: e.target.value })} className={cn(FIELD.replace("w-full", ""), "max-w-xs")}>
          <option value="none">No impact overlay</option>
          <option value="selection">Impact of the selected node</option>
          {changes.map((c) => <option key={c.id} value={c.id}>{`Impact of ${c.id}: ${c.request.slice(0, 40)}`}</option>)}
        </select>
        {ov.kind === "change" && (
          <>
            <label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={onlyChange} onChange={(e) => setOnlyChange(e.target.checked)} /> Only this change</label>
            <label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={withInferred} onChange={(e) => setWithInferred(e.target.checked)} /> Include possibly affected</label>
          </>
        )}
        <label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={options.symbols} onChange={(e) => setOptions({ ...options, symbols: e.target.checked })} /> Methods</label>
        <label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={options.context} onChange={(e) => setOptions({ ...options, context: e.target.checked })} /> Actors & decisions</label>
        <Button size="sm" variant="ghost" onClick={() => flow?.fitView({ padding: 0.08, duration: 200, minZoom: 0.15, maxZoom: 1 })} aria-label="Fit the graph into view">
          <Crosshair className="size-3.5" /> Fit
        </Button>
        <Button size="sm" variant="ghost" onClick={() => { setFocus(null); setPicked(null); setOv({ kind: "none" }); setOptions({ symbols: false, context: false, query: "" }); }}>
          <RotateCcw className="size-3.5" /> Reset view
        </Button>
      </div>

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="relative h-[620px] overflow-hidden">
          {shown.length === 0 ? (
            <EmptyState icon={<Search className="size-5" />} title="Nothing matches">Change the search or the filters.</EmptyState>
          ) : (
            <ReactFlow
              nodes={nodes} edges={edges} nodeTypes={NODE_TYPES} onInit={(f) => setFlow(f as unknown as ReactFlowInstance)} colorMode={theme} minZoom={0.15} maxZoom={1.6}
              nodesDraggable={false} nodesConnectable={false} elementsSelectable onNodeClick={(_, n) => n.type === "artifact" && setPicked(n.id)}
              onSelectionChange={({ nodes: sel }) => { const n = sel.find((x) => x.type === "artifact"); if (n) setPicked(n.id); }} onPaneClick={() => setPicked(null)}
              proOptions={{ hideAttribution: true }} fitView
            >
              <Background gap={24} size={1} />
              <Controls showInteractive={false} position="bottom-left" />
              {shown.length > 40 && <MiniMap pannable zoomable nodeColor={(n) => (n.type === "artifact" ? STRIPE[(n.data as ArtifactData).node.type] ?? "#94a3b8" : "transparent")} />}
            </ReactFlow>
          )}
          {shown.length > LARGE && !focus && !changeIds && (
            <div className="absolute bottom-3 right-3 z-10 rounded-md bg-[var(--surface)] px-3 py-2 text-xs text-slate-400 shadow ring-1 ring-[var(--line)]">
              {shown.length} nodes: pick a requirement above to focus.
            </div>
          )}
          {changeIds && onlyChange && (
            <div className="absolute right-3 top-3 z-10 max-w-xs rounded-md bg-[var(--surface)] px-3 py-2 text-xs text-slate-400 shadow ring-1 ring-[var(--line)]">
              Showing {shown.length} element{shown.length === 1 ? "" : "s"} of {ov.kind === "change" ? ov.id : "the change"}: changed by it and directly linked{withInferred ? ", plus possibly affected" : ""}. Untick “Only this change” for the whole graph.
            </div>
          )}
        </Card>
        <div className="space-y-3">
          {node ? (
            <Details node={node} data={data} onPick={setPicked} onSelect={onSelect} goto={goto}
              onFocus={() => { setFocus(node.id); }} onImpact={() => setOv({ kind: "selection" })} />
          ) : (
            <Card className="p-4 text-sm text-slate-400">
              <h2 className="mb-1 font-medium text-slate-200">How to read this</h2>
              <ul className="list-disc space-y-1 pl-4">
                <li>Columns go from requirements (left) to tests (right). Lines are stored links.</li>
                <li>Click a node to see its status, why it has that status, and what it connects to.</li>
                <li>Use the highlight menu to see what a node or a pending change reaches.</li>
                <li>Scroll or pinch to zoom, drag the background to pan.</li>
              </ul>
            </Card>
          )}
          <Legend overlayOn={ov.kind !== "none"} />
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ requirement path (default)

const PATH_COLUMNS: { key: "useCases" | "design" | "code" | "tests"; title: string; empty: string }[] = [
  { key: "useCases", title: "Use cases", empty: "No use case realises it yet." },
  { key: "design", title: "Design", empty: "No class or component is linked to it." },
  { key: "code", title: "Code (implementing files)", empty: "No code implements it yet." },
  { key: "tests", title: "Tests", empty: "No test is tagged with it." },
];

const ATTENTION = new Set(["failing", "missing", "inconsistent", "stale", "modified"]);

function PathMode({ data, onSelect, goto }: { data: BlueprintResponse; onSelect: (id: string) => void; goto: (view: string) => void }) {
  const requirements = useMemo(() => data.nodes.filter((n) => n.type === "requirement").sort((a, b) => naturalCompare(a.id, b.id)), [data.nodes]);
  const byId = useMemo(() => new Map(data.nodes.map((n) => [n.id, n])), [data.nodes]);
  const [picked, setPicked] = useState<string | null>(() => requirements.find((r) => ATTENTION.has(r.status))?.id ?? requirements[0]?.id ?? null);
  const [query, setQuery] = useState("");
  const req = picked ? byId.get(picked) : undefined;
  const path = useMemo(() => (picked ? requirementPath(data.nodes, data.edges, picked) : null), [data.nodes, data.edges, picked]);
  const visible = requirements.filter((r) => !query.trim() || `${r.id} ${r.label}`.toLowerCase().includes(query.trim().toLowerCase()));
  if (!req || !path) return null;
  const onPath = [...path.useCases, ...path.design, ...path.code, ...path.tests].map((id) => byId.get(id)).filter(Boolean) as BlueprintNode[];
  const supporting = [...path.supporting.design, ...path.supporting.code];
  const problems = onPath.filter((n) => ATTENTION.has(n.status));
  const testNodes = path.tests.map((id) => byId.get(id)).filter(Boolean) as BlueprintNode[];
  const passing = testNodes.filter((t) => t.status === "verified").length;
  const label = (id: string) => byId.get(id)?.label ?? id;
  const short = (n: BlueprintNode) => (n.type === "file" ? n.label.split("/").pop()! : n.type === "test" ? n.label.replace(/ \(.*\)$/, "") : n.label);

  return (
    <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
      <Card className="flex max-h-[72vh] flex-col p-2">
        <label className="relative m-1">
          <span className="sr-only">Find a requirement</span>
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-slate-500" aria-hidden />
          <input className={cn(FIELD, "pl-8")} placeholder="Find a requirement" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <ul className="min-h-0 flex-1 overflow-y-auto" aria-label="Requirements">
          {visible.map((r) => (
            <li key={r.id}>
              <button onClick={() => setPicked(r.id)} aria-current={picked === r.id ? "true" : undefined}
                className={cn("flex w-full flex-col gap-1 rounded-md px-2.5 py-2 text-left", picked === r.id ? "bg-[var(--accent-soft)] ring-1 ring-inset ring-[var(--accent)]/30" : "hover:bg-[var(--surface-2)]")}>
                <span className="flex items-center gap-2"><span className="font-mono text-[11px] text-slate-500">{r.id}</span><StatusPill status={r.status} /></span>
                <span className="text-sm text-slate-200">{r.label}</span>
              </button>
            </li>
          ))}
        </ul>
      </Card>

      <div className="min-w-0 space-y-4">
        <Card className="p-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-slate-500">{req.id}</span>
            <StatusPill status={req.status} />
          </div>
          <h2 className="mt-1 text-lg font-semibold text-slate-100">{req.label}</h2>
          {req.detail && <p className="mt-1 text-sm leading-relaxed text-slate-400">{req.detail}</p>}
          <dl className="mt-4 grid gap-3 sm:grid-cols-2">
            <Answer q="What implements it?" a={path.design.length ? `${path.design.map(label).join(", ")}${path.useCases.length ? ` (through ${path.useCases.length} use case${path.useCases.length === 1 ? "" : "s"})` : ""}` : "Nothing in the design yet."} ok={path.design.length > 0} />
            <Answer q="Where is its code?" a={path.code.length ? path.code.map((id) => label(id).split("/").pop()).join(", ") : "No code yet."} ok={path.code.length > 0} />
            <Answer q="How is it tested?" a={testNodes.length ? `${testNodes.length} test${testNodes.length === 1 ? "" : "s"}, ${passing} passing on the current code` : "No test is tagged with it."} ok={testNodes.length > 0 && passing === testNodes.length} />
            <Answer q="Is everything consistent?" a={problems.length ? `${problems.length} item${problems.length === 1 ? "" : "s"} need attention: ${problems.slice(0, 3).map((p) => `${short(p)} (${statusMeta(p.status).label.toLowerCase()})`).join(", ")}` : "Yes: no stale, missing or inconsistent item on this path."} ok={problems.length === 0} />
          </dl>
        </Card>

        <div className="grid gap-3 md:grid-cols-4" aria-label={`Path of ${req.id} from the design to the tests`}>
          {PATH_COLUMNS.map((col, i) => (
            <section key={col.key} className="relative">
              <h3 className="mb-2 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                {i > 0 && <ArrowRight className="size-3" aria-hidden />} {col.title}
              </h3>
              {path[col.key].length === 0 ? (
                <p className="rounded-lg p-3 text-xs text-slate-500 ring-1 ring-dashed ring-inset ring-[var(--line-strong)]">{col.empty}</p>
              ) : (
                <ul className="space-y-2">
                  {path[col.key].slice(0, 12).map((id) => {
                    const n = byId.get(id)!;
                    return (
                      <li key={id}>
                        <button onClick={() => onSelect(id)} title={n.reasons[0] ?? statusMeta(n.status).hint}
                          className="flex w-full flex-col gap-1 rounded-lg bg-[var(--surface)] p-2.5 text-left shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)] hover:ring-[var(--accent)]/50">
                          <span className="truncate text-sm font-medium text-slate-100">{short(n)}</span>
                          <StatusPill status={n.status} />
                        </button>
                      </li>
                    );
                  })}
                  {path[col.key].length > 12 && <li className="text-xs text-slate-500">+{path[col.key].length - 12} more</li>}
                </ul>
              )}
            </section>
          ))}
        </div>
        {(supporting.length > 0 || path.indirect.length > 0) && (
          <Card className="p-4">
            {supporting.length > 0 && (
              <div>
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Supporting dependencies ({supporting.length})</h3>
                <p className="mb-2 mt-0.5 text-xs text-slate-500">Components that hold the implementing classes, and classes that take part in its use-case sequences. They support the requirement; they are not its implementation.</p>
                <div className="flex flex-wrap gap-1">{supporting.map((id) => <RefChip key={id} id={id} onSelect={onSelect} />)}</div>
              </div>
            )}
            {path.indirect.length > 0 && (
              <details className={supporting.length ? "mt-3" : ""}>
                <summary className="cursor-pointer text-xs font-medium text-slate-400">Indirectly connected ({path.indirect.length}): reachable through longer links, not responsible for it</summary>
                <div className="mt-2 flex flex-wrap gap-1">{path.indirect.slice(0, 40).map((id) => <RefChip key={id} id={id} onSelect={onSelect} />)}{path.indirect.length > 40 && <span className="text-xs text-slate-500">+{path.indirect.length - 40} more</span>}</div>
              </details>
            )}
          </Card>
        )}
        <p className="text-xs text-slate-500">
          The four columns are the direct path: elements that carry the requirement's id, the code that implements those classes, and the tests tagged with it (stored links only).
          Click an item to see its details; <button className="underline" onClick={() => goto("code")}>open the code</button> or the full graph above for more.
        </p>
      </div>
    </div>
  );
}

function Answer({ q, a, ok }: { q: string; a: string; ok: boolean }) {
  return (
    <div className="rounded-lg bg-[var(--surface-2)] p-3">
      <dt className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
        {ok ? <Check className="size-3.5 tone-success" aria-hidden /> : <CircleDashed className="size-3.5 tone-warning" aria-hidden />} {q}
      </dt>
      <dd className="mt-1 text-sm text-slate-200">{a}</dd>
    </div>
  );
}

function Details({ node, data, onPick, onSelect, goto, onFocus, onImpact }: {
  node: BlueprintNode; data: BlueprintResponse; onPick: (id: string) => void; onSelect: (id: string) => void; goto: (view: string) => void; onFocus: () => void; onImpact: () => void;
}) {
  const links = data.edges.filter((e) => e.source === node.id || e.target === node.id);
  const label = (id: string) => data.nodes.find((n) => n.id === id)?.label ?? id;
  const view = VIEW_FOR[node.type] ?? "design";
  return (
    <Card className="p-4" aria-live="polite">
      <div className="flex items-center gap-2">
        <Badge tone="slate">{KIND_LABEL[node.type] ?? node.type}</Badge>
        <StatusPill status={node.status} />
      </div>
      <h2 className="mt-2 text-sm font-semibold leading-snug text-slate-100">{node.label}</h2>
      <p className="font-mono text-[11px] text-slate-500">{node.id}</p>
      {node.detail && <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{node.detail}</p>}
      <div className="mt-3 rounded-md bg-[var(--surface-2)] p-2.5 text-xs text-slate-300">
        <span className="font-medium">Why “{statusMeta(node.status).label}”: </span>
        {node.reasons.length ? node.reasons.join("; ") : statusMeta(node.status).hint}
      </div>
      <SectionTitle>{`Links (${links.length})`}</SectionTitle>
      {links.length === 0 ? <p className="text-xs text-slate-500">No stored links.</p> : (
        <ul className="max-h-56 space-y-1 overflow-y-auto">
          {links.map((e, i) => {
            const other = e.source === node.id ? e.target : e.source;
            return (
              <li key={i} className="flex items-center gap-1.5 text-xs text-slate-400">
                <span className="w-24 shrink-0 truncate">{e.source === node.id ? e.kind : `${e.kind} ←`}</span>
                <button className="min-w-0 truncate text-left text-slate-200 hover:underline" onClick={() => onPick(other)} title={other}>{label(other)}</button>
              </li>
            );
          })}
        </ul>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => { onSelect(node.id); goto(view); }}>
          Open in {view} <ArrowUpRight className="size-3.5" />
        </Button>
        <Button size="sm" variant="ghost" onClick={onFocus}><Crosshair className="size-3.5" /> Focus</Button>
        <Button size="sm" variant="ghost" onClick={onImpact}><Waypoints className="size-3.5" /> Impact</Button>
      </div>
    </Card>
  );
}

function Legend({ overlayOn }: { overlayOn: boolean }) {
  const shown = ["verified", "failing", "approved", "modified", "stale", "inconsistent", "missing", "unverified", "draft"] as const;
  return (
    <Card className="p-4">
      <SectionTitle>Legend</SectionTitle>
      <ul className="space-y-1.5 text-xs text-slate-400">
        {shown.map((s) => (
          <li key={s} className="flex items-start gap-2"><StatusPill status={s} /><span className="pt-0.5">{STATUS_META[s].hint}</span></li>
        ))}
      </ul>
      {overlayOn && (
        <ul className="mt-3 space-y-1 border-t border-[var(--line)] pt-3 text-xs text-slate-400">
          <li className="flex items-center gap-2"><span className="size-3 rounded ring-2 ring-violet-500" /> actually changed by the proposal</li>
          <li className="flex items-center gap-2"><span className="size-3 rounded ring-2 ring-amber-500" /> directly linked: inspect it, not changed</li>
          <li className="flex items-center gap-2"><span className="size-3 rounded ring-2 ring-dashed ring-amber-400/70" /> possibly affected through a longer path (not certain)</li>
        </ul>
      )}
    </Card>
  );
}

function CompareMode({ projectId, versions, onSelect, selected }: { projectId: string; versions: Record<string, number>; onSelect: (id: string) => void; selected: string | null }) {
  const [artefact, setArtefact] = useState<"requirements" | "design">("design");
  const latest = versions[artefact] ?? 0;
  const [a, setA] = useState(Math.max(1, latest - 1));
  const [b, setB] = useState(latest);
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setA(Math.max(1, (versions[artefact] ?? 1) - 1));
    setB(versions[artefact] ?? 1);
  }, [artefact, versions]);
  useEffect(() => {
    if (!a || !b || a === b) { setResult(null); return; }
    api.compare(projectId, artefact, a, b).then((r) => { setResult(r); setError(null); }).catch((e: Error) => setError(e.message));
  }, [projectId, artefact, a, b]);
  const options = Array.from({ length: latest }, (_, i) => i + 1);
  if (latest < 2) return <EmptyState icon={<GitCompareArrows className="size-5" />} title="Only one version so far">Versions appear here as requirements and design change.</EmptyState>;
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select aria-label="Artefact" value={artefact} onChange={(e) => setArtefact(e.target.value as "requirements" | "design")} className={cn(FIELD.replace("w-full", ""), "w-40")}>
          <option value="design">Design</option>
          <option value="requirements">Requirements</option>
        </select>
        <select aria-label="From version" value={a} onChange={(e) => setA(Number(e.target.value))} className={cn(FIELD.replace("w-full", ""), "w-24")}>{options.map((v) => <option key={v} value={v}>v{v}</option>)}</select>
        <span className="text-slate-500">→</span>
        <select aria-label="To version" value={b} onChange={(e) => setB(Number(e.target.value))} className={cn(FIELD.replace("w-full", ""), "w-24")}>{options.map((v) => <option key={v} value={v}>v{v}</option>)}</select>
      </div>
      {error && <p className="mt-3 text-sm text-rose-300">{error}</p>}
      {result && (
        <div className="mt-4 space-y-4">
          {result.b_meta && <p className="text-xs text-slate-500">v{result.b}: {result.b_meta.summary} ({result.b_meta.agent})</p>}
          <div className="grid gap-4 sm:grid-cols-3">
            {(["added", "changed", "removed"] as const).map((k) => (
              <div key={k}>
                <div className="mb-1 text-xs font-medium capitalize text-slate-400">{k} ({result.diff[k].length})</div>
                <div className="flex flex-wrap gap-1">{result.diff[k].length ? result.diff[k].map((id) => <RefChip key={id} id={id} onSelect={onSelect} active={selected === id} />) : <span className="text-xs text-slate-500">none</span>}</div>
              </div>
            ))}
          </div>
          {result.changes && result.changes.length > 0 && <SemanticChanges changes={result.changes} onSelect={onSelect} />}
          <details>
            <summary className="cursor-pointer text-xs font-medium text-slate-400">Technical details (field-level diff)</summary>
            <div className="mt-3 space-y-4">
          {(result.relationships.added.length > 0 || result.relationships.removed.length > 0) && (
            <div>
              <div className="mb-1 text-xs font-medium text-slate-400">Relationships</div>
              <ul className="space-y-0.5 font-mono text-xs">
                {result.relationships.added.map((r) => <li key={r} className="text-emerald-300">+ {r}</li>)}
                {result.relationships.removed.map((r) => <li key={r} className="text-rose-300">− {r}</li>)}
              </ul>
            </div>
          )}
          {result.diff.changed.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-medium text-slate-400">Raw field changes</div>
              {result.diff.changed.map((id) => <FieldDiff key={id} id={id} before={result.details[id]?.before} after={result.details[id]?.after} />)}
            </div>
          )}
            </div>
          </details>
        </div>
      )}
    </Card>
  );
}

/** The comparison in words, computed field by field from the structured model (no AI). */
export function SemanticChanges({ changes, onSelect }: { changes: SemanticChange[]; onSelect: (id: string) => void }) {
  // theme-aware tones (the fixed Badge shades fail contrast on the light surface)
  const tone = { added: "bg-tone-success tone-success", changed: "bg-tone-warning tone-warning", removed: "bg-tone-danger tone-danger" } as const;
  return (
    <div>
      <div className="mb-2 text-xs font-medium text-slate-400">What changed ({changes.length})</div>
      <ul className="space-y-2">
        {changes.map((c, i) => (
          <li key={`${c.ref}-${i}`} className="rounded-lg bg-[var(--surface-2)] p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className={cn("rounded px-1.5 py-0.5 text-[11px] font-medium", tone[c.change])}>{c.change}</span>
              <span className="font-medium text-slate-100">{c.title}</span>
              {c.requirements.length > 0 && <span className="ml-auto flex flex-wrap gap-1">{c.requirements.slice(0, 4).map((r) => <RefChip key={r} id={r} onSelect={onSelect} />)}</span>}
            </div>
            {c.changes.length > 0 && (
              <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-xs leading-relaxed text-slate-400">
                {c.changes.slice(0, 10).map((line, j) => <li key={j} className="break-words">{line}</li>)}
                {c.changes.length > 10 && <li>… {c.changes.length - 10} more</li>}
              </ul>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[11px] text-slate-500">Derived field by field from the stored models; it describes the structure, not whether the behaviour is correct.</p>
    </div>
  );
}

function FieldDiff({ id, before, after }: { id: string; before?: Record<string, unknown>; after?: Record<string, unknown> }) {
  if (!before || !after) return null;
  const keys = [...new Set([...Object.keys(before), ...Object.keys(after)])].filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]));
  return (
    <div className="rounded-lg bg-[var(--surface-2)] p-3 text-xs">
      <div className="mb-1 font-mono text-slate-300">{id}</div>
      {keys.map((k) => (
        <div key={k} className="mt-1">
          <span className="font-medium text-slate-400">{k}: </span>
          <span className="text-rose-300 line-through">{summarise(before[k])}</span> <span className="text-emerald-300">{summarise(after[k])}</span>
        </div>
      ))}
    </div>
  );
}

function summarise(value: unknown): string {
  if (Array.isArray(value)) {
    return value.map((v) => (typeof v === "object" && v && "name" in v ? String((v as { name: string }).name) : typeof v === "string" ? v : JSON.stringify(v))).join(", ") || "(none)";
  }
  return typeof value === "string" ? value : JSON.stringify(value);
}

type MatrixFilter = "all" | "no_impl" | "no_evidence" | "failing" | "stale" | "inconsistent" | `change:${string}`;

function ListMode({ rows, nodes, changes, projectId, onSelect, selected }: {
  rows: TraceRow[]; nodes: BlueprintNode[]; changes: { id: string; request: string; impact: ImpactItem[] }[]; projectId: string;
  onSelect: (id: string) => void; selected: string | null;
}) {
  const [filter, setFilter] = useState<MatrixFilter>("all");
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const gaps = (r: TraceRow) => (r.type === "functional" ? ["design", "code", "tests"].filter((k) => (k === "design" ? r.use_cases.length + r.classes.length === 0 : k === "code" ? r.code.length === 0 : r.tests.length === 0)) : []);
  const status = (id: string) => byId.get(id)?.status ?? "";
  const hasEvidence = (r: TraceRow) => r.tests.some((t) => status(t) === "verified");
  const inconsistent = (r: TraceRow) => [...r.classes.map((c) => `class:${c}`), ...r.code.map((f) => `file:${f}`)].some((id) => ["inconsistent", "missing"].includes(status(id)));
  const change = filter.startsWith("change:") ? changes.find((c) => c.id === filter.slice(7)) : undefined;
  const affected = new Set(change?.impact.filter((i) => i.type === "requirement").map((i) => i.id) ?? []);
  const keep = (r: TraceRow) =>
    filter === "all" ? true : filter === "no_impl" ? r.type === "functional" && (r.classes.length === 0 || r.code.length === 0)
      : filter === "no_evidence" ? r.type === "functional" && !hasEvidence(r) : filter === "failing" ? status(r.id) === "failing"
        : filter === "stale" ? status(r.id) === "stale" || r.tests.some((t) => status(t) === "stale") : filter === "inconsistent" ? inconsistent(r) : affected.has(r.id);
  const shown = rows.filter(keep);
  return (
    <Card className="overflow-x-auto">
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line)] p-3">
        <label className="text-xs text-slate-400" htmlFor={`matrix-filter-${projectId}`}>Show</label>
        <select id={`matrix-filter-${projectId}`} value={filter} onChange={(e) => setFilter(e.target.value as MatrixFilter)} className={cn(FIELD.replace("w-full", ""), "max-w-xs")}>
          <option value="all">All requirements</option>
          <option value="no_impl">Missing implementation links</option>
          <option value="no_evidence">No passing test evidence</option>
          <option value="failing">Failing tests</option>
          <option value="stale">Stale evidence</option>
          <option value="inconsistent">Structural inconsistencies</option>
          {changes.map((c) => <option key={c.id} value={`change:${c.id}`}>{`Affected by ${c.id}: ${c.request.slice(0, 40)}`}</option>)}
        </select>
        <span className="text-xs text-slate-500">{shown.length} of {rows.length}</span>
      </div>
      {shown.length === 0 ? <p className="p-4 text-sm text-slate-400">No requirement matches this filter.</p> : (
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
          {shown.map((r) => (
            <tr key={r.id} className="border-t border-[var(--line)] align-top">
              <th scope="row" className="px-3 py-2.5 text-left font-normal">
                <RefChip id={r.id} onSelect={onSelect} active={selected === r.id} />
                <div className="mt-1 max-w-[220px] text-xs text-slate-400">{r.title}</div>
              </th>
              <Cell ids={r.use_cases} onSelect={onSelect} selected={selected} />
              <Cell ids={r.classes.map((c) => `class:${c}`)} onSelect={onSelect} selected={selected} />
              <Cell ids={r.code.map((f) => `file:${f}`)} onSelect={onSelect} selected={selected} />
              <TestsCell ids={r.tests} byId={byId} onSelect={onSelect} />
              <td className="px-3 py-2.5 text-xs">
                {gaps(r).length === 0 ? <span className="inline-flex items-center gap-1 tone-success"><Check className="size-3.5" /> none</span> : <span className="tone-warning">{gaps(r).join(", ")}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      )}
    </Card>
  );
}

/** Long test ids ("tests/integration/test_cli.py::test_cancel_less_than_24h[...]") as short names, with counts. */
function TestsCell({ ids, byId, onSelect }: { ids: string[]; byId: Map<string, BlueprintNode>; onSelect: (id: string) => void }) {
  if (ids.length === 0) return <td className="px-3 py-2.5"><span className="text-xs text-slate-500">none</span></td>;
  const name = (id: string) => id.split("::").pop() ?? id;
  const passing = ids.filter((t) => byId.get(t)?.status === "verified").length;
  return (
    <td className="max-w-[260px] px-3 py-2.5">
      <div className="text-xs text-slate-400">{ids.length} test{ids.length === 1 ? "" : "s"} · {passing} passing</div>
      <ul className="mt-1 space-y-0.5">
        {ids.slice(0, 3).map((t) => (
          <li key={t}><button className="block min-h-6 max-w-full truncate text-left font-mono text-[11px] leading-6 text-slate-300 hover:underline" title={t} onClick={() => onSelect(t)}>{name(t)}</button></li>
        ))}
      </ul>
      {ids.length > 3 && (
        <details className="mt-0.5"><summary className="cursor-pointer text-[11px] text-slate-500">{ids.length - 3} more</summary>
          <ul className="mt-1 space-y-0.5">{ids.slice(3).map((t) => <li key={t}><button className="block min-h-6 max-w-full truncate text-left font-mono text-[11px] leading-6 text-slate-300 hover:underline" title={t} onClick={() => onSelect(t)}>{name(t)}</button></li>)}</ul>
        </details>
      )}
    </td>
  );
}

function Cell({ ids, onSelect, selected }: { ids: string[]; onSelect: (id: string) => void; selected: string | null }) {
  return (
    <td className="px-3 py-2.5">
      {ids.length === 0 ? <span className="text-xs text-slate-500">none</span> : <div className="flex flex-wrap gap-2">{ids.map((id) => <RefChip key={id} id={id} onSelect={onSelect} active={selected === id} />)}</div>}
    </td>
  );
}
