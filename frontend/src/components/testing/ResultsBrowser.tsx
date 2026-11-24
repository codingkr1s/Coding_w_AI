import { AlertTriangle, Check, ChevronRight, Search, ShieldAlert, X } from "lucide-react";
import { useMemo, useState } from "react";

import { byFile, filterCases, outcomeCounts, type ResultFilter } from "../../lib/testing";
import type { TestCase } from "../../lib/types";
import { Badge, Button, cn, RefChip } from "../ui";

export const OUTCOME = {
  passed: { tone: "emerald", icon: Check, label: "passed" },
  failed: { tone: "rose", icon: X, label: "failed" },
  error: { tone: "amber", icon: ShieldAlert, label: "error" },
  skipped: { tone: "slate", icon: AlertTriangle, label: "skipped" },
} as const;

const PAGE = 60;
const FILTERS: { id: ResultFilter["outcome"]; label: string }[] = [
  { id: "all", label: "All" }, { id: "failed", label: "Failed" }, { id: "error", label: "Errors" },
  { id: "passed", label: "Passed" }, { id: "skipped", label: "Skipped" },
];

/**
 * Every result of the run, visible by default: status filter, search, requirement filter, grouped by file (failing files
 * first) and paged, so a suite of hundreds of tests stays fast. Tracebacks load only when a row is opened.
 */
export function ResultsBrowser({ cases, onSelect, selected, historical, initialOutcome }: {
  cases: TestCase[]; onSelect: (id: string) => void; selected: string | null; historical?: boolean;
  initialOutcome?: ResultFilter["outcome"];
}) {
  const counts = useMemo(() => outcomeCounts(cases), [cases]);
  const [filter, setFilter] = useState<ResultFilter>({
    outcome: initialOutcome ?? (counts.failed + counts.error > 0 ? "all" : "all"), query: "", requirement: "",
  });
  const [limit, setLimit] = useState(PAGE);
  const requirements = useMemo(() => [...new Set(cases.flatMap((c) => c.requirement_ids))].sort((a, b) =>
    a.localeCompare(b, undefined, { numeric: true })), [cases]);
  const shown = useMemo(() => filterCases(cases, filter), [cases, filter]);
  const groups = useMemo(() => byFile(shown), [shown]);
  let budget = limit;
  const set = (f: Partial<ResultFilter>) => { setFilter({ ...filter, ...f }); setLimit(PAGE); };

  return (
    <div className={cn(historical && "opacity-70")} data-results-browser>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Filter by outcome" className="flex flex-wrap gap-1">
          {FILTERS.map((f) => (
            <button key={f.id} onClick={() => set({ outcome: f.id })} aria-pressed={filter.outcome === f.id}
              disabled={f.id !== "all" && counts[f.id] === 0}
              className={cn("inline-flex h-7 items-center gap-1 rounded-md px-2.5 text-xs font-medium ring-1 ring-inset transition-colors disabled:opacity-40",
                filter.outcome === f.id ? "bg-[var(--accent)]/15 text-[var(--accent)] ring-[var(--accent)]/40" : "text-slate-400 ring-[var(--line)] hover:text-slate-200")}>
              {f.label} <span className="tabular-nums">{counts[f.id]}</span>
            </button>
          ))}
        </div>
        <label className="relative ml-auto flex min-w-[180px] flex-1 items-center sm:max-w-[260px]">
          <Search className="pointer-events-none absolute left-2 size-3.5 text-slate-500" aria-hidden />
          <span className="sr-only">Search tests</span>
          <input value={filter.query} onChange={(e) => set({ query: e.target.value })} placeholder="Search test names"
            className="h-7 w-full rounded-md bg-[var(--surface-2)] pl-7 pr-2 text-xs text-slate-200 ring-1 ring-inset ring-[var(--line)] placeholder:text-slate-500 focus:outline-none focus:ring-[var(--accent)]/50" />
        </label>
        {requirements.length > 0 && (
          <label className="flex items-center gap-1.5 text-xs text-slate-500">
            <span>Requirement</span>
            <select value={filter.requirement} onChange={(e) => set({ requirement: e.target.value })}
              className="h-7 rounded-md bg-[var(--surface-2)] px-1.5 text-xs text-slate-200 ring-1 ring-inset ring-[var(--line)] focus:outline-none">
              <option value="">all</option>
              {requirements.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        )}
      </div>

      {shown.length === 0 ? (
        <p className="rounded-lg bg-[var(--surface-2)] px-3 py-4 text-center text-sm text-slate-500">No test matches these filters.</p>
      ) : (
        <div className="space-y-3">
          {groups.map((g) => {
            if (budget <= 0) return null;
            const visible = g.cases.slice(0, budget);
            budget -= visible.length;
            return (
              <section key={g.file} aria-label={g.file}>
                <h4 className="mb-1 flex items-center gap-2 font-mono text-[11.5px] text-slate-500">
                  <span className="min-w-0 truncate">{g.file}</span>
                  <span className="shrink-0 tabular-nums">· {g.cases.length}</span>
                  {g.failed > 0 && <span className="shrink-0 tone-danger">· {g.failed} not passed</span>}
                </h4>
                <ul className="divide-y divide-[var(--line)] rounded-lg ring-1 ring-inset ring-[var(--line)]">
                  {visible.map((c) => <TestRow key={c.id} c={c} onSelect={onSelect} selected={selected} />)}
                </ul>
              </section>
            );
          })}
          {shown.length > limit && (
            <div className="flex items-center gap-3">
              <Button size="sm" onClick={() => setLimit(limit + PAGE * 2)}>Show more</Button>
              <span className="text-xs text-slate-500">{Math.min(limit, shown.length)} of {shown.length} shown</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function TestRow({ c, onSelect, selected }: { c: TestCase; onSelect: (id: string) => void; selected: string | null }) {
  const [open, setOpen] = useState(false);
  const { tone, icon: Icon, label } = OUTCOME[c.outcome];
  return (
    <li className="px-2.5 py-1.5">
      <div className="flex items-center gap-2">
        <button onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-2 text-left text-sm" aria-expanded={open}>
          <ChevronRight className={cn("size-3.5 shrink-0 text-slate-500 transition-transform", open && "rotate-90")} aria-hidden />
          <Badge tone={tone}><Icon className="size-3" aria-hidden /> {label}</Badge>
          <span className="min-w-0 flex-1 truncate font-mono text-[12.5px] text-slate-200" title={c.name}>{c.name}</span>
        </button>
        <span className="hidden max-w-[160px] truncate font-mono text-[11px] text-slate-500 sm:inline">{c.requirement_ids.join(" ")}</span>
        <span className="w-12 text-right text-xs tabular-nums text-slate-500">{c.duration.toFixed(2)}s</span>
      </div>
      {open && (
        <div className={cn("mt-2 rounded-lg bg-[var(--surface-2)] p-3 text-xs", c.outcome === "passed" && "text-slate-400")}>
          <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-slate-500">{c.id}
            {c.requirement_ids.map((r) => <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />)}</div>
          {c.message && <div className="mb-2 whitespace-pre-wrap tone-danger">{c.message}</div>}
          {c.traceback && <pre className="max-h-56 overflow-auto whitespace-pre-wrap font-mono text-slate-300">{c.traceback}</pre>}
          {!c.message && !c.traceback && <span>No output.</span>}
        </div>
      )}
    </li>
  );
}
