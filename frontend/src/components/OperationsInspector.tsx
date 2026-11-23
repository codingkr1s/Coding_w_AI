import { CheckCircle2, ChevronDown, ChevronRight, CircleSlash, Loader2, Wrench, XCircle } from "lucide-react";
import { useMemo, useState } from "react";

import { agentMeta } from "../lib/agents";
import type { LLMCall, OperationEvent, ToolEvent } from "../lib/types";
import { Badge, Card, cn, formatCost, SectionTitle, timeAgo } from "./ui";

interface Operation {
  op: string;
  label: string;
  started: number;
  ended?: OperationEvent;
  calls: LLMCall[];
  tools: ToolEvent[];
}

/** Groups the recorded events by operation (one background job): which agent did what, with which tools, at what cost. */
export function groupOperations(ops: (OperationEvent | ToolEvent)[], calls: LLMCall[]): Operation[] {
  const byId = new Map<string, Operation>();
  for (const e of ops) {
    if (!e.op) continue;
    if (e.type === "operation") {
      const current = byId.get(e.op) ?? { op: e.op, label: e.label, started: e.ts, calls: [], tools: [] };
      if (e.status === "started") current.started = e.ts;
      else current.ended = e;
      current.label = e.label;
      byId.set(e.op, current);
    } else if (byId.has(e.op)) {
      byId.get(e.op)!.tools.push(e);
    }
  }
  for (const c of calls) if (c.op && byId.has(c.op)) byId.get(c.op)!.calls.push(c);
  return [...byId.values()].sort((a, b) => b.started - a.started);
}

export function OperationsInspector({ ops, calls, busy }: { ops: (OperationEvent | ToolEvent)[]; calls: LLMCall[]; busy: boolean }) {
  const grouped = useMemo(() => groupOperations(ops, calls), [ops, calls]);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card className="p-4">
      <SectionTitle>Agent operations</SectionTitle>
      {grouped.length === 0 ? (
        <p className="text-sm text-slate-500">No operation recorded yet. Every agent job (analysing a change, generating code, running tests) appears here with its AI calls and tool use.</p>
      ) : (
        <ul className="max-h-[420px] space-y-1.5 overflow-y-auto" aria-live="polite">
          {grouped.slice(0, 60).map((o) => {
            const running = !o.ended;
            const status = o.ended?.status ?? "started";
            const ok = o.calls.filter((c) => c.status === "ok");
            const cached = o.calls.filter((c) => c.status === "cached").length;
            const usd = ok.reduce((n, c) => n + (c.cost_usd ?? 0), 0);
            const agents = [...new Set([...o.calls.map((c) => c.agent), ...o.tools.map((t) => t.agent)])];
            const expanded = open === o.op;
            return (
              <li key={o.op} className="rounded-lg ring-1 ring-inset ring-[var(--line)]">
                <button onClick={() => setOpen(expanded ? null : o.op)} aria-expanded={expanded} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm">
                  {expanded ? <ChevronDown className="size-3.5 shrink-0 text-slate-500" /> : <ChevronRight className="size-3.5 shrink-0 text-slate-500" />}
                  {running ? (busy ? <Loader2 className="size-4 shrink-0 animate-spin text-sky-400" aria-label="running" /> : <CircleSlash className="size-4 shrink-0 text-slate-500" aria-label="interrupted" />)
                    : status === "completed" ? <CheckCircle2 className="size-4 shrink-0 text-emerald-500" aria-label="completed" /> : <XCircle className="size-4 shrink-0 text-rose-500" aria-label={status} />}
                  <span className="min-w-0 flex-1 truncate text-slate-200">{o.label}</span>
                  <span className="hidden gap-1 sm:flex">{agents.slice(0, 3).map((a) => <span key={a} className={cn("text-[11px]", agentMeta(a).label)}>{agentMeta(a).short}</span>)}</span>
                  <span className="whitespace-nowrap text-[11px] text-slate-500">
                    {ok.length} call{ok.length === 1 ? "" : "s"}{cached ? ` · ${cached} cached` : ""}{usd ? ` · ${formatCost(usd)}` : ""} · {timeAgo(o.started)}
                  </span>
                  {status === "budget" && <Badge tone="amber">budget</Badge>}
                  {status === "quota" && <Badge tone="amber">provider budget used up</Badge>}
                </button>
                {expanded && (
                  <div className="space-y-1.5 border-t border-[var(--line)] px-3 py-2 text-xs">
                    {o.ended?.detail && <p className="text-rose-300">{o.ended.detail}</p>}
                    {o.calls.length === 0 && o.tools.length === 0 && <p className="text-slate-500">No AI call and no tool use: this step was deterministic.</p>}
                    {[...o.calls.map((c) => ({ ts: c.ts, kind: "llm" as const, c })), ...o.tools.map((t) => ({ ts: t.ts, kind: "tool" as const, t }))]
                      .sort((a, b) => a.ts - b.ts)
                      .map((entry, i) =>
                        entry.kind === "llm" ? (
                          <div key={i} className="flex items-center gap-2">
                            <span className={cn("w-20 shrink-0 font-medium", agentMeta(entry.c.agent).label)}>{agentMeta(entry.c.agent).short}</span>
                            <span className="font-mono text-slate-400">{entry.c.task}</span>
                            <span className="ml-auto text-slate-500">
                              {entry.c.status === "cached" ? "reused from cache" : entry.c.status === "failed" ? <span className="text-rose-300">failed: {entry.c.error}</span>
                                : `${entry.c.input_tokens ?? 0}/${entry.c.output_tokens ?? 0} tokens${entry.c.attempt && entry.c.attempt > 1 ? `, repair ${entry.c.attempt}` : ""}`}
                            </span>
                          </div>
                        ) : (
                          <div key={i} className="flex items-center gap-2 text-slate-400">
                            <Wrench className="size-3 shrink-0" aria-hidden />
                            <span className={cn("w-[66px] shrink-0", agentMeta(entry.t.agent).label)}>{agentMeta(entry.t.agent).short}</span>
                            <span className="font-mono">{entry.t.tool}</span>
                            <span className="truncate font-mono text-slate-500">{entry.t.path}</span>
                            <span className="ml-auto flex shrink-0 items-center gap-1.5">
                              {entry.t.selected_by === "model" && <span title="The agent's model chose this tool from its permitted read-only tools">chosen by the agent</span>}
                              {entry.t.status && entry.t.status !== "ok" && <Badge tone={entry.t.status === "rejected" ? "amber" : "rose"}>{entry.t.status}</Badge>}
                              {entry.t.outcome && <span>{entry.t.outcome}</span>}
                            </span>
                          </div>
                        ),
                      )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-3 text-[11px] text-slate-500">Observable actions only: calls, tools, results and costs. Agents' private reasoning is not recorded.</p>
    </Card>
  );
}
