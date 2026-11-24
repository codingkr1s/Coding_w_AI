import {
  Activity as ActivityIcon,
  ClipboardList,
  Code,
  FlaskConical,
  GitCompareArrows,
  LayoutDashboard,
  type LucideIcon,
  MessagesSquare,
  Microscope,
  Play,
  Rocket,
  Shapes,
  ShieldCheck,
  Waypoints,
  Wrench,
} from "lucide-react";

import { ARCHITECTURE_NAV, isArchitectureView } from "../lib/architecture";
import { DISPLAY, PHASES as PHASE_DEFS, type DisplayStatus } from "../lib/presentation";
import { railIndicator } from "../lib/runtime";
import type { RuntimeStatus } from "../lib/runtimeApi";
import type { PhaseId } from "../lib/types";
import { StatusMark } from "./StatusBadge";
import { cn } from "./ui";

const ICONS: Record<PhaseId, LucideIcon> = {
  requirements: ClipboardList,
  design: Shapes,
  refinement: MessagesSquare,
  code: Code,
  tests: FlaskConical,
  deploy: Rocket,
  maintenance: Wrench,
};

// Kept for components that still import the old list (code, label, icon, view per phase).
export const PHASES = PHASE_DEFS.map((p) => ({ ...p, icon: ICONS[p.id] }));

const EXPLORE = [
  { view: "changes", label: "Changes", icon: GitCompareArrows },
  { view: "blueprint", label: "Living Blueprint", icon: Waypoints },
  { view: "verify", label: "Verification", icon: ShieldCheck },
];
const INSIGHTS = [
  { view: "evidence", label: "Evidence", icon: Microscope },
  { view: "activity", label: "Activity & budget", icon: ActivityIcon },
];

/**
 * Project navigation. Overview first; the seven required phases as one compact "Build" group with their status;
 * cross-phase tools below. Every entry has an accessible name even when only its icon is visible (narrow widths).
 */
export function PhaseRail({ view, onNavigate, statuses, pendingChanges = 0, current, runtime }: {
  view: string;
  onNavigate: (view: string) => void;
  statuses: Record<PhaseId, DisplayStatus>;
  pendingChanges?: number;
  /** the phase the next action points at (highlighted as "current") */
  current?: PhaseId;
  /** Run & Preview session status: only a live or failed session is marked (never the deployment approval) */
  runtime?: RuntimeStatus | null;
}) {
  const preview = railIndicator(runtime);
  const item = (target: string, label: string, Icon: LucideIcon, extra?: React.ReactNode, sub?: string) => {
    const selected = view === target;
    return (
      <button key={target} onClick={() => onNavigate(target)} aria-current={selected ? "page" : undefined} aria-label={sub ? `${label}, ${sub}` : label}
        className={cn("group flex min-h-9 w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm transition-colors",
          selected ? "bg-[var(--accent-soft)] text-slate-100 ring-1 ring-inset ring-[var(--accent)]/25" : "text-slate-300 hover:bg-[var(--surface-2)]")}>
        <Icon className={cn("size-4 shrink-0", selected ? "text-[var(--accent)]" : "text-slate-500")} aria-hidden />
        <span className="min-w-0 flex-1 truncate rail-label">{label}</span>
        {extra}
      </button>
    );
  };
  return (
    <nav aria-label="Project" className="flex h-full flex-col gap-0.5 overflow-y-auto border-r border-[var(--line)] p-2.5">
      {item("overview", "Overview", LayoutDashboard)}
      <Section title="Build" />
      {PHASES.filter((p) => p.id !== "refinement").map((p) => {
        // P2 Design and P3 Refinement are one workspace: one entry, whose status is the refinement status (it follows
        // the design until the design is approved). Both phases keep their own state and approvals in the backend.
        const merged = p.id === "design";
        const entry = merged ? { ...p, ...ARCHITECTURE_NAV } : p;
        const status = merged ? statuses.refinement : statuses[p.id];
        const selected = merged ? isArchitectureView(view) : view === p.view;
        const isCurrent = merged ? current === "design" || current === "refinement" : current === p.id;
        const button = (
          <button key={p.id} onClick={() => onNavigate(entry.view)} aria-current={selected ? "page" : undefined}
            aria-label={`${entry.code} ${entry.label}, ${DISPLAY[status].label}`}
            className={cn("flex min-h-9 w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors",
              selected ? "bg-[var(--accent-soft)] ring-1 ring-inset ring-[var(--accent)]/25" : "hover:bg-[var(--surface-2)]")}>
            <StatusMark status={status} />
            <span className="rail-label min-w-0 flex-1">
              <span className="flex items-baseline gap-1.5">
                <span className="font-mono text-[10px] text-slate-500">{entry.code}</span>
                <span className={cn("truncate text-sm", status === "not_started" ? "text-slate-500" : "text-slate-200", isCurrent && "font-medium")}>{entry.label}</span>
              </span>
              {(selected || isCurrent) && status !== "not_started" && <span className="block truncate text-[11px] text-slate-500">{DISPLAY[status].label}</span>}
            </span>
          </button>
        );
        if (p.id !== "deploy") return button;
        // Run & Preview sits right below P6: a workspace to use the application, not a phase (no code, no approval).
        return [button, item("preview", "Run & Preview", Play, preview ? (
          <span className="rail-label flex items-center gap-1 text-[11px] text-slate-500">
            <span className={cn("size-1.5 rounded-full", RAIL_DOT[preview.tone])} aria-hidden />{preview.label}
          </span>
        ) : undefined, preview ? `preview ${preview.label.toLowerCase()}` : undefined)];
      })}
      <Section title="Explore" />
      {EXPLORE.map((e) => item(e.view, e.label, e.icon, e.view === "changes" && pendingChanges > 0 ? (
        <span className="rail-label rounded-full bg-tone-warning px-1.5 text-[11px] font-medium tone-warning">{pendingChanges}<span className="sr-only"> waiting for your review</span></span>
      ) : undefined, e.view === "changes" && pendingChanges > 0 ? `${pendingChanges} waiting for your review` : undefined))}
      <Section title="Insights" />
      {INSIGHTS.map((e) => item(e.view, e.label, e.icon))}
    </nav>
  );
}

const RAIL_DOT = { sky: "bg-sky-400", emerald: "bg-emerald-400", amber: "bg-amber-400", rose: "bg-rose-400" } as const;

function Section({ title }: { title: string }) {
  return <div className="rail-label mt-3 px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500" aria-hidden>{title}</div>;
}
