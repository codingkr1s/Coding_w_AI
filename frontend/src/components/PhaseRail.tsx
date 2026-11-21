import {
  Activity as ActivityIcon,
  ClipboardList,
  Code,
  FlaskConical,
  GitCompareArrows,
  Microscope,
  ShieldCheck,
  type LucideIcon,
  MessagesSquare,
  Rocket,
  Shapes,
  Waypoints,
  Wrench,
} from "lucide-react";

import type { PhaseId, ProjectMeta } from "../lib/types";
import { cn, STATUS_DOT } from "./ui";

export const PHASES: { id: PhaseId; code: string; label: string; icon: LucideIcon; view: string }[] = [
  { id: "requirements", code: "P1", label: "Requirements", icon: ClipboardList, view: "requirements" },
  { id: "design", code: "P2", label: "Design", icon: Shapes, view: "design" },
  { id: "refinement", code: "P3", label: "Refinement", icon: MessagesSquare, view: "review" },
  { id: "code", code: "P4", label: "Code", icon: Code, view: "code" },
  { id: "tests", code: "P5", label: "Tests", icon: FlaskConical, view: "tests" },
  { id: "deploy", code: "P6", label: "Deployment", icon: Rocket, view: "deploy" },
  { id: "maintenance", code: "P7", label: "Maintenance", icon: Wrench, view: "maintenance" },
];

const EXTRA = [
  { view: "changes", label: "Change Studio", icon: GitCompareArrows },
  { view: "blueprint", label: "Living Blueprint", icon: Waypoints },
  { view: "verify", label: "Verification", icon: ShieldCheck },
  { view: "evidence", label: "Evidence Lab", icon: Microscope },
  { view: "activity", label: "Activity & budget", icon: ActivityIcon },
];

export function PhaseRail({
  meta,
  view,
  onNavigate,
  pendingChanges = 0,
}: {
  meta: ProjectMeta;
  view: string;
  onNavigate: (view: string) => void;
  /** change plans waiting for the developer's approval */
  pendingChanges?: number;
}) {
  return (
    <nav className="flex w-56 shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-[var(--line)] p-3 max-md:w-14" aria-label="Phases">
      <div className="px-2 pb-2 pt-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500 max-md:hidden">Phases</div>
      {PHASES.map((phase) => {
        const state = meta.phases[phase.id];
        const selected = view === phase.view || (phase.id === "design" && view === "design");
        const Icon = phase.icon;
        return (
          <button
            key={phase.id}
            onClick={() => onNavigate(phase.view)}
            title={`${phase.code} ${phase.label}`}
            aria-current={selected ? "page" : undefined}
            className={cn(
              "group flex items-start gap-2.5 rounded-lg px-2 py-2 text-left transition-colors",
              selected ? "bg-[var(--accent-soft)] ring-1 ring-inset ring-[var(--accent)]/25" : "hover:bg-white/[0.05]",
            )}
          >
            <Icon className={cn("mt-0.5 size-4 shrink-0", selected ? "text-[var(--accent)]" : "text-slate-500")} />
            <span className="min-w-0 flex-1 max-md:hidden">
              <span className="flex items-center gap-2">
                <span className="font-mono text-[10px] text-slate-500">{phase.code}</span>
                <span className={cn("text-sm", state.status === "locked" ? "text-slate-500" : "text-slate-200")}>
                  {phase.label}
                </span>
                <span className={cn("ml-auto size-1.5 shrink-0 rounded-full", STATUS_DOT[state.status])} />
              </span>
              {state.note && <span className="mt-0.5 block truncate text-[11px] text-slate-500">{state.note}</span>}
            </span>
          </button>
        );
      })}

      <div className="mx-2 my-3 border-t border-white/[0.06]" />
      <div className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500 max-md:hidden">Across phases</div>
      {EXTRA.map(({ view: target, label, icon: Icon }) => (
        <button
          key={target}
          onClick={() => onNavigate(target)}
          title={label}
          aria-current={view === target ? "page" : undefined}
          className={cn(
            "flex items-center gap-2.5 rounded-lg px-2 py-2 text-sm transition-colors",
            view === target ? "bg-[var(--accent-soft)] text-slate-100 ring-1 ring-inset ring-[var(--accent)]/25" : "text-slate-300 hover:bg-white/[0.05]",
          )}
        >
          <Icon className={cn("size-4", view === target ? "text-[var(--accent)]" : "text-slate-500")} />
          <span className="max-md:hidden">{label}</span>
          {target === "changes" && pendingChanges > 0 && (
            <span className="ml-auto rounded-full bg-amber-500/15 px-1.5 text-[11px] font-medium text-amber-300 max-md:hidden" aria-label={`${pendingChanges} waiting for your approval`}>
              {pendingChanges}
            </span>
          )}
        </button>
      ))}
    </nav>
  );
}
