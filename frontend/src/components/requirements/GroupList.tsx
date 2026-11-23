import { AlertTriangle, ChevronRight, Sparkles } from "lucide-react";
import { useState } from "react";

import { isGroupOpen, type Grouping } from "../../lib/groups";
import type { Requirement } from "../../lib/types";
import { cn } from "../ui";

export const PRIORITY = {
  must: { dot: "bg-rose-500", label: "Must have", help: "Must have: the product is not acceptable without it" },
  should: { dot: "bg-amber-500", label: "Should have", help: "Should have: important, but a workaround exists" },
  could: { dot: "bg-slate-400", label: "Nice to have", help: "Nice to have: only if time allows" },
} as const;

/** Level 1: scannable groups (or one plain list). Rows show just a title; details are one click away. */
export function GroupList({
  reqs,
  grouping,
  hintCount,
  pending,
  onOpen,
}: {
  reqs: Requirement[];
  grouping: Grouping;
  hintCount: Map<string, number>;
  pending: Set<string>;
  onOpen: (id: string) => void;
}) {
  const byId = new Map(reqs.map((r) => [r.id, r]));
  const flat = grouping.mode === "flat";
  // Which topic groups are expanded. A flat list has no groups to expand: it always shows every requirement (the open
  // set is not consulted for it, so switching from "By topic" to "All" can never show an empty list).
  const [open, setOpen] = useState<Set<string>>(() => new Set());
  const toggle = (key: string) => setOpen((prev) => (prev.has(key) ? new Set([...prev].filter((k) => k !== key)) : new Set([...prev, key])));
  const allOpen = grouping.groups.every((g) => open.has(g.key));

  return (
    <div>
      {!flat && (
        <div className="mb-2 flex justify-end">
          <button className="text-xs text-slate-500 hover:text-slate-200" onClick={() => setOpen(allOpen ? new Set() : new Set(grouping.groups.map((g) => g.key)))}>
            {allOpen ? "Collapse all" : "Expand all"}
          </button>
        </div>
      )}
      <ul className="divide-y divide-[var(--line)] overflow-hidden rounded-xl bg-[var(--surface)] shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
        {grouping.groups.map((group) => {
          const isOpen = isGroupOpen(grouping, open, group.key);
          const attention = group.ids.reduce((n, id) => n + (hintCount.get(id) ?? 0), 0);
          const proposals = group.ids.filter((id) => pending.has(id)).length;
          const panel = `group-${group.key.replace(/[^a-z0-9]/gi, "-")}`;
          return (
            <li key={group.key}>
              {!flat && (
                <h3>
                  <button onClick={() => toggle(group.key)} aria-expanded={isOpen} aria-controls={panel} className="flex w-full items-center gap-3 px-4 py-3.5 text-left transition-colors hover:bg-[var(--surface-2)]">
                    <ChevronRight className={cn("size-4 shrink-0 text-slate-500 transition-transform", isOpen && "rotate-90")} aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[15px] font-semibold text-slate-100">{group.label}</span>
                      {group.blurb && <span className="block truncate text-xs text-slate-500">{group.blurb}</span>}
                    </span>
                    {proposals > 0 && (
                      <span title={`${proposals} AI suggestion${proposals === 1 ? "" : "s"} waiting`} className="inline-flex items-center gap-1 text-xs text-[var(--accent)]">
                        <Sparkles className="size-3.5" aria-hidden /> {proposals}
                      </span>
                    )}
                    {attention > 0 && (
                      <span title={`${attention} hint${attention === 1 ? "" : "s"} from the quick checks`} className="inline-flex items-center gap-1 text-xs text-amber-600">
                        <AlertTriangle className="size-3.5" aria-hidden /> {attention}
                      </span>
                    )}
                    <span className="w-6 text-right text-sm tabular-nums text-slate-500">{group.ids.length}</span>
                  </button>
                </h3>
              )}
              {isOpen && (
                <ul id={panel} className={cn(!flat && "border-t border-[var(--line)] bg-[var(--surface-2)]/60")}>
                  {group.ids.map((id) => {
                    const r = byId.get(id)!;
                    return (
                      <li key={id}>
                        <button onClick={() => onOpen(id)} className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors hover:bg-[var(--surface-2)] sm:pl-11">
                          <span className={cn("size-2 shrink-0 rounded-full", PRIORITY[r.priority].dot)} title={PRIORITY[r.priority].help} />
                          <span className="sr-only">{PRIORITY[r.priority].label}: </span>
                          <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{r.title}</span>
                          {flat && r.type === "non-functional" && <span className="hidden shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium text-slate-500 ring-1 ring-inset ring-[var(--line)] sm:inline">quality</span>}
                          {pending.has(id) && <Sparkles className="size-3.5 shrink-0 text-[var(--accent)]" aria-label="AI suggestion waiting" />}
                          {(hintCount.get(id) ?? 0) > 0 && <AlertTriangle className="size-3.5 shrink-0 text-amber-600" aria-label="Has a hint" />}
                          <span className="hidden text-xs text-slate-500 sm:inline">
                            {r.acceptance_criteria.length} {r.acceptance_criteria.length === 1 ? "criterion" : "criteria"}
                          </span>
                          <ChevronRight className="size-4 shrink-0 text-slate-400" aria-hidden />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
