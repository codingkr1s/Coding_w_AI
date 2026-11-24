import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, CircleSlash, Loader2, Shuffle, Wrench, XCircle } from "lucide-react";
import { useMemo, useState } from "react";

import { agentMeta } from "../lib/agents";
import type { LLMCall, OperationEvent, ToolEvent } from "../lib/types";
import { operationOutcome } from "../lib/outcomes";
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

export function OperationsInspector({ ops, calls, busy, goto }: { ops: (OperationEvent | ToolEvent)[]; calls: LLMCall[]; busy: boolean; goto?: (view: string) => void }) {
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
            const outcome = operationOutcome(o, busy);
            const ok = o.calls.filter((c) => c.status === "ok");
            const fallbackUsed = ok.some((c) => c.fallback_from);
            const cached = o.calls.filter((c) => c.status === "cached").length;
            const usd = ok.reduce((n, c) => n + (c.cost_usd ?? 0), 0);
            const agents = [...new Set([...o.calls.map((c) => c.agent), ...o.tools.map((t) => t.agent)])];
            const expanded = open === o.op;
            return (
              <li key={o.op} className="rounded-lg ring-1 ring-inset ring-[var(--line)]">
                <button onClick={() => setOpen(expanded ? null : o.op)} aria-expanded={expanded} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm">
                  {expanded ? <ChevronDown className="size-3.5 shrink-0 text-slate-500" /> : <ChevronRight className="size-3.5 shrink-0 text-slate-500" />}
                  {outcome.tone === "running" ? <Loader2 className="size-4 shrink-0 animate-spin text-sky-400" aria-label="running" />
                    : outcome.tone === "interrupted" ? <CircleSlash className="size-4 shrink-0 text-slate-500" aria-label="interrupted" />
                    : outcome.tone === "ok" ? <CheckCircle2 className="size-4 shrink-0 text-emerald-500" aria-label={outcome.label} />
                    : outcome.tone === "found_problem" || outcome.tone === "limit" ? <AlertTriangle className="size-4 shrink-0 text-amber-500" aria-label={outcome.label} />
                    : <XCircle className="size-4 shrink-0 text-rose-500" aria-label={outcome.label} />}
                  <span className="min-w-0 flex-1 truncate text-slate-200">
                    {o.label}
                    {o.ended?.result && (
                      <span className={cn("ml-2 text-xs", o.ended.result.ok ? "text-slate-500" : "text-amber-300")}>
                        {o.ended.result.ok ? "" : "Result: "}{o.ended.result.text}
                      </span>
                    )}
                  </span>
                  <span className="hidden gap-1 sm:flex">{agents.slice(0, 3).map((a) => <span key={a} className={cn("text-[11px]", agentMeta(a).label)}>{agentMeta(a).short}</span>)}</span>
                  <span className="whitespace-nowrap text-[11px] text-slate-500">
                    {ok.length} call{ok.length === 1 ? "" : "s"}{cached ? ` · ${cached} cached` : ""}{usd ? ` · ${formatCost(usd)}` : ""} · {timeAgo(o.started)}
                  </span>
                  {fallbackUsed && <Badge tone="violet">fallback model</Badge>}
                  {outcome.tone === "limit" && <Badge tone="amber">{outcome.label.replace("stopped: ", "")}</Badge>}
                </button>
                {expanded && (
                  <div className="space-y-1.5 border-t border-[var(--line)] px-3 py-2 text-xs">
                    <p className="text-slate-400">
                      <span className="text-slate-500">Run: </span>{o.ended ? o.ended.status : outcome.label}
                      {o.ended?.result && <><span className="text-slate-500"> · Result: </span><span className={o.ended.result.ok ? "text-emerald-300" : "text-amber-300"}>{o.ended.result.text}</span></>}
                      {o.ended?.result && goto && <button className="ml-2 text-[var(--accent)] underline-offset-2 hover:underline" onClick={() => goto(o.ended!.result!.screen)}>Open</button>}
                    </p>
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
                              {entry.c.fallback_from && (entry.c.status === "ok" || entry.c.status === "cached") && (
                                <span className="mr-1.5 inline-flex items-center gap-1 text-violet-300" title={`Answered by the fallback model instead of ${entry.c.fallback_from} (${entry.c.fallback_reason?.replace(/_/g, " ")})`}>
                                  <Shuffle className="size-3" aria-hidden /> {entry.c.model}
                                </span>
                              )}
                              {entry.c.status === "cached" ? "reused from cache" : entry.c.status === "failed" ? <span className="text-rose-300">failed: {entry.c.error}</span>
                                : entry.c.status === "fallback_offered" ? <span className="text-amber-300">fallback {entry.c.model} offered ({entry.c.fallback_reason?.replace(/_/g, " ")})</span>
                                : entry.c.status === "fallback_rejected" ? <span className="text-rose-300">fallback {entry.c.model} not used: {entry.c.error}</span>
                                : entry.c.status === "fallback_started" ? <span className="text-violet-300">switching to {entry.c.model}</span>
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
