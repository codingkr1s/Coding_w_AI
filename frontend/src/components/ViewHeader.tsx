import type { ReactNode } from "react";

import type { PhaseStatus } from "../lib/types";
import { Badge, StatusBadge } from "./ui";

export function ViewHeader({
  code,
  title,
  subtitle,
  status,
  version,
  actions,
}: {
  code: string;
  title: string;
  subtitle: string;
  status?: PhaseStatus;
  version?: number;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-slate-500">{code}</span>
          <h1 className="text-xl font-semibold tracking-tight text-white">{title}</h1>
          {status && <StatusBadge status={status} />}
          {!!version && <Badge tone="slate">v{version}</Badge>}
        </div>
        <p className="mt-1 text-sm text-slate-400">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Banner({ tone, icon, children }: { tone: "rose" | "amber" | "sky"; icon: ReactNode; children: ReactNode }) {
  const styles = {
    rose: "bg-rose-500/[0.07] text-rose-100 ring-rose-400/25",
    amber: "bg-amber-500/[0.07] text-amber-100 ring-amber-400/25",
    sky: "bg-sky-500/[0.07] text-sky-100 ring-sky-400/25",
  }[tone];
  return <div className={`mb-5 flex items-start gap-3 rounded-xl px-4 py-3 text-sm ring-1 ${styles}`}>{icon}<div className="min-w-0 flex-1">{children}</div></div>;
}
