import { Gauge, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import type { BudgetLimits } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { Button, Card, cn, FIELD, formatCost, SectionTitle } from "./ui";

const FIELDS: { key: keyof BudgetLimits; label: string; unit: string; used: (u: { calls: number; input_tokens: number; output_tokens: number; usd: number }) => number }[] = [
  { key: "max_calls_per_operation", label: "AI calls per operation", unit: "calls", used: () => NaN },
  { key: "max_calls_per_project", label: "AI calls per project", unit: "calls", used: (u) => u.calls },
  { key: "max_tokens_per_project", label: "Tokens per project", unit: "tokens", used: (u) => u.input_tokens + u.output_tokens },
  { key: "max_usd_per_project", label: "Spend per project", unit: "USD", used: (u) => u.usd },
];

/** Budget limits are checked before every AI request; the cache reuses answers to identical requests at no cost. */
export function BudgetPanel({ projectId, tick, busy }: { projectId: string; tick: number; busy: boolean }) {
  const { data, reload } = useRemote(() => api.budget(projectId), tick);
  const [draft, setDraft] = useState<Partial<Record<keyof BudgetLimits, string>>>({});
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (data) setDraft(Object.fromEntries(FIELDS.map((f) => [f.key, data.limits[f.key] == null ? "" : String(data.limits[f.key])])));
  }, [data]);
  if (!data) return null;

  const save = async () => {
    const body: Partial<BudgetLimits> = {};
    for (const f of FIELDS) {
      const raw = (draft[f.key] ?? "").trim();
      if (raw) body[f.key] = Number(raw);
    }
    try {
      await api.saveBudget(projectId, body);
      setMessage("Saved. The limits apply from the next AI call.");
      await reload();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Card className="p-4">
      <SectionTitle>
        <span className="inline-flex items-center gap-1.5"><Gauge className="size-3.5" /> AI budget</span>
      </SectionTitle>
      {data.mock && <p className="mb-2 text-xs text-slate-500">Mock mode: canned answers, no cost. Limits still count calls.</p>}
      {data.provider && data.provider.limit_usd != null && (
        <div className="mb-3 rounded-md bg-[var(--surface-2)] p-2.5 text-xs text-slate-300">
          <div className="flex items-center justify-between">
            <span className="font-medium">Provider budget ({data.provider.reset_interval ?? "total"})</span>
            <span>{formatCost(data.provider.spent_today_usd ?? 0)} of {formatCost(data.provider.limit_usd)} used</span>
          </div>
          <span className="mt-1 block h-1 overflow-hidden rounded bg-[var(--surface)]" aria-hidden>
            <span className="block h-full bg-sky-500" style={{ width: `${Math.min(100, ((data.provider.spent_today_usd ?? 0) / data.provider.limit_usd) * 100)}%` }} />
          </span>
          <span className="mt-1 block text-slate-500">
            Set by the key owner (e.g. the university). When it is used up, AI steps stop safely{data.provider.resets_at ? ` until ${new Date(data.provider.resets_at).toLocaleString()}` : ""}.
          </span>
        </div>
      )}
      <div className="space-y-2.5">
        {FIELDS.map((f) => {
          const used = f.used(data.usage);
          const limit = data.limits[f.key];
          const ratio = Number.isFinite(used) && limit ? Math.min(1, used / limit) : 0;
          return (
            <label key={f.key} className="block text-xs text-slate-400">
              <span className="flex items-center justify-between">
                <span>{f.label}</span>
                {Number.isFinite(used) && <span>{f.unit === "USD" ? formatCost(used) : used.toLocaleString()} used{data.usage.uncertain && f.unit === "USD" ? " (price unknown for some calls)" : ""}</span>}
              </span>
              <input type="number" min={0} step={f.unit === "USD" ? "0.5" : "1"} className={cn(FIELD, "mt-1 py-1.5")} placeholder="no limit"
                value={draft[f.key] ?? ""} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} aria-label={`${f.label} limit`} />
              {limit != null && Number.isFinite(used) && (
                <span className="mt-1 block h-1 overflow-hidden rounded bg-[var(--surface-2)]" aria-hidden>
                  <span className={cn("block h-full", ratio > 0.85 ? "bg-rose-500" : ratio > 0.6 ? "bg-amber-500" : "bg-emerald-500")} style={{ width: `${ratio * 100}%` }} />
                </span>
              )}
            </label>
          );
        })}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" disabled={busy} onClick={save}>Save limits</Button>
        <Button size="sm" variant="ghost" disabled={busy || !data.cache.entries}
          onClick={async () => { const r = await api.clearCache(projectId); setMessage(`Removed ${r.removed} cached answer(s).`); await reload(); }}>
          <Trash2 className="size-3.5" /> Clear cache ({data.cache.entries})
        </Button>
      </div>
      {message && <p role="status" className="mt-2 text-xs text-slate-400">{message}</p>}
      <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
        A limit is checked before every request, retries included; when it is reached the step stops, nothing is applied, and you can raise it and retry.
        {data.cache.enabled ? ` ${data.usage.cached ?? 0} answer(s) were reused from the cache so far.` : " The cache is switched off (WINGMAN_LLM_CACHE=0)."}
      </p>
    </Card>
  );
}
