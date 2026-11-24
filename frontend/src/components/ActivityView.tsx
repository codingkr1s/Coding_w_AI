import { History, Route } from "lucide-react";

import { agentMeta } from "../lib/agents";
import { BudgetPanel } from "./BudgetPanel";
import { OperationsInspector } from "./OperationsInspector";
import type { Health } from "../lib/types";
import { ViewHeader } from "./ViewHeader";
import { Badge, Card, cn, formatCost, SectionTitle, timeAgo } from "./ui";
import type { ViewProps } from "./Workspace";

export function ActivityView({ state, health, goto }: ViewProps & { health: Health | null }) {
  // fallback_* entries are routing notices, not requests: they are not counted as calls
  const requests = state.calls.filter((c) => c.status === "ok" || c.status === "cached" || c.status === "failed");
  const calls = [...requests].reverse();
  const ok = requests.filter((c) => c.status === "ok");
  const cached = requests.filter((c) => c.status === "cached").length;
  const failed = requests.filter((c) => c.status === "failed").length;
  const viaFallback = ok.filter((c) => c.fallback_from).length;
  const tokens = ok.reduce((n, c) => n + (c.input_tokens ?? 0) + (c.output_tokens ?? 0), 0);
  const seconds = ok.reduce((n, c) => n + (c.seconds ?? 0), 0);

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
       
        title="Activity & history"
        subtitle="Which agent called which model, what it cost, and how every artefact changed over time."
      />

      <div className="mb-6 grid gap-3 sm:grid-cols-4">
        <Stat label="AI requests (this project)" value={String(ok.length)} hint={`${failed ? `${failed} failed` : "no failed request"}${cached ? ` · ${cached} answered from cache` : ""}${viaFallback ? ` · ${viaFallback} by the fallback model` : ""}`} />
        <Stat label="Tokens (this project)" value={tokens.toLocaleString()} hint="input + output of paid requests" />
        <Stat label="Project spend" value={formatCost(state.meta?.cost.usd ?? 0)} hint={`as reported per request${state.meta?.cost.uncertain ? "; some prices unknown" : ""}`} />
        <Stat label="Model time" value={`${seconds.toFixed(0)} s`} hint="sum of request durations" />
      </div>

      <div className="mb-5 grid gap-5 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <OperationsInspector ops={state.ops} calls={state.calls} busy={state.busy} goto={goto} />
        </div>
        <BudgetPanel projectId={state.meta!.id} tick={state.tick} busy={state.busy}
          offer={state.meta?.last_failure?.category === "fallback_offer" ? state.meta.last_failure.offer : null}
          failedStep={state.meta?.last_failure?.label} />
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-2">
          <SectionTitle>LLM calls</SectionTitle>
          {calls.length === 0 ? (
            <p className="text-sm text-slate-500">No calls yet.</p>
          ) : (
            <div className="max-h-[480px] overflow-y-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]" tabIndex={0} role="region" aria-label="LLM calls (scrollable)">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-[var(--surface)] text-[10px] uppercase tracking-wider text-slate-500">
                  <tr>
                    {["When", "Agent", "Task", "Model", "Tokens in/out", "Time", "Cost"].map((h) => (
                      <th key={h} className="px-2 py-2 font-semibold">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c) => (
                    <tr key={c.id} className="border-t border-white/[0.04] align-top">
                      <td className="whitespace-nowrap px-2 py-1.5 text-slate-500">{timeAgo(c.ts)}</td>
                      <td className={cn("px-2 py-1.5 font-medium", agentMeta(c.agent).label)}>{agentMeta(c.agent).short}</td>
                      <td className="px-2 py-1.5 font-mono text-slate-400">{c.task}</td>
                      <td className="px-2 py-1.5 font-mono text-slate-300">
                        {c.model}
                        {c.fallback_from && <div className="mt-0.5 font-sans text-violet-300">fallback for {c.fallback_from} ({c.fallback_reason?.replace(/_/g, " ")})</div>}
                        {c.status === "failed" && <div className="mt-0.5 font-sans text-rose-300">{c.error}</div>}
                        {c.attempt && c.attempt > 1 && <div className="mt-0.5 font-sans text-amber-300">repair attempt {c.attempt}</div>}
                      </td>
                      <td className="whitespace-nowrap px-2 py-1.5 text-slate-400">
                        {c.status === "ok" ? `${c.input_tokens?.toLocaleString()} / ${c.output_tokens?.toLocaleString()}` : "–"}
                      </td>
                      <td className="px-2 py-1.5 text-slate-400">{c.seconds !== undefined ? `${c.seconds}s` : "–"}</td>
                      <td className="px-2 py-1.5 text-slate-400">{c.status === "ok" ? formatCost(c.cost_usd ?? 0) : c.status === "cached" ? <Badge tone="emerald">cached</Badge> : <Badge tone="rose">failed</Badge>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="p-4">
          <SectionTitle>
            <span className="inline-flex items-center gap-1.5">
              <Route className="size-3.5" /> Model routing
            </span>
          </SectionTitle>
          {!health ? (
            <p className="text-sm text-slate-500">Unavailable.</p>
          ) : (
            <ul className="space-y-3">
              {Object.entries(health.agents).map(([agent, chain]) => {
                const active = chain.find((spec) => health.providers[spec.split(":")[0]]?.ok);
                return (
                  <li key={agent}>
                    <div className={cn("text-sm font-medium", agentMeta(agent).label)}>{agentMeta(agent).name}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1 font-mono text-[11px]">
                      {chain.map((spec, i) => (
                        <span key={spec} className="flex items-center gap-1">
                          {i > 0 && <span className="text-slate-600">→</span>}
                          <span className={spec === active ? "text-emerald-300" : "text-slate-500"}>{spec}</span>
                        </span>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-4 text-[11px] leading-relaxed text-slate-500">
            Chains live in <code className="font-mono">config/models.toml</code>. Green marks the model currently in use. An
            optional fallback model is enabled per project under AI budget.
          </p>
        </Card>
      </div>

      <Card className="mt-5 p-4">
        <SectionTitle>
          <span className="inline-flex items-center gap-1.5">
            <History className="size-3.5" /> Artefact history
          </span>
        </SectionTitle>
        {state.history.length === 0 ? (
          <p className="text-sm text-slate-500">No artefacts yet.</p>
        ) : (
          <ol className="relative space-y-3 border-l border-white/[0.08] pl-5">
            {[...state.history].reverse().map((h, i) => (
              <li key={i} className="relative">
                <span className={cn("absolute -left-[25px] top-1.5 size-2 rounded-full ring-4 ring-[var(--bg)]", agentMeta(h.agent).dot)} />
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone="indigo">
                    {h.artefact} v{h.version}
                  </Badge>
                  <span className={cn("text-xs font-medium", agentMeta(h.agent).label)}>{agentMeta(h.agent).short}</span>
                  <span className="text-xs text-slate-500">{timeAgo(h.ts)}</span>
                </div>
                <p className="mt-0.5 text-sm text-slate-400">{h.summary}</p>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="px-4 py-3">
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-semibold text-white">{value}</div>
      {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
    </Card>
  );
}
