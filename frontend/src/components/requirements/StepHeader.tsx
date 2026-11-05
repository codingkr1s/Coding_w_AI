import { Check, Minus } from "lucide-react";
import type { ReactNode } from "react";

import type { Flow } from "../../lib/reqflow";
import { cn } from "../ui";

/** Title, one honest sentence about where things stand, the four internal steps, and exactly one primary action. */
export function StepHeader({ flow, intro, note, action, status }: { flow: Flow; intro: string; note?: ReactNode; action?: ReactNode; status: ReactNode }) {
  return (
    <header className="mb-6">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-2xl">
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-100">What should your application do?</h1>
          </div>
          <div className="mt-1.5 flex items-center gap-2 text-xs">{status}</div>
          <p className="mt-2.5 text-[15px] leading-relaxed text-slate-400">{intro}</p>
          {note && <div className="mt-2 text-sm text-slate-400">{note}</div>}
        </div>
        {action && <div className="shrink-0 pt-1">{action}</div>}
      </div>

      <ol className="mt-5 flex items-center gap-1.5 overflow-x-auto pb-1" aria-label="Steps in this phase">
        {flow.steps.map((step, i) => (
          <li key={step.id} className="flex min-w-0 flex-1 items-center gap-1.5" aria-current={step.state === "current" ? "step" : undefined}>
            <span
              className={cn(
                "grid size-5 shrink-0 place-items-center rounded-full text-[10px] font-semibold ring-1 ring-inset",
                step.state === "done" && "bg-emerald-500 text-white ring-emerald-500",
                step.state === "current" && "bg-[var(--accent)] text-[var(--on-accent)] ring-[var(--accent)]",
                step.state === "skipped" && "bg-[var(--surface-2)] text-slate-500 ring-[var(--line-strong)]",
                step.state === "upcoming" && "text-slate-500 ring-[var(--line-strong)]",
              )}
            >
              {step.state === "done" ? <Check className="size-3" aria-hidden /> : step.state === "skipped" ? <Minus className="size-3" aria-hidden /> : i + 1}
            </span>
            <span className={cn("truncate text-xs", step.state === "current" ? "font-medium text-slate-100" : "max-sm:sr-only text-slate-500")}>
              {step.label}
              {step.state === "skipped" && " (not needed)"}
              <span className="sr-only">{step.state === "done" ? ", done" : step.state === "current" ? ", current step" : ""}</span>
            </span>
            {i < flow.steps.length - 1 && <span className="mx-1 h-px min-w-3 flex-1 bg-[var(--line-strong)]" aria-hidden />}
          </li>
        ))}
      </ol>
    </header>
  );
}
