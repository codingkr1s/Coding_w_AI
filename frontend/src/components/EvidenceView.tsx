import { ChevronDown, ChevronRight, FlaskConical, Globe2, Loader2, Microscope, XCircle } from "lucide-react";
import { useState } from "react";

import { agentMeta } from "../lib/agents";
import { api } from "../lib/api";
import { KIND_LABEL, STATUS_TEXT } from "../lib/changeflow";
import type { EvidenceResponse, FitnessCheck, ShowcaseResult } from "../lib/types";
import type { EvidenceCurrency } from "../lib/types-evidence";
import { useRemote } from "../lib/useRemote";
import { ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, formatCost, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const NM = "Not measured";

/** "test run on code v8 (now v9): reused" — the version a metric comes from, and whether it is still valid. */
export function versionNote(c: EvidenceCurrency | null | undefined, fallback: string): string {
  if (!c) return fallback;
  if (c.state === "current") return `code v${c.current_version} (current)`;
  if (c.state === "equivalent") return `code v${c.evidence_version}, still valid for v${c.current_version}`;
  if (c.state === "stale") return `code v${c.evidence_version}; now v${c.current_version}: stale`;
  return fallback;
}

export function EvidenceView({ state, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const { data, error } = useRemote(() => api.evidence(projectId), state.tick);
  const [checksOpen, setChecksOpen] = useState(false);
  if (error) return <EmptyState icon={<XCircle className="size-5" />} title="Could not load the evidence">{error}</EmptyState>;
  if (!data) return <div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>;
  const e = data;
  const r = e.requirements;
  const testCurrency = e.tests?.currency;
  const failingChecks = (e.fitness.checks ?? []).filter((c) => c.status !== "passed");

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        title="Evidence Lab"
        subtitle={`What ${e.project.name} has actually demonstrated, from its own recorded runs only. Anything that never ran says “Not measured”.`}
        actions={<ModeBadge mode={e.llm.mode} />}
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Functional requirements verified" onOpen={() => goto("verify")}
          value={r.functional ? `${r.verified} / ${r.functional}` : NM}
          hint={`${r.with_tests} of ${r.functional} have linked tests${r.verified_all != null && r.non_functional ? ` · all ${r.total} incl. ${r.non_functional} non-functional: ${r.verified_all} verified` : ""}`}
          definition="Verified = every linked test ran on code the run is still valid for, and passed. Denominator: functional requirements; the Blueprint counts all requirements." />
        <Tile label="Acceptance criteria with passing tests" onOpen={() => goto("verify")}
          value={r.criteria ? `${r.criteria_with_passing_evidence ?? 0} / ${r.criteria}` : NM}
          hint={criteriaHint(r.criteria_by_status)}
          definition="A criterion counts only when a test is mapped to it (marker or wording) and that test passed. A requirement-level link is not enough." />
        <Tile label="Tests" onOpen={() => goto("tests")}
          value={e.tests ? `${e.tests.counts.passed ?? 0} passed` : NM}
          hint={e.tests ? `${(e.tests.counts.failed ?? 0) + (e.tests.counts.error ?? 0)} not passing · ${versionNote(testCurrency, e.tests.current ? "current code" : "older code")}` : "never ran"}
          tone={testCurrency?.state === "stale" ? "stale" : undefined}
          definition={testCurrency?.reason ?? "The latest recorded test run."} />
        <Tile label="Mutation score" onOpen={() => goto("verify")}
          value={e.mutation?.score != null ? `${Math.round(e.mutation.score * 100)} %` : NM}
          hint={e.mutation ? `${e.mutation.killed} of ${e.mutation.evaluated ?? e.mutation.killed + e.mutation.survived} evaluated mutants killed${e.mutation.unresolved ? ` · ${e.mutation.unresolved} unresolved` : ""} · sample of ${e.mutation.sampled} · ${versionNote(e.mutation.currency, e.mutation.current ? "current code" : "older code")}` : "run it in Verification"}
          tone={e.mutation && !e.mutation.current ? "stale" : undefined}
          definition="Test strength on a bounded sample of injected defects. Not coverage, and not proof of correctness." />
        <Tile label="Deployment" onOpen={() => goto("deploy")}
          value={!e.deploy ? NM : e.deploy.current ? "Verified" : e.deploy.outcome ? (e.deploy.outcome.ok ? "Verified (older code)" : "Failed") : "Not verified"}
          hint={!e.deploy ? "no deployment files" : `${e.deploy.outcome?.text ?? "not built yet"} · checked on code v${e.deploy.code_version}`}
          tone={e.deploy && e.deploy.outcome && !e.deploy.outcome.ok ? "bad" : undefined}
          definition="Verified = the image built from the current code, the container started and its smoke check answered." />
        <Tile label="Architecture checks" onOpen={() => setChecksOpen(true)}
          value={e.fitness.total ? `${e.fitness.passed} / ${e.fitness.total} passed` : NM}
          hint={e.fitness.total ? [e.fitness.failed && `${e.fitness.failed} failed`, e.fitness.warnings && `${e.fitness.warnings} warning(s)`, e.fitness.not_run && `${e.fitness.not_run} not run`].filter(Boolean).join(" · ") || "all passed" : "no code yet"}
          tone={e.fitness.failed ? "bad" : undefined}
          definition="Deterministic rules on the code (parse, classes, layers, imports, entry point, deployment). Structural drift is one of them, counted separately below." />
        <Tile label="Structural drift" onOpen={() => goto("maintenance")}
          value={e.structure ? String(e.structure.differences) : NM}
          hint="design ↔ code differences (names, signatures)"
          definition="AST comparison of the design and the code. Zero drift says nothing about behaviour inside methods." />
        <Tile label="Changes" onOpen={() => goto("changes")}
          value={String(e.changes.total)}
          hint={Object.entries(e.changes.by_status).map(([k, v]) => `${v} ${STATUS_TEXT[k as keyof typeof STATUS_TEXT]?.toLowerCase() ?? k}`).join(", ") || "none yet"}
          definition="Change requests handled in Change Studio, with their own verification." />
      </div>

      <Card className="mt-5 p-5">
        <SectionTitle action={<Button size="sm" variant="ghost" aria-expanded={checksOpen} onClick={() => setChecksOpen(!checksOpen)}>{checksOpen ? "Hide" : "Show all"} checks</Button>}>
          Architecture checks{e.fitness.code_version ? ` · code v${e.fitness.code_version}` : ""}
        </SectionTitle>
        {(e.fitness.checks ?? []).length === 0 ? <p className="text-sm text-slate-500">{NM}: no code yet.</p> : (
          <ul className="space-y-1.5">
            {(checksOpen ? e.fitness.checks ?? [] : failingChecks).map((c) => <CheckRow key={c.id} check={c} goto={goto} />)}
            {!checksOpen && failingChecks.length === 0 && <li className="text-sm text-slate-400">All {e.fitness.total} checks passed.</li>}
          </ul>
        )}
      </Card>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <SectionTitle>AI usage (this project)</SectionTitle>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
            <dt className="text-slate-500">Requests</dt><dd className="text-slate-200">{e.llm.calls} ({e.llm.failed_calls} failed)</dd>
            <dt className="text-slate-500">Answered from cache</dt><dd className="text-slate-200">{e.llm.cached}</dd>
            <dt className="text-slate-500">Tokens in / out</dt><dd className="text-slate-200">{e.llm.input_tokens.toLocaleString()} / {e.llm.output_tokens.toLocaleString()}</dd>
            <dt className="text-slate-500">Project spend</dt><dd className="text-slate-200">{e.llm.mode === "mock" ? "none (mock)" : formatCost(e.llm.usd)}{e.llm.usd_uncertain ? " (some prices unknown: lower bound)" : ""}</dd>
            <dt className="text-slate-500">Models</dt><dd className="break-all font-mono text-xs text-slate-300">{Object.entries(e.llm.models).map(([m, n]) => `${m} ×${n}`).join(", ") || "–"}</dd>
          </dl>
          <p className="mt-2 text-[11px] text-slate-500">Spend of this project as reported per request. The API key's daily usage (all projects) is under <button className="text-[var(--accent)] hover:underline" onClick={() => goto("activity")}>Activity &amp; budget</button>.</p>
          {Object.keys(e.llm.by_agent).length > 0 && (
            <table className="mt-4 w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wider text-slate-500"><tr><th className="py-1">Agent</th><th>Requests</th><th>Tokens</th><th>Spend</th></tr></thead>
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
                <li key={c.id}>
                  <button onClick={() => goto("changes")} className="block w-full rounded-md bg-[var(--surface-2)] p-2.5 text-left hover:ring-1 hover:ring-[var(--line-strong)]">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs text-slate-500">{c.id}</span>
                      <Badge tone="slate">{KIND_LABEL[c.kind]}</Badge>
                      <Badge tone={c.status === "completed" ? "emerald" : c.status === "verification_failed" || c.status === "failed" ? "rose" : "slate"}>{STATUS_TEXT[c.status]}</Badge>
                      <span className="ml-auto text-[11px] text-slate-500">{c.llm_calls} AI request(s)</span>
                    </span>
                    <span className="mt-1 block text-slate-300">{c.request}</span>
                    {c.verification && (
                      <span className="mt-1 block text-xs text-slate-500">
                        {c.verification.tests_ran ? `${c.verification.passed} passed, ${c.verification.failed + c.verification.errors} not passing after the change` : "no tests ran after the change"} · {c.verification.structural_differences} structural difference(s)
                      </span>
                    )}
                  </button>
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

      <GlobalShowcases />
    </div>
  );
}

function criteriaHint(by: Record<string, number> | undefined): string {
  if (!by) return "";
  const order: [string, string][] = [["failed", "failing"], ["stale", "stale"], ["not_run", "not run"], ["no_test", "no mapped test"]];
  return order.filter(([k]) => by[k]).map(([k, label]) => `${by[k]} ${label}`).join(" · ") || "all mapped and passing";
}

function CheckRow({ check, goto }: { check: FitnessCheck; goto: (view: string) => void }) {
  const [open, setOpen] = useState(check.status === "failed");
  const tone = check.status === "passed" ? "emerald" : check.status === "failed" ? "rose" : check.status === "warning" ? "amber" : "slate";
  return (
    <li className="rounded-lg ring-1 ring-inset ring-[var(--line)]">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm">
        {open ? <ChevronDown className="size-3.5 shrink-0 text-slate-500" /> : <ChevronRight className="size-3.5 shrink-0 text-slate-500" />}
        <span className="font-mono text-xs text-slate-500">{check.id}</span>
        <span className="min-w-0 flex-1 truncate text-slate-200">{check.title}</span>
        <Badge tone={tone}>{check.status === "not_run" ? "not run" : check.status}</Badge>
      </button>
      {open && (
        <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 border-t border-[var(--line)] px-3 py-2 text-xs">
          {check.expected && <><dt className="text-slate-500">Expected</dt><dd className="text-slate-300">{check.expected}</dd></>}
          <dt className="text-slate-500">Actual</dt><dd className="text-slate-300">{check.detail || check.status}</dd>
          {check.items.length > 0 && <><dt className="text-slate-500">Problems</dt><dd><ul className="list-disc space-y-0.5 pl-4 font-mono text-[11px] text-slate-400">{check.items.map((i) => <li key={i}>{i}</li>)}</ul></dd></>}
          {check.basis && <><dt className="text-slate-500">Computed from</dt><dd className="text-slate-400">{check.basis}</dd></>}
          {check.action && <><dt className="text-slate-500">Next</dt><dd className="text-slate-300">{check.action}{check.screen && <button className="ml-2 text-[var(--accent)] hover:underline" onClick={() => goto(check.screen!)}>Open</button>}</dd></>}
        </dl>
      )}
    </li>
  );
}

function ModeBadge({ mode }: { mode: EvidenceResponse["llm"]["mode"] }) {
  const map = { none: ["slate", "No AI calls yet"], mock: ["amber", "Mock answers: proves mechanics, not model quality"], real: ["emerald", "Real model answers"], mixed: ["amber", "Mixed mock and real answers"] } as const;
  const [tone, text] = map[mode];
  return <Badge tone={tone}>{text}</Badge>;
}

function Tile({ label, value, hint, definition, onOpen, tone }: { label: string; value: string; hint: string; definition: string; onOpen: () => void; tone?: "stale" | "bad" }) {
  return (
    <button onClick={onOpen} title={definition} className="group block text-left">
      <Card className="h-full p-4 transition group-hover:ring-[var(--line-strong)]">
        <div className="text-xs text-slate-500">{label}</div>
        <div className={cn("mt-1 text-lg font-semibold", value === NM ? "text-slate-500" : tone === "bad" ? "text-rose-300" : tone === "stale" ? "text-amber-300" : "text-slate-100")}>{value}</div>
        <div className="mt-0.5 text-[11px] text-slate-500">{hint}</div>
        <div className="mt-1.5 text-[11px] leading-snug text-slate-500">{definition}</div>
      </Card>
    </button>
  );
}

/** Recorded showcase runs of the demo projects: a global context, loaded only on request, never mixed into this project's numbers. */
function GlobalShowcases() {
  const [open, setOpen] = useState(false);
  const { data } = useRemote(() => (open ? api.showcases() : Promise.resolve(null)), open ? 1 : 0, open);
  return (
    <Card className="mt-5 p-5">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-2 text-left">
        {open ? <ChevronDown className="size-3.5 text-slate-500" /> : <ChevronRight className="size-3.5 text-slate-500" />}
        <Globe2 className="size-3.5 text-slate-500" aria-hidden />
        <span className="text-sm font-medium text-slate-300">Wingman showcase runs</span>
        <span className="text-xs text-slate-500">· other demo projects, not evidence for this project</span>
      </button>
      {open && (data == null ? <Loader2 className="mt-3 size-4 animate-spin text-slate-500" /> : <Showcases items={data} />)}
    </Card>
  );
}

function Showcases({ items }: { items: ShowcaseResult[] }) {
  if (items.length === 0) return <p className="mt-3 text-sm text-slate-500">No recorded showcase run. Run one with <code className="font-mono">python scripts/run_showcase.py showcases/01-task-manager.json</code>.</p>;
  return (
    <div className="mt-3 overflow-x-auto">
      <div className="mb-2 flex items-center gap-1.5 text-xs text-slate-500"><Microscope className="size-3.5" /> showcases/results</div>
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
  );
}
