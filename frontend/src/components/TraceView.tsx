import { Network } from "lucide-react";

import { ViewHeader } from "./ViewHeader";
import { Badge, Card, cn, EmptyState, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

const STATUS = {
  covered: { tone: "emerald", label: "covered" },
  partial: { tone: "amber", label: "partial" },
  missing: { tone: "rose", label: "missing" },
} as const;

export function TraceView({ state, selected, onSelect }: ViewProps) {
  const rows = state.trace?.matrix ?? [];
  if (!rows.length) {
    return (
      <EmptyState icon={<Network className="size-5" />} title="Nothing to trace yet">
        The matrix fills up once requirements exist and grows with every phase.
      </EmptyState>
    );
  }
  const counts = { covered: 0, partial: 0, missing: 0 };
  rows.forEach((r) => counts[r.status]++);

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        title="Traceability"
        subtitle="Every requirement, followed through use cases, classes, sequences and components (code and tests join in P4/P5). Click any id to see its full trace."
      />
      <div className="mb-4 flex gap-2">
        <Badge tone="emerald">{counts.covered} covered</Badge>
        <Badge tone="amber">{counts.partial} partial</Badge>
        <Badge tone="rose">{counts.missing} missing</Badge>
      </div>
      <Card className="overflow-x-auto">
        <table className="w-full min-w-[1000px] text-left text-sm">
          <thead>
            <tr className="border-b border-white/[0.06] text-[11px] uppercase tracking-wider text-slate-500">
              {["Requirement", "Use cases", "Classes", "Sequences", "Components", "Decisions", "Code", "Tests", "Status"].map((h) => (
                <th key={h} className="px-3 py-2.5 font-semibold">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.id}
                className={cn("border-b border-white/[0.04] align-top transition hover:bg-white/[0.02]", selected === row.id && "bg-amber-500/[0.05]")}
              >
                <td className="px-3 py-2.5">
                  <div className="flex items-start gap-2">
                    <RefChip id={row.id} onSelect={onSelect} active={selected === row.id} />
                    <span className="text-slate-200">{row.title}</span>
                  </div>
                </td>
                <Cell refs={row.use_cases} onSelect={onSelect} />
                <Cell refs={row.classes.map((c) => `class:${c}`)} onSelect={onSelect} />
                <Cell refs={row.sequences} onSelect={onSelect} />
                <Cell refs={row.components.map((c) => `component:${c}`)} onSelect={onSelect} />
                <Cell refs={row.decisions} onSelect={onSelect} />
                <td className="px-3 py-2.5 text-xs text-slate-600">P4</td>
                <td className="px-3 py-2.5 text-xs text-slate-600">P5</td>
                <td className="px-3 py-2.5">
                  <Badge tone={STATUS[row.status].tone}>{STATUS[row.status].label}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function Cell({ refs, onSelect }: { refs: string[]; onSelect: (ref: string) => void }) {
  return (
    <td className="px-3 py-2.5">
      <div className="flex max-w-56 flex-wrap gap-1">
        {refs.length ? refs.map((ref) => <RefChip key={ref} id={ref} onSelect={onSelect} />) : <span className="text-slate-600">–</span>}
      </div>
    </td>
  );
}
