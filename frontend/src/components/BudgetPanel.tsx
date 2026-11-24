import { Gauge, ShieldCheck, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import type { BudgetLimits } from "../lib/types";
import type { CacheSummary, FallbackOffer, FallbackPolicy, FallbackView } from "../lib/types-evidence";
import { useRemote } from "../lib/useRemote";
import { Modal } from "./Modal";
import { Button, Card, cn, FIELD, formatCost, SectionTitle, timeAgo } from "./ui";

const FIELDS: { key: keyof BudgetLimits; label: string; scope: string; unit: string; used: (u: { calls: number; input_tokens: number; output_tokens: number; usd: number }) => number }[] = [
  { key: "max_calls_per_operation", label: "AI requests per operation", scope: "one job, e.g. generating code", unit: "calls", used: () => NaN },
  { key: "max_calls_per_project", label: "AI requests per project", scope: "this project, all time", unit: "calls", used: (u) => u.calls },
  { key: "max_tokens_per_project", label: "Tokens per project", scope: "this project, in + out", unit: "tokens", used: (u) => u.input_tokens + u.output_tokens },
  { key: "max_usd_per_project", label: "Project spend", scope: "this project, as reported per call", unit: "USD", used: (u) => u.usd },
];

export const POLICY_TEXT: Record<FallbackPolicy, { label: string; hint: string }> = {
  disabled: { label: "Never", hint: "Steps stop when the primary model cannot answer." },
  ask: { label: "Ask first", hint: "The step stops and offers the fallback; you allow it once." },
  auto: { label: "Automatic", hint: "Used without asking, only for the eligible failures." },
};

/** Wingman's own limits (checked before every AI request), the provider's key limit, the fallback policy and the cache. */
export function BudgetPanel({ projectId, tick, busy, offer, failedStep }: { projectId: string; tick: number; busy: boolean; offer?: FallbackOffer | null; failedStep?: string }) {
  const { data, reload } = useRemote(() => api.budget(projectId), tick);
  const [draft, setDraft] = useState<Partial<Record<keyof BudgetLimits, string>>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [confirmCache, setConfirmCache] = useState<CacheSummary | null>(null);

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
      setMessage("Saved. The limits apply from the next AI request.");
      await reload();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  const openCacheDialog = async () => {
    try {
      setConfirmCache(await api.cacheSummary(projectId));
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Card className="p-4">
      <SectionTitle>
        <span className="inline-flex items-center gap-1.5"><Gauge className="size-3.5" /> AI budget</span>
      </SectionTitle>
      {data.mock && <p className="mb-2 text-xs text-slate-500">Mock mode: canned answers, no cost. Limits still count requests.</p>}
      {data.provider && data.provider.limit_usd != null && (
        <div className="mb-3 rounded-md bg-[var(--surface-2)] p-2.5 text-xs text-slate-300">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">API key limit ({data.provider.reset_interval ?? "total"}, all projects)</span>
            <span className="whitespace-nowrap">{formatCost(data.provider.spent_today_usd ?? 0)} of {formatCost(data.provider.limit_usd)}</span>
          </div>
          <span className="mt-1 block h-1 overflow-hidden rounded bg-[var(--surface)]" aria-hidden>
            <span className="block h-full bg-sky-500" style={{ width: `${Math.min(100, ((data.provider.spent_today_usd ?? 0) / data.provider.limit_usd) * 100)}%` }} />
          </span>
          <span className="mt-1 block text-slate-500">
            Reported by the provider for the whole key (set by its owner, e.g. the university), so it includes other projects and
            uses. When it is used up, AI steps stop safely{data.provider.resets_at ? ` until ${new Date(data.provider.resets_at).toLocaleString()}` : ""}.
          </span>
        </div>
      )}
      <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">Wingman limits for this project</div>
      <div className="space-y-2.5">
        {FIELDS.map((f) => {
          const used = f.used(data.usage);
          const limit = data.limits[f.key];
          const ratio = Number.isFinite(used) && limit ? Math.min(1, used / limit) : 0;
          return (
            <label key={f.key} className="block text-xs text-slate-400">
              <span className="flex items-center justify-between gap-2">
                <span>{f.label} <span className="text-slate-500">· {f.scope}</span></span>
                {Number.isFinite(used) && <span className="whitespace-nowrap">{f.unit === "USD" ? formatCost(used) : used.toLocaleString()} used{data.usage.uncertain && f.unit === "USD" ? " (some prices unknown)" : ""}</span>}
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
        <Button size="sm" variant="ghost" disabled={busy || !data.cache.entries} onClick={openCacheDialog}>
          <Trash2 className="size-3.5" /> Clear cache…
        </Button>
      </div>
      {message && <p role="status" className="mt-2 text-xs text-slate-400">{message}</p>}
      <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
        A limit is checked before every request, retries included; when it is reached the step stops, nothing is applied, and you can raise it and retry.
        {data.cache.enabled ? ` Cache: ${data.cache.entries} stored answer(s); ${data.usage.cached ?? 0} request(s) answered from it so far, at no cost.` : " The cache is switched off (WINGMAN_LLM_CACHE=0)."}
      </p>

      {data.fallback && <FallbackControl projectId={projectId} view={data.fallback} busy={busy} onChanged={reload} offer={offer} failedStep={failedStep} />}

      {confirmCache && (
        <Modal
          title={`Clear ${confirmCache.entries} stored AI answer(s)?`}
          wide
          alert
          onClose={() => setConfirmCache(null)}
          footer={
            <>
              <Button size="sm" variant="ghost" onClick={() => setConfirmCache(null)}>Keep the cache</Button>
              <Button size="sm" variant="danger" onClick={async () => {
                const r = await api.clearCache(projectId);
                setConfirmCache(null);
                setMessage(`Removed ${r.removed} stored answer(s). Artefacts are unchanged.`);
                await reload();
              }}>Clear cache</Button>
            </>
          }
        >
          <ul className="list-disc space-y-1 pl-5">
            {confirmCache.consequences.map((c) => <li key={c}>{c}</li>)}
          </ul>
          {Object.keys(confirmCache.by_agent).length > 0 && (
            <div className="mt-3">
              <div className="mb-1 text-xs font-medium text-slate-300">What is stored (this project only)</div>
              <ul className="grid grid-cols-[1fr_auto] gap-x-4 text-xs">
                {Object.entries(confirmCache.by_agent).map(([k, n]) => (
                  <li key={k} className="contents"><span className="font-mono text-slate-400">{k}</span><span className="text-right text-slate-400">{n}</span></li>
                ))}
              </ul>
              <p className="mt-2 text-[11px] text-slate-500">
                Models: {Object.entries(confirmCache.by_model).map(([m, n]) => `${m} ×${n}`).join(", ")}
                {confirmCache.oldest ? ` · stored ${timeAgo(confirmCache.oldest)} – ${timeAgo(confirmCache.newest ?? confirmCache.oldest)}` : ""}
              </p>
            </div>
          )}
        </Modal>
      )}
    </Card>
  );
}

function FallbackControl({ projectId, view, busy, onChanged, offer, failedStep }: { projectId: string; view: FallbackView; busy: boolean; onChanged: () => void; offer?: FallbackOffer | null; failedStep?: string }) {
  const [error, setError] = useState<string | null>(null);
  const set = async (policy: FallbackPolicy) => {
    setError(null);
    try {
      await api.setFallbackPolicy(projectId, policy);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <div className="mt-4 border-t border-[var(--line)] pt-3">
      <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-300">
        <ShieldCheck className="size-3.5" aria-hidden /> Fallback model
      </div>
      {!view.configured ? (
        <p className="text-[11px] leading-relaxed text-slate-500">
          None configured: every step uses only <span className="font-mono">{view.primary.join(" → ")}</span>. A fallback (e.g. Gemini) is
          added under <code className="font-mono">[fallback]</code> in <code className="font-mono">config/models.toml</code> and then enabled here per project.
        </p>
      ) : (
        <>
          <p className="mb-2 text-[11px] text-slate-500">
            <span className="font-mono text-slate-300">{view.configured.model}</span> if <span className="font-mono">{view.primary[0]}</span> cannot answer.
          </p>
          <div role="radiogroup" aria-label="When may the fallback model be used?" className="grid grid-cols-3 gap-1">
            {(Object.keys(POLICY_TEXT) as FallbackPolicy[]).map((p) => (
              <button key={p} role="radio" aria-checked={view.policy === p} disabled={busy} onClick={() => set(p)}
                className={cn("rounded-md px-2 py-1.5 text-xs ring-1 ring-inset transition", view.policy === p
                  ? "bg-[var(--accent-soft)] font-medium text-[var(--accent)] ring-[var(--accent)]"
                  : "text-slate-400 ring-[var(--line)] hover:text-slate-200")}>
                {POLICY_TEXT[p].label}
              </button>
            ))}
          </div>
          <p className="mt-1.5 text-[11px] text-slate-500">{POLICY_TEXT[view.policy].hint}{view.consent ? " Allowed once for the next step." : ""}</p>
          {offer && view.policy === "ask" && !view.consent && offer.model === view.configured.model && (
            <div role="alert" className="mt-2 rounded-md bg-amber-500/[0.08] p-2.5 text-xs text-amber-100 ring-1 ring-inset ring-amber-400/25">
              <p><span className="font-medium">{failedStep ? `"${failedStep}" stopped` : "The last step stopped"}:</span> {offer.reason_text || offer.reason.replace(/_/g, " ")}.
                {" "}{offer.model} could take it. Its calls count against the limits above.</p>
              <Button size="sm" className="mt-2" disabled={busy} onClick={async () => {
                try { await api.allowFallbackOnce(projectId, offer.model); onChanged(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
              }}>Allow {offer.model} once</Button>
              <p className="mt-1.5 text-[11px] text-amber-200/70">Then run the step again from its screen. The permission covers exactly one operation.</p>
            </div>
          )}
          <details className="mt-1 text-[11px] text-slate-500">
            <summary className="cursor-pointer select-none hover:text-slate-300">When it is used, and when never</summary>
            <p className="mt-1 leading-relaxed">{view.note} Its calls count against the same limits above, its answers are validated against the same
              schemas, and Activity marks every call it made. Declared capabilities: {view.configured.structured ? "structured output" : "no structured output"},
              {" "}{view.configured.context_tokens.toLocaleString()} context tokens, {view.configured.max_output_tokens.toLocaleString()} output tokens.</p>
          </details>
        </>
      )}
      {error && <p role="alert" className="mt-1 text-xs text-rose-300">{error}</p>}
    </div>
  );
}
