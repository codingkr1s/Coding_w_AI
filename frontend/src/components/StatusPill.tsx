import { AlertTriangle, Check, Circle, Clock, HelpCircle, Minus, Pencil, Split, X } from "lucide-react";

import { statusMeta, type StatusMeta } from "../lib/status";
import { Badge } from "./ui";

const ICONS: Record<StatusMeta["icon"], typeof Check> = {
  check: Check,
  x: X,
  alert: AlertTriangle,
  clock: Clock,
  pencil: Pencil,
  help: HelpCircle,
  circle: Circle,
  split: Split,
  minus: Minus,
};

/** Status with icon and text: colour is never the only signal. */
export function StatusPill({ status, title }: { status: string; title?: string }) {
  const meta = statusMeta(status);
  const Icon = ICONS[meta.icon];
  return (
    <Badge tone={meta.tone} className="whitespace-nowrap">
      <span title={title ?? meta.hint} className="inline-flex items-center gap-1">
        <Icon className="size-3" aria-hidden />
        {meta.label}
      </span>
    </Badge>
  );
}

export function StatusIcon({ status, className }: { status: string; className?: string }) {
  const meta = statusMeta(status);
  const Icon = ICONS[meta.icon];
  return <Icon className={className} aria-label={meta.label} />;
}
