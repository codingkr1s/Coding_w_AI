import { FlaskConical, Loader2, Microscope, XCircle } from "lucide-react";

import { agentMeta } from "../lib/agents";
import { api } from "../lib/api";
import { KIND_LABEL, STATUS_TEXT } from "../lib/changeflow";
import type { EvidenceResponse, ShowcaseResult } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { ViewHeader } from "./ViewHeader";
import { Badge, Card, cn, EmptyState, formatCost, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const NM = "Not measured";

export function EvidenceView({ state }: ViewProps) {
  const projectId = state.meta!.id;
  const { data, error } = useRemote(() => api.evidence(projectId), state.tick);
  if (error) return <EmptyState icon={<XCircle className="size-5" />} title="Could not load the evidence">{error}</EmptyState>;
  if (!data) return <div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>;
  const e = data;

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        code="C6 · C7"
        title="Evidence Lab"
        subtitle="What this project has actually demonstrated, from recorded runs only. Anything that never ran says “Not measured”."
        actions={<ModeBadge mode={e.llm.mode} />}
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Requirements verified" value={e.requirements.functional ? `${e.requirements.verified} / ${e.requirements.functional}` : NM} hint={`${e.requirements.with_tests} functional with tests`} />
        <Tile label="Tests" value={e.tests ? `${e.tests.counts.passed ?? 0} passed` : NM} hint={e.tests ? `${(e.tests.counts.failed ?? 0) + (e.tests.counts.error ?? 0)} failing · ${e.tests.runner}${e.tests.current ? "" : " · older code"}` : "never ran"} />
        <Tile label="Mutation score" value={e.mutation?.score != null ? `${Math.round(e.mutation.score * 100)} %` : NM} hint={e.mutation ? `${e.mutation.killed} of ${e.mutation.sampled} caught${e.mutation.current ? "" : " · older code"}` : "run it in Verification"} />
        <Tile label="Deployment" value={e.deploy ? (e.deploy.current ? "Validated" : e.deploy.verified ? "Validated (older code)" : "Not validated") : NM} hint={e.deploy ? `code v${e.deploy.code_version}` : "no deployment files"} />
        <Tile label="Architecture checks" value={e.fitness.total ? `${e.fitness.passed} / ${e.fitness.total}` : NM} hint={`${e.fitness.failed} failed`} />
        <Tile label="Structure drift" value={e.structure ? String(e.structure.differences) : NM} hint="design ↔ code differences" />
        <Tile label="Changes" value={String(e.changes.total)} hint={Object.entries(e.changes.by_status).map(([k, v]) => `${v} ${STATUS_TEXT[k as keyof typeof STATUS_TEXT]?.toLowerCase() ?? k}`).join(", ") || "none yet"} />
        <Tile label="Code" value={e.code.files != null ? `${e.code.source_files} source · ${e.code.test_files} test` : NM} hint={e.code.files != null ? `${e.code.files} files in total` : "not generated"} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <SectionTitle>AI usage (this project)</SectionTitle>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
            <dt className="text-slate-500">Requests</dt><dd className="text-slate-200">{e.llm.calls} ({e.llm.failed_calls} failed)</dd>
            <dt className="text-slate-500">Reused from cache</dt><dd className="text-slate-200">{e.llm.cached}</dd>
            <dt className="text-slate-500">Tokens in / out</dt><dd className="text-slate-200">{e.llm.input_tokens.toLocaleString()} / {e.llm.output_tokens.toLocaleString()}</dd>
            <dt className="text-slate-500">Cost</dt><dd className="text-slate-200">{e.llm.mode === "mock" ? "none (mock)" : formatCost(e.llm.usd)}{e.llm.usd_uncertain ? " (some prices unknown: lower bound)" : ""}</dd>
            <dt className="text-slate-500">Models</dt><dd className="break-all font-mono text-xs text-slate-300">{Object.entries(e.llm.models).map(([m, n]) => `${m} ×${n}`).join(", ") || "–"}</dd>
          </dl>
          {Object.keys(e.llm.by_agent).length > 0 && (
            <table className="mt-4 w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-slate-500"><tr><th className="py-1">Agent</th><th>Calls</th><th>Tokens</th><th>Cost</th></tr></thead>
              <tbody>
                {Object.entries(e.llm.by_agent).sort((a, b) => b[1].calls - a[1].calls).map(([agent, u]) => (
                  <tr key={agent} className="border-t border-[var(--line)]">
                    <td className={cn("py-1 font-medium", agentMeta(agent).label)}>{agentMeta(agent).short}</td>
                    <td className="text-slate-300">{u.calls}</td>
                    <td className="text-slate-300">{(u.input_tokens + u.output_tokens).toLocaleString()}</td>
                    <td className="text-slate-300">{e.llm.mode === "mock" ? "–" : formatCost(u.usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <Card className="p-5">
          <SectionTitle>Changes and their verification</SectionTitle>
          {e.changes.items.length === 0 ? <p className="text-sm text-slate-500">No change requested yet.</p> : (
            <ul className="space-y-2 text-sm">
              {e.changes.items.map((c) => (
                <li key={c.id} className="rounded-md bg-[var(--surface-2)] p-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-slate-500">{c.id}</span>
                    <Badge tone="slate">{KIND_LABEL[c.kind]}</Badge>
                    <Badge tone={c.status === "completed" ? "emerald" : c.status === "verification_failed" || c.status === "failed" ? "rose" : "slate"}>{STATUS_TEXT[c.status]}</Badge>
                    <span className="ml-auto text-[11px] text-slate-500">{c.llm_calls} AI call(s)</span>
                  </div>
                  <p className="mt-1 text-slate-300">{c.request}</p>
                  {c.verification && (
                    <p className="mt-1 text-xs text-slate-500">
                      {c.verification.tests_ran ? `${c.verification.passed} passed, ${c.verification.failed + c.verification.errors} failing` : "no tests ran"} · {c.verification.structural_differences} structural difference(s)
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
          {e.overrides.length > 0 && (
            <div className="mt-4">
              <div className="mb-1 text-xs font-medium text-slate-400">Approvals with an override reason</div>
              <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-400">{e.overrides.map((o, i) => <li key={i}>{String(o.summary)}</li>)}</ul>
            </div>
          )}
        </Card>
      </div>

      <Showcases items={e.showcases} />
    </div>
  );
}

function ModeBadge({ mode }: { mode: EvidenceResponse["llm"]["mode"] }) {
  const map = { none: ["slate", "No AI calls yet"], mock: ["amber", "Mock answers: proves mechanics, not model quality"], real: ["emerald", "Real model answers"], mixed: ["amber", "Mixed mock and real answers"] } as const;
  const [tone, text] = map[mode];
  return <Badge tone={tone}>{text}</Badge>;
}

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold", value === NM ? "text-slate-500" : "text-slate-100")}>{value}</div>
      <div className="mt-0.5 text-[11px] text-slate-500">{hint}</div>
    </Card>
  );
}

function Showcases({ items }: { items: ShowcaseResult[] }) {
  return (
    <Card className="mt-5 p-5">
      <SectionTitle>
        <span className="inline-flex items-center gap-1.5"><Microscope className="size-3.5" /> Showcase runs (showcases/results)</span>
      </SectionTitle>
      {items.length === 0 ? (
        <p className="text-sm text-slate-500">No recorded showcase run. Run one with <code className="font-mono">python scripts/run_showcase.py showcases/01-task-manager.json</code>.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-slate-500">
              <tr>{["Scenario", "Mode", "Tests", "Deployment", "Change", "AI calls", "Cost", "Time"].map((h) => <th key={h} className="px-2 py-2 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {items.map((s) => (
                <tr key={s.file} className="border-t border-[var(--line)] align-top">
                  <td className="px-2 py-2"><div className="text-slate-200">{s.scenario}</div><div className="text-xs text-slate-500">{s.level}{s.date ? ` · ${s.date}` : ""}</div></td>
                  <td className="px-2 py-2"><Badge tone={s.mode === "real" ? "emerald" : "amber"}>{s.mode}</Badge></td>
                  <td className="px-2 py-2 text-slate-300">{s.tests ? `${s.tests.counts?.passed ?? 0} passed${s.tests.ok ? "" : ", not green"}` : NM}</td>
                  <td className="px-2 py-2 text-slate-300">{s.deployment_verified == null ? NM : s.deployment_verified ? "validated" : "not validated"}</td>
                  <td className="px-2 py-2 text-slate-300">{s.change?.status ?? (s.final_phases ? "legacy flow" : NM)}</td>
                  <td className="px-2 py-2 text-slate-300">{s.llm?.calls ?? NM}</td>
                  <td className="px-2 py-2 text-slate-300">{s.llm?.cost_usd != null ? formatCost(s.llm.cost_usd) : s.mode === "mock" ? "none" : NM}</td>
                  <td className="px-2 py-2 text-slate-300">{s.total_seconds != null ? `${Math.round(s.total_seconds)} s` : NM}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 flex items-start gap-1.5 text-[11px] text-slate-500"><FlaskConical className="mt-0.5 size-3 shrink-0" /> Mock runs use canned answers for every idea; they prove that the pipeline works, never the quality of a real model.</p>
        </div>
      )}
    </Card>
  );
}
