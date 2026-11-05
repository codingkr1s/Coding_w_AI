import { ArrowDown, CircleDashed, X } from "lucide-react";
import type { ReactNode } from "react";

import { KIND_LABEL, nodeKind, refLabel } from "../lib/refs";
import type { TraceEdge } from "../lib/types";
import type { ProjectState } from "../lib/useProject";
import { Badge, RefChip } from "./ui";

const OUTGOING: Record<string, string> = {
  realizes: "Realizes",
  supports: "Supports",
  implements: "Implements",
  illustrates: "Illustrates",
  involves: "Involves",
  contains: "Contains",
  justifies: "Justifies",
  "participates in": "Participates in",
  includes: "Includes",
  extends: "Extends",
};

const INCOMING: Record<string, string> = {
  realizes: "Realized by",
  supports: "Supported by",
  implements: "Implemented by",
  illustrates: "Illustrated by",
  involves: "Appears in",
  contains: "Part of",
  justifies: "Justified by",
  "participates in": "Actors",
  includes: "Included by",
  extends: "Extended by",
};

export function TraceDrawer({
  refId,
  state,
  onSelect,
  onClose,
}: {
  refId: string;
  state: ProjectState;
  onSelect: (ref: string) => void;
  onClose: () => void;
}) {
  const trace = state.trace;
  const node = trace?.nodes.find((n) => n.id === refId);
  const kind = nodeKind(refId);
  const requirement = state.requirements?.document?.requirements.find((r) => r.id === refId);
  const cls = kind === "class" ? state.design?.model?.classes.find((c) => `class:${c.name}` === refId) : undefined;
  const row = trace?.matrix.find((r) => r.id === refId);

  // Skip generic groups that the specialised sections above already show.
  const hidden =
    kind === "requirement"
      ? new Set(["Realized by", "Supported by", "Implemented by", "Justified by"])
      : kind === "class"
        ? new Set(["Implements"])
        : new Set<string>();
  const groups = new Map<string, Set<string>>();
  const add = (label: string, ref: string) => {
    if (!hidden.has(label)) groups.set(label, (groups.get(label) ?? new Set()).add(ref));
  };
  for (const edge of trace?.edges ?? []) {
    if (edge.source === refId) add(OUTGOING[edge.kind] ?? edge.kind, edge.target);
    if (edge.target === refId) add(INCOMING[edge.kind] ?? edge.kind, edge.source);
  }

  return (
    <aside className="slide-in absolute inset-y-0 right-0 z-20 flex w-[400px] flex-col border-l border-white/10 bg-[var(--surface)]/95 shadow-2xl backdrop-blur">
      <div className="flex items-start gap-3 border-b border-white/[0.06] px-5 py-4">
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            {KIND_LABEL[kind] ?? "Element"} · trace
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <RefChip id={refId} />
            <h2 className="truncate text-base font-semibold text-white">{node?.label ?? refLabel(refId)}</h2>
          </div>
          {node?.detail && <p className="mt-2 text-sm leading-relaxed text-slate-400">{node.detail}</p>}
        </div>
        <button onClick={onClose} className="rounded-lg p-1 text-slate-500 hover:bg-white/[0.06] hover:text-white">
          <X className="size-4" />
        </button>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
        {!node && <p className="text-sm text-slate-500">This element is not part of the current model.</p>}

        {requirement && (
          <Section title="Acceptance criteria">
            <ul className="space-y-1">
              {requirement.acceptance_criteria.map((c, i) => (
                <li key={i} className="text-xs leading-relaxed text-slate-400">
                  • {c}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {row && (
          <Section title="Requirement → design → code">
            <TracePath
              steps={[
                ["Use cases", row.use_cases],
                ["Classes", row.classes.map((c) => `class:${c}`)],
                ["Sequence diagrams", row.sequences],
                ["Components", row.components.map((c) => `component:${c}`)],
                ["Design decisions", row.decisions],
                ["Code", row.code],
                ["Tests", row.tests],
              ]}
              methods={row.methods}
              onSelect={onSelect}
            />
          </Section>
        )}

        {cls && (
          <Section title="Members and the requirements they serve">
            <div className="space-y-1.5 font-mono text-[11px]">
              {cls.attributes.map((a) => (
                <div key={a.name} className="text-slate-400">
                  {a.visibility === "private" ? "-" : "+"} {a.name}: {a.type}
                </div>
              ))}
              {cls.methods.map((m) => (
                <div key={m.name} className="flex flex-wrap items-center gap-1">
                  <span className="text-slate-200">
                    + {m.name}({m.parameters.map((p) => p.name).join(", ")})
                  </span>
                  {m.requirement_ids.map((r) => (
                    <RefChip key={r} id={r} onSelect={onSelect} />
                  ))}
                </div>
              ))}
              {cls.enum_values.length > 0 && <div className="text-slate-400">{cls.enum_values.join(" · ")}</div>}
            </div>
          </Section>
        )}

        {[...groups.entries()].map(([label, refs]) => (
          <Section key={label} title={label}>
            <div className="flex flex-wrap gap-1">
              {[...refs].map((ref) => (
                <RefChip key={ref} id={ref} onSelect={onSelect} />
              ))}
            </div>
            <EdgeDetails edges={trace?.edges ?? []} refId={refId} label={label} />
          </Section>
        ))}
      </div>
    </aside>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
      {children}
    </div>
  );
}

function TracePath({
  steps,
  methods,
  onSelect,
}: {
  steps: [string, string[]][];
  methods: string[];
  onSelect: (ref: string) => void;
}) {
  return (
    <ol className="space-y-1">
      {steps.map(([label, refs], i) => {
        const pending = (label === "Code" || label === "Tests") && refs.length === 0;
        return (
          <li key={label}>
            {i > 0 && <ArrowDown className="mb-1 ml-1.5 size-3 text-slate-600" />}
            <div className="flex items-start gap-2">
              <span className="w-28 shrink-0 pt-0.5 text-xs text-slate-400">{label}</span>
              <div className="flex flex-wrap gap-1">
                {refs.map((ref) => (
                  <RefChip key={ref} id={ref} onSelect={onSelect} />
                ))}
                {label === "Classes" && methods.length > 0 && (
                  <span className="w-full pt-0.5 font-mono text-[10px] text-slate-500">{methods.join(", ")}</span>
                )}
                {pending && (
                  <Badge>
                    <CircleDashed className="size-3" /> {label === "Code" ? "P4" : "P5"}
                  </Badge>
                )}
                {!pending && refs.length === 0 && <span className="text-xs text-rose-300/80">none</span>}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function EdgeDetails({ edges, refId, label }: { edges: TraceEdge[]; refId: string; label: string }) {
  const details = edges
    .filter((e) => e.detail && (e.source === refId || e.target === refId))
    .filter((e) => (e.source === refId ? OUTGOING[e.kind] : INCOMING[e.kind]) === label)
    .map((e) => `${e.detail} → ${e.source === refId ? e.target : e.source}`);
  if (!details.length) return null;
  return <div className="mt-1.5 font-mono text-[10px] leading-relaxed text-slate-500">{details.join(" · ")}</div>;
}
