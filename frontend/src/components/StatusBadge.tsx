import { AlertTriangle, Check, CircleDashed, Clock, Loader2, MessageCircleQuestion, Play, ShieldAlert, X } from "lucide-react";

import { DISPLAY, type DisplayStatus } from "../lib/presentation";
import { cn } from "./ui";

const ICON: Record<DisplayStatus, typeof Check> = {
  not_started: CircleDashed,
  ready: Play,
  working: Loader2,
  needs_input: MessageCircleQuestion,
  needs_review: AlertTriangle,
  approved: Check,
  approved_unverified: ShieldAlert,
  out_of_date: Clock,
  failed: X,
  blocked: ShieldAlert,
};

/** The one status display: icon + label, coloured by tone, explained on hover. */
export function StatusBadge({ status, size = "sm", className }: { status: DisplayStatus; size?: "sm" | "md"; className?: string }) {
  const meta = DISPLAY[status];
  const Icon = ICON[status];
  return (
    <span title={meta.hint}
      className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-md font-medium", `tone-${meta.tone} bg-tone-${meta.tone}`,
        size === "sm" ? "px-1.5 py-0.5 text-[11px]" : "px-2 py-1 text-xs", className)}>
      <Icon className={cn(size === "sm" ? "size-3" : "size-3.5", status === "working" && "animate-spin")} aria-hidden />
      {meta.label}
    </span>
  );
}

/** Compact marker for dense lists (the rail): icon only visually, the label stays available to screen readers. */
export function StatusMark({ status }: { status: DisplayStatus }) {
  const meta = DISPLAY[status];
  const Icon = ICON[status];
  return (
    <span className={cn("inline-grid size-5 shrink-0 place-items-center rounded-full", `tone-${meta.tone} bg-tone-${meta.tone}`)} title={meta.label}>
      <Icon className={cn("size-3", status === "working" && "animate-spin")} aria-hidden />
      <span className="sr-only">{meta.label}</span>
    </span>
  );
}
