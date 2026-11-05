import { PHASE_META, STATUS_LABEL } from "../lib/phase";
import type { ProjectMeta } from "../lib/types";
import { cn } from "./ui";

const SEGMENT: Record<string, string> = {
  locked: "bg-[var(--line)]",
  active: "bg-sky-400",
  review: "bg-amber-400",
  approved: "bg-emerald-500",
  stale: "bg-rose-400",
  failed: "bg-rose-500",
  blocked: "bg-amber-500",
};

/** Seven segments, one per phase. Colour = real stored status; the tooltip names the phase and status. */
export function ProgressSteps({ meta, className }: { meta: ProjectMeta; className?: string }) {
  return (
    <div className={cn("flex gap-1", className)} role="img" aria-label="Progress through the seven phases">
      {PHASE_META.map((p) => {
        const status = meta.phases[p.id].status;
        return (
          <span
            key={p.id}
            title={`${p.code} ${p.label}: ${STATUS_LABEL[status]}`}
            className={cn("h-1.5 flex-1 rounded-full", SEGMENT[status], status === "active" && "pulse-dot")}
          />
        );
      })}
    </div>
  );
}
