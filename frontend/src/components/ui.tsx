import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { chipClasses, refLabel } from "../lib/refs";
import type { PhaseStatus } from "../lib/types";

export function cn(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-[var(--accent)] text-[var(--on-accent)] hover:brightness-110 active:brightness-95",
  secondary: "bg-[var(--surface)] text-slate-200 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line-strong)] hover:bg-[var(--surface-2)]",
  ghost: "text-slate-400 hover:text-slate-100 hover:bg-white/[0.06]",
  danger: "bg-rose-500/10 text-rose-300 ring-1 ring-inset ring-rose-400/25 hover:bg-rose-500/20",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  className,
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        VARIANTS[variant],
        className,
      )}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" />}
      {children}
    </button>
  );
}

type Tone = "slate" | "sky" | "violet" | "amber" | "emerald" | "rose" | "indigo" | "teal";

const TONES: Record<Tone, string> = {
  slate: "bg-slate-500/10 text-slate-300 ring-slate-400/20",
  sky: "bg-sky-500/10 text-sky-300 ring-sky-400/25",
  violet: "bg-violet-500/10 text-violet-300 ring-violet-400/25",
  amber: "bg-amber-500/10 text-amber-300 ring-amber-400/25",
  emerald: "bg-emerald-500/10 text-emerald-300 ring-emerald-400/25",
  rose: "bg-rose-500/10 text-rose-300 ring-rose-400/25",
  indigo: "bg-indigo-500/10 text-indigo-300 ring-indigo-400/25",
  teal: "bg-teal-500/10 text-teal-300 ring-teal-400/25",
};

export function Badge({ tone = "slate", className, children }: { tone?: Tone; className?: string; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

const STATUS: Record<PhaseStatus, { tone: Tone; label: string }> = {
  locked: { tone: "slate", label: "Locked" },
  active: { tone: "sky", label: "In progress" },
  review: { tone: "amber", label: "Needs review" },
  approved: { tone: "emerald", label: "Approved" },
  stale: { tone: "rose", label: "Out of date" },
  failed: { tone: "rose", label: "Failed" },
  blocked: { tone: "amber", label: "Blocked" },
};

export function StatusBadge({ status }: { status: PhaseStatus }) {
  const { tone, label } = STATUS[status];
  return <Badge tone={tone}>{label}</Badge>;
}

export const STATUS_DOT: Record<PhaseStatus, string> = {
  locked: "bg-slate-600",
  active: "bg-sky-400 pulse-dot",
  review: "bg-amber-400",
  approved: "bg-emerald-400",
  stale: "bg-rose-400",
  failed: "bg-rose-500",
  blocked: "bg-amber-500",
};

/** Clickable id chip ("REQ-3", "class:Task") that opens the trace drawer. */
export function RefChip({ id, onSelect, active }: { id: string; onSelect?: (id: string) => void; active?: boolean }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onSelect?.(id);
      }}
      className={cn(
        "inline-flex min-h-6 items-center whitespace-nowrap rounded-md px-1.5 py-0.5 font-mono text-[11px] ring-1 ring-inset transition-colors",
        chipClasses(id),
        active && "ring-2 ring-amber-400/70",
        !onSelect && "cursor-default",
      )}
    >
      {refLabel(id)}
    </button>
  );
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  return (
    <div className={cn("md", className)}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </div>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className={cn("rounded-lg bg-[var(--surface)] shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]", className)}>{children}</div>
  );
}

export function EmptyState({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex h-full min-h-72 flex-col items-center justify-center px-6 text-center">
      <div className="mb-4 grid size-11 place-items-center rounded-lg bg-[var(--surface-2)] text-slate-400 ring-1 ring-[var(--line)]">
        {icon}
      </div>
      <h3 className="text-base font-semibold text-slate-100">{title}</h3>
      {children && <div className="mt-1.5 max-w-md text-sm text-slate-400">{children}</div>}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">{children}</h3>
      {action}
    </div>
  );
}

export function formatCost(usd: number): string {
  if (usd === 0) return "$0.00";
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`;
}

export function timeAgo(ts: number): string {
  const seconds = Math.max(0, Date.now() / 1000 - ts);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

/** Shared look for text inputs and textareas. */
export const FIELD =
  "w-full rounded-md bg-[var(--surface)] px-3 py-2 text-sm text-slate-100 ring-1 ring-inset ring-[var(--line-strong)] placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-[var(--accent)]";

/** Small keyboard-style label. */
export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-[var(--line-strong)] bg-[var(--surface-2)] px-1.5 py-0.5 font-mono text-[10px] text-slate-400">{children}</kbd>;
}

/** Term with an explanation on hover and keyboard focus (native tooltip, always reachable). */
export function Term({ term, children }: { term: string; children: ReactNode }) {
  return (
    <span tabIndex={0} title={term} className="cursor-help underline decoration-dotted decoration-slate-500 underline-offset-4">
      {children}
    </span>
  );
}
