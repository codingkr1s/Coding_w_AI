import { AlertTriangle, Bug, CheckCircle2, ChevronDown, ChevronRight, CircleDashed, FlaskConical, Loader2, ShieldCheck, XCircle } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import type { FitnessCheck, MutationResult, RequirementRow, VerificationResponse } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { StatusPill } from "./StatusPill";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, SectionTitle, timeAgo } from "./ui";
import type { ViewProps } from "./Workspace";

export function VerificationView({ state, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const { data, error } = useRemote(() => api.verification(projectId), state.tick);
  const [limit, setLimit] = useState(10);
  const [runError, setRunError] = useState<string | null>(null);

  if (error) return <EmptyState icon={<XCircle className="size-5" />} title="Could not load the verification">{error}</EmptyState>;
  if (!data) return <div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>;

  const mutationBlocked = !data.tests ? "Run the tests first." : !data.tests.ok ? "The tests must be green first." : !data.tests.current ? "Re-run the tests on the current code first." : null;

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        code="P5 · C7"
        title="Verification"
        subtitle="Does the software do what the requirements say? Every figure comes from a recorded run. Structural checks and behavioural evidence are kept apart."
        actions={
          <>
            <Button onClick={() => goto("tests")}><FlaskConical className="size-4" /> Tests</Button>
            <Button onClick={() => { try { sessionStorage.setItem("wingman-new-change", "bug"); } catch { /* ignore */ } goto("changes"); }}>
              <Bug className="size-4" /> Report a bug
            </Button>
          </>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Requirements verified" value={`${data.requirements.filter((r) => r.type === "functional" && r.status === "verified").length} / ${data.requirements.filter((r) => r.type === "functional").length}`}
          hint={`functional, linked tests passed on the current code${data.requirements.some((r) => r.type !== "functional" && r.status === "verified") ? `; plus ${data.requirements.filter((r) => r.type !== "functional" && r.status === "verified").length} non-functional with passing tests` : ""}`} tone={(data.summary.failing ?? 0) > 0 ? "rose" : "slate"} />
        <Tile label="Latest test run" value={data.tests ? `${data.tests.counts.passed ?? 0} passed · ${(data.tests.counts.failed ?? 0) + (data.tests.counts.error ?? 0)} failing` : "Not measured"}
          hint={data.tests ? `${data.tests.runner}, code v${data.tests.code_version}${data.tests.current ? "" : " (older than the code)"}` : "the tests never ran"} tone={data.tests && !data.tests.ok ? "rose" : "slate"} />
        <Tile label="Mutation score" value={data.mutation?.score != null ? `${Math.round(data.mutation.score * 100)} %` : "Not measured"}
          hint={data.mutation ? `${data.mutation.killed} of ${data.mutation.mutants.length} injected defects caught${data.mutation.current ? "" : " (older code)"}` : "run it below"} tone="slate" />
        <Tile label="Architecture checks" value={`${data.fitness.filter((c) => c.status === "passed").length} / ${data.fitness.length} passed`}
          hint={`${data.fitness.filter((c) => c.status === "failed").length} failed, ${data.fitness.filter((c) => c.status === "not_run").length} not run`} tone={data.fitness.some((c) => c.status === "failed") ? "rose" : "slate"} />
      </div>

      {data.risks.length > 0 && (
        <Banner tone="amber" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" />}>
          <div className="font-medium">Open verification risks</div>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{data.risks.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </Banner>
      )}

      <RequirementTable rows={data.requirements} />

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <SectionTitle>Architecture fitness (deterministic)</SectionTitle>
          <ul className="space-y-2">{data.fitness.map((c) => <FitnessRow key={c.id} check={c} />)}</ul>
        </Card>
        <Card className="p-5">
          <SectionTitle
            action={
              <div className="flex items-center gap-2">
                <label className="text-xs text-slate-400">
                  Mutants{" "}
                  <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className="rounded bg-[var(--surface-2)] px-1 py-0.5 text-xs ring-1 ring-[var(--line)]">
                    {[5, 10, 20].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </label>
                <Button size="sm" disabled={!!mutationBlocked || state.busy} title={mutationBlocked ?? "Inject small defects and check that the tests catch them (no AI)"}
                  onClick={() => api.runMutation(projectId, limit).then(() => setRunError(null)).catch((e: Error) => setRunError(e.message))}>
                  Run mutation testing
                </Button>
              </div>
            }
          >
            Test strength (mutation testing)
          </SectionTitle>
          {mutationBlocked && <p className="mb-2 text-xs text-slate-500">{mutationBlocked}</p>}
          {runError && <p className="mb-2 text-sm text-rose-300">{runError}</p>}
          <Mutation result={data.mutation} />
        </Card>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <SectionTitle>Structure: design ↔ code</SectionTitle>
          {data.structure ? (
            <p className="text-sm text-slate-300">
              <b>{data.structure.differences}</b> structural difference(s), {data.structure.edited_files.length} hand-edited file(s). Last scan {timeAgo(data.structure.scanned_at)}.
              <span className="mt-1 block text-xs text-slate-500">Names and signatures only. Passing tests are the evidence for behaviour.</span>
            </p>
          ) : <p className="text-sm text-slate-500">Not measured: no code yet.</p>}
        </Card>
        <Card className="p-5">
          <SectionTitle>Deployment</SectionTitle>
          {data.deploy ? (
            <p className="text-sm text-slate-300">
              {data.deploy.current ? "Validated for the current code: the container was built, started and answered." :
                data.deploy.verified ? `Validated for code v${data.deploy.code_version}; the code is now v${data.code_version}. Validate again.` :
                  "Deployment files exist, but no container run succeeded yet."}
            </p>
          ) : <p className="text-sm text-slate-500">Not measured: no deployment files yet.</p>}
        </Card>
      </div>
      <p className="mt-5 text-xs text-slate-500">{data.legend}</p>
    </div>
  );
}

function Tile({ label, value, hint, tone }: { label: string; value: string; hint: string; tone: "rose" | "slate" }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold", tone === "rose" ? "text-rose-300" : "text-slate-100")}>{value}</div>
      <div className="mt-0.5 text-[11px] text-slate-500">{hint}</div>
    </Card>
  );
}

function RequirementTable({ rows }: { rows: RequirementRow[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!rows.length) return <Card className="p-5 text-sm text-slate-500">No requirements yet.</Card>;
  return (
    <Card className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-left text-sm">
        <caption className="px-4 pt-4 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">Requirement-level evidence</caption>
        <thead>
          <tr className="border-b border-[var(--line)] text-[11px] uppercase tracking-wider text-slate-500">
            {["Requirement", "Criteria", "Linked tests", "Latest result", "Status"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-semibold">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <FragmentRow key={r.id} row={r} open={open === r.id} toggle={() => setOpen(open === r.id ? null : r.id)} />
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function FragmentRow({ row, open, toggle }: { row: RequirementRow; open: boolean; toggle: () => void }) {
  return (
    <>
      <tr className="border-t border-[var(--line)] align-top">
        <th scope="row" className="px-4 py-2.5 text-left font-normal">
          <button onClick={toggle} aria-expanded={open} className="flex items-start gap-1.5 text-left">
            {open ? <ChevronDown className="mt-0.5 size-3.5 shrink-0 text-slate-500" /> : <ChevronRight className="mt-0.5 size-3.5 shrink-0 text-slate-500" />}
            <span><span className="font-mono text-xs text-slate-400">{row.id}</span> <span className="text-slate-200">{row.title}</span>
              {row.type !== "functional" && <Badge tone="slate" className="ml-1.5">non-functional</Badge>}</span>
          </button>
        </th>
        <td className="px-4 py-2.5 text-slate-400">{row.criteria.length}</td>
        <td className="px-4 py-2.5 text-slate-400">{row.tests.length}{row.thin && <span className="ml-1.5 text-xs text-amber-300" title="Fewer tests than acceptance criteria">thin</span>}</td>
        <td className="px-4 py-2.5 text-slate-400">{row.results.length ? `${row.passed} passed${row.failed ? `, ${row.failed} failed` : ""}` : "–"}</td>
        <td className="px-4 py-2.5"><StatusPill status={row.status} /></td>
      </tr>
      {open && (
        <tr className="bg-[var(--surface-2)]">
          <td colSpan={5} className="px-6 py-3 text-xs">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <div className="mb-1 font-semibold uppercase tracking-wider text-slate-500">Acceptance criteria</div>
                <ul className="list-disc space-y-0.5 pl-4 text-slate-300">{row.criteria.map((c, i) => <li key={i}>{c}</li>)}</ul>
              </div>
              <div>
                <div className="mb-1 font-semibold uppercase tracking-wider text-slate-500">Tests and results</div>
                {row.tests.length === 0 ? <p className="text-slate-500">No test is tagged with {row.id}.</p> : (
                  <ul className="space-y-1">
                    {row.tests.map((t) => {
                      const result = row.results.find((r) => r.id === t || r.id.startsWith(`${t}[`));
                      return (
                        <li key={t} className="flex items-start gap-1.5 font-mono text-slate-300">
                          {result?.outcome === "passed" ? <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-500" aria-label="passed" /> : result ? <XCircle className="mt-0.5 size-3.5 shrink-0 text-rose-500" aria-label={result.outcome} /> : <CircleDashed className="mt-0.5 size-3.5 shrink-0 text-slate-500" aria-label="not run" />}
                          <span className="break-all">{t}</span>
                        </li>
                      );
                    })}
                  </ul>
                )}
                <p className="mt-2 text-slate-500">A linked, passing test is evidence for the scenarios it exercises, not proof of the whole requirement.</p>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

function FitnessRow({ check }: { check: FitnessCheck }) {
  const Icon = check.status === "passed" ? CheckCircle2 : check.status === "failed" ? XCircle : check.status === "warning" ? AlertTriangle : CircleDashed;
  return (
    <li className="text-sm">
      <div className="flex items-start gap-2">
        <Icon className={cn("mt-0.5 size-4 shrink-0", check.status === "passed" ? "text-emerald-500" : check.status === "failed" ? "text-rose-500" : check.status === "warning" ? "text-amber-500" : "text-slate-500")} aria-label={check.status} />
        <div className="min-w-0">
          <span className="text-slate-200">{check.title}</span> <span className="text-xs text-slate-500">· {check.detail}</span>
          {check.items.length > 0 && <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-slate-400">{check.items.slice(0, 5).map((i, n) => <li key={n} className="break-all">{i}</li>)}</ul>}
        </div>
      </div>
    </li>
  );
}

function Mutation({ result }: { result: MutationResult | null }) {
  if (!result) return <p className="text-sm text-slate-500">Not measured yet. Mutation testing injects small defects (a validation removed, a comparison flipped, …) into a copy of the code and checks that the tests notice. No AI is used.</p>;
  if (result.error) return <p className="text-sm text-rose-300">Could not run: {result.error}</p>;
  return (
    <div>
      <p className="text-sm text-slate-300">
        <b>{result.killed}</b> of {result.mutants.length} sampled defects caught, <b>{result.survived}</b> survived ({result.candidates} sites found; {result.runner}; {timeAgo(result.ran_at)}).
        {!result.current && <span className="ml-1 text-amber-300">From an older code version.</span>}
      </p>
      <ul className="mt-3 max-h-72 space-y-1.5 overflow-y-auto text-xs">
        {result.mutants.map((m) => (
          <li key={m.id} className="rounded-md bg-[var(--surface-2)] p-2">
            <div className="flex items-center gap-2">
              <Badge tone={m.outcome === "survived" ? "rose" : m.outcome === "error" ? "slate" : "emerald"}>{m.outcome === "timeout" ? "caught (timeout)" : m.outcome === "killed" ? "caught" : m.outcome}</Badge>
              <span className="font-mono text-slate-400">{m.file}:{m.line}</span>
              <span className="text-slate-500">{m.operator}</span>
            </div>
            <div className="mt-1 font-mono text-slate-300"><span className="text-rose-300 line-through">{m.original}</span> → <span className="text-emerald-300">{m.mutated}</span></div>
            {m.outcome === "killed" && m.requirement_ids.length > 0 && <div className="mt-0.5 text-slate-500">caught by tests for {m.requirement_ids.join(", ")}</div>}
            {m.detail && <div className="mt-0.5 text-slate-500">{m.detail}</div>}
          </li>
        ))}
      </ul>
      <p className="mt-2 flex items-start gap-1.5 text-[11px] text-slate-500"><ShieldCheck className="mt-0.5 size-3 shrink-0" /> {result.note}</p>
    </div>
  );
}

export type { VerificationResponse };
