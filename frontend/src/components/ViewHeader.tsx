import type { ReactNode } from "react";

import { displayStatus, PHASES } from "../lib/presentation";
import { usePresentation } from "../lib/presentationContext";
import type { PhaseId, PhaseStatus } from "../lib/types";
import { StatusBadge } from "./StatusBadge";
import { Badge } from "./ui";

const CODE_PHASE: Record<string, PhaseId> = Object.fromEntries(PHASES.map((p) => [p.code, p.id]));

/**
 * Page header used by every view. The status shown is the derived display status (one vocabulary, honest about
 * "working" vs "ready"); the raw backend status is only a fallback outside a project. Only phase codes (P1-P7) are
 * shown as an eyebrow: internal grading codes never reach the user.
 */
export function ViewHeader({ code, title, subtitle, status, version, actions }: {
  code?: string;
  title: string;
  subtitle: ReactNode;
  status?: PhaseStatus;
  version?: number;
  actions?: ReactNode;
}) {
  const ctx = usePresentation();
  const codes = code?.split(/\s*·\s*/).filter((c) => /^P[1-7]$/.test(c)) ?? [];
  // The Architecture workspace spans P2 and P3; its status is the refinement status, which follows the design until
  // the design is approved.
  const architecture = codes.includes("P2") && codes.includes("P3");
  const phaseCode = architecture ? "P2–P3" : codes[0];
  const phase: PhaseId | undefined = architecture ? "refinement" : phaseCode ? CODE_PHASE[phaseCode] : undefined;
  const display = phase && ctx ? ctx.statuses[phase] : phase && status ? displayStatus(phase, { status, note: "", updated_at: 0 }, { busy: false }) : undefined;
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          {phaseCode && <span className="font-mono text-xs text-slate-500">{phaseCode}</span>}
          <h1 tabIndex={-1} className="text-xl font-semibold tracking-tight text-white outline-none">{title}</h1>
          {display && <StatusBadge status={display} />}
          {!!version && <Badge tone="slate">v{version}</Badge>}
        </div>
        <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Banner({ tone, icon, children }: { tone: "rose" | "amber" | "sky"; icon: ReactNode; children: ReactNode }) {
  const styles = {
    rose: "bg-tone-danger ring-rose-400/25",
    amber: "bg-tone-warning ring-amber-400/25",
    sky: "bg-tone-info ring-sky-400/25",
  }[tone];
  return <div className={`mb-5 flex items-start gap-3 rounded-xl px-4 py-3 text-sm text-slate-200 ring-1 ring-inset ${styles}`}>{icon}<div className="min-w-0 flex-1">{children}</div></div>;
}
