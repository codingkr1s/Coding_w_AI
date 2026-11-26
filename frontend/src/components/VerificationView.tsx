import { AlertTriangle, ArrowUpRight, Bug, CheckCircle2, ChevronDown, ChevronRight, CircleDashed, FlaskConical, Loader2, ShieldCheck, Wand2, XCircle } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import type { CriterionCoverage, FitnessCheck, MutationResult, RequirementRow, VerificationResponse } from "../lib/types";
import { headline, properties, type PropertyState } from "../lib/verdict";
import { formatScore, mutantStatus, mutationCounts, mutationHeadline, sampleCaveat } from "../lib/mutation";
import { useRemote } from "../lib/useRemote";
import { StatusPill } from "./StatusPill";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, FIELD, SectionTitle, timeAgo } from "./ui";
import type { ViewProps } from "./Workspace";

export function VerificationView({ state, goto, onSelect }: ViewProps) {
  const projectId = state.meta!.id;
  const { data, error } = useRemote(() => api.verification(projectId), state.tick);
  const [limit, setLimit] = useState(10);
  const [runError, setRunError] = useState<string | null>(null);
  const [tab, setTab] = useState<"summary" | "requirements" | "strength" | "architecture">("summary");

  if (error) return <EmptyState icon={<XCircle className="size-5" />} title="Could not load the verification">{error}</EmptyState>;
  if (!data) return <div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>;

  const mutationBlocked = !data.tests ? "Run the tests first." : !data.tests.ok ? "The tests must be green first." : !data.tests.current ? "Re-run the tests on the current code first." : null;

  const tabs = [
    ["summary", "Summary"],
    ["requirements", `Requirements (${data.requirements.length})`],
    ["strength", "Test strength"],
    ["architecture", "Architecture & deployment"],
  ] as const;

  return (
    <div className="mx-auto max-w-5xl px-6 py-6">
      <ViewHeader
        title="Verification"
        subtitle="Does the software do what its requirements say? Every figure comes from a recorded run; what never ran says so."
        actions={
          <>
            <Button variant="ghost" onClick={() => goto("tests")}><FlaskConical className="size-4" aria-hidden /> Tests</Button>
            <Button variant="ghost" onClick={() => { try { sessionStorage.setItem("wingman-new-change", "bug"); } catch { /* ignore */ } goto("changes"); }}>
              <Bug className="size-4" aria-hidden /> Report a bug
            </Button>
          </>
        }
      />

      <WhatIsVerified data={data} />

      <div role="tablist" aria-label="Verification details" className="mb-4 flex flex-wrap gap-1 border-b border-[var(--line)]">
        {tabs.map(([id, label]) => (
          <button key={id} role="tab" id={`vtab-${id}`} aria-selected={tab === id} aria-controls={`vpanel-${id}`} onClick={() => setTab(id)}
            className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium", tab === id ? "border-[var(--accent)] text-slate-100" : "border-transparent text-slate-400 hover:text-slate-200")}>
            {label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`vpanel-${tab}`} aria-labelledby={`vtab-${tab}`}>
        {tab === "summary" && (
          <>
            <TestQualityCard data={data} projectId={projectId} busy={state.busy} goto={goto} onSelect={onSelect} />
            {data.risks.length > 0 && (
              <Banner tone="amber" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />}>
                <div className="font-medium">Open verification risks</div>
                <ul className="mt-1 list-disc space-y-0.5 pl-5">{data.risks.map((r, i) => <li key={i}>{r}</li>)}</ul>
              </Banner>
            )}
          </>
        )}
        {tab === "requirements" && <RequirementTable rows={data.requirements} criteria={data.quality.criteria} />}
        {tab === "strength" && (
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
            {runError && <p className="mb-2 text-sm tone-danger">{runError}</p>}
            <Mutation result={data.mutation} projectId={projectId} busy={state.busy} goto={goto} />
          </Card>
        )}
        {tab === "architecture" && (
          <div className="grid gap-5 lg:grid-cols-2">
            <Card className="p-5 lg:col-span-2">
              <SectionTitle>Architecture fitness (deterministic)</SectionTitle>
              <ul className="space-y-2">{data.fitness.map((c) => <FitnessRow key={c.id} check={c} />)}</ul>
            </Card>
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
        )}
      </div>
      <p className="mt-5 text-xs text-slate-500">{data.legend}</p>
    </div>
  );
}

function RequirementTable({ rows, criteria }: { rows: RequirementRow[]; criteria: CriterionCoverage[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!rows.length) return <Card className="p-5 text-sm text-slate-500">No requirements yet.</Card>;
  return (
    <Card className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-left text-sm">
        <caption className="px-4 pt-4 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">Requirement-level evidence</caption>
        <thead>
          <tr className="border-b border-[var(--line)] text-[11px] uppercase tracking-wider text-slate-500">
            {["Requirement", "Criteria checked", "Linked tests", "Latest result", "Status"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-semibold">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <FragmentRow key={r.id} row={r} criteria={criteria.filter((c) => c.requirement_id === r.id)} open={open === r.id} toggle={() => setOpen(open === r.id ? null : r.id)} />
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function FragmentRow({ row, criteria, open, toggle }: { row: RequirementRow; criteria: CriterionCoverage[]; open: boolean; toggle: () => void }) {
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
        <td className="px-4 py-2.5 text-slate-400">{criteria.filter((c) => c.status === "passed").length} / {row.criteria.length} <span className="text-xs text-slate-500">with a passing test</span></td>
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
                <ol className="space-y-1.5 text-slate-300">
                  {row.criteria.map((text, i) => {
                    const c = criteria.find((x) => x.index === i + 1);
                    return (
                      <li key={i} className="flex items-start gap-2">
                        <CriterionStatus c={c} />
                        <span><span className="text-slate-500">{i + 1}.</span> {text}
                          {c && c.tests.length > 0 && <span className="block text-[11px] text-slate-500">{c.mapping === "inferred" ? "matched by wording (no marker): " : ""}{c.tests.map((t) => t.split("::").pop()).join(", ")}</span>}
                        </span>
                      </li>
                    );
                  })}
                </ol>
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

function Mutation({ result, projectId, busy, goto }: { result: MutationResult | null; projectId: string; busy: boolean; goto: (view: string) => void }) {
  if (!result) return <p className="text-sm text-slate-500">Not measured yet. Mutation testing injects small defects (a validation removed, a comparison flipped, …) into a copy of the code and checks that the tests notice. No AI is used.</p>;
  if (result.error) return <p className="text-sm text-rose-300">Could not run: {result.error}</p>;
  const c = mutationCounts(result);
  const stats: [string, number | string, string][] = [
    ["Killed by tests", c.killed, "A test that ran failed with the defect in place"],
    ["Survived", c.survived, "All tests passed with the defect in place" + (c.equivalent ? ` (${c.equivalent} more reviewed as equivalent)` : "")],
    ["Timeouts", c.timeouts, "Exceeded the time limit; detection not confirmed"],
    ["Execution errors", c.errors, "Docker, runner or test collection failed"],
    ["Inconclusive", c.inconclusive, "Too little evidence to classify"],
    ["Sampled / sites", `${c.sampled} / ${c.candidates}`, "Mutants sampled out of all mutation sites found"],
  ];
  return (
    <div>
      <div className="flex flex-wrap items-stretch gap-3">
        <div className="min-w-[9rem] rounded-lg bg-[var(--surface-2)] px-3 py-2 ring-1 ring-[var(--line)]" data-testid="mutation-score">
          <div className="text-[11px] uppercase tracking-wide text-slate-500">Mutation score</div>
          <div className="text-2xl font-semibold text-slate-100">{formatScore(c)}</div>
          <div className="text-[11px] text-slate-500" title={result.formula ?? "killed / (killed + survived)"}>
            {c.killed} killed / {c.evaluated} evaluated
          </div>
        </div>
        <dl className="grid flex-1 grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3" data-testid="mutation-counts">
          {stats.map(([label, value, title]) => (
            <div key={label} title={title} className="flex items-baseline justify-between gap-2 border-b border-[var(--line)] py-0.5">
              <dt className="text-slate-400">{label}</dt>
              <dd className={cn("font-mono", typeof value === "number" && value > 0 && label !== "Killed by tests" ? "text-amber-200" : "text-slate-200")}>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <p className="mt-3 text-sm text-slate-300" data-testid="mutation-headline">
        {mutationHeadline(c)} <span className="text-slate-500">({result.runner}; {timeAgo(result.ran_at)}; {c.attempted} attempted{c.invalid ? `, ${c.invalid} not executable` : ""}).</span>
        {!result.current && <span className="ml-1 text-amber-300">From an older code version.</span>}
      </p>
      {!c.complete && (
        <p className="mt-1 text-xs tone-warning" role="status">
          This run did not finish{c.interrupted ? ` (${c.interrupted})` : ""}; the figures cover only the mutants that have a result.
        </p>
      )}
      <p className="mt-1 text-xs text-slate-500">
        Score = killed / (killed + survived). Timeouts, execution errors and inconclusive runs are excluded from the score and never count as detected. {sampleCaveat(c)}
      </p>
      <ul className="mt-3 max-h-72 space-y-1.5 overflow-y-auto text-xs">
        {result.mutants.map((m) => { const st = mutantStatus(m, result.timeout_s || 60); return (
          <li key={m.id} className="rounded-md bg-[var(--surface-2)] p-2">
            <div className="flex items-center gap-2">
              <Badge tone={st.tone}>{st.label}</Badge>
              <span className="font-mono text-slate-400">{m.file}:{m.line}</span>
              <span className="text-slate-500">{m.operator}</span>
            </div>
            <div className="mt-1 font-mono text-slate-300"><span className="text-rose-300 line-through">{m.original}</span> → <span className="text-emerald-300">{m.mutated}</span></div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-slate-500">
              <button className="inline-flex items-center gap-0.5 hover:text-slate-200 hover:underline" onClick={() => openFile(m.file, goto)}>
                {m.function || "module level"} <ArrowUpRight className="size-3" />
              </button>
              {m.affects.length > 0 && <span>serves {m.affects.join(", ")}</span>}
            </div>
            {m.outcome === "killed" && m.requirement_ids.length > 0 && <div className="mt-0.5 text-slate-500">detected by tests for {m.requirement_ids.join(", ")}</div>}
            <div className={cn("mt-0.5", m.outcome === "survived" ? "text-amber-200" : "text-slate-400")}>{st.explanation}</div>
            {m.outcome === "survived" && m.hint && <div className="mt-0.5 text-amber-200">{m.hint}</div>}
            {m.outcome === "survived" && <SurvivorReview mutant={m} projectId={projectId} busy={busy} />}
          </li>
        ); })}
      </ul>
      <p className="mt-2 flex items-start gap-1.5 text-[11px] text-slate-500"><ShieldCheck className="mt-0.5 size-3 shrink-0" /> {result.note}</p>
    </div>
  );
}

export type { VerificationResponse };


const STATE_STYLE: Record<PropertyState, string> = {
  good: "text-emerald-300",
  warn: "text-amber-300",
  bad: "text-rose-300",
  unknown: "text-slate-500",
};

function StateIcon({ state }: { state: PropertyState }) {
  const Icon = state === "good" ? CheckCircle2 : state === "bad" ? XCircle : state === "warn" ? AlertTriangle : CircleDashed;
  return <Icon className={cn("mt-0.5 size-4 shrink-0", STATE_STYLE[state])} aria-label={state === "good" ? "verified" : state === "bad" ? "problem" : state === "warn" ? "partly" : "no evidence"} />;
}

/** Six separate properties: passing tests are not the same as checked criteria, caught defects or a validated container. */
function WhatIsVerified({ data }: { data: VerificationResponse }) {
  const props = properties(data);
  return (
    <Card className="mb-5 p-5">
      <p role="status" className="text-[15px] font-medium leading-relaxed text-slate-100">{headline(data)}</p>
      <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {props.map((p) => (
          <div key={p.key} className="min-w-0 rounded-lg bg-[var(--surface-2)] p-3">
            <dt className="flex items-center gap-2 text-xs text-slate-500"><StateIcon state={p.state} />{p.label}</dt>
            <dd className={cn("text-sm font-medium", STATE_STYLE[p.state] === "text-slate-500" ? "text-slate-400" : "text-slate-100")}>{p.value}</dd>
            <dd className="mt-0.5 text-[11px] leading-snug text-slate-500">{p.explain}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

function TestQualityCard({ data, projectId, busy, goto, onSelect }: { data: VerificationResponse; projectId: string; busy: boolean; goto: (v: string) => void; onSelect: (id: string) => void }) {
  const q = data.quality;
  const [error, setError] = useState<string | null>(null);
  if (!q.entry && !q.criteria.length) return null;
  const e = q.entry;
  const closable = q.gaps.filter((g) => g.kind !== "criterion_failing");
  const start = async () => {
    setError(null);
    try {
      const plan = await api.createChange(projectId, "tests", "Close the verification gaps found by the test-quality analysis.");
      try { sessionStorage.setItem("wingman-open-change", plan.id); } catch { /* ignore */ }
      goto("changes");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  const checks = e ? (e.interface === "cli"
    ? [["Program started as a process", e.exercised], ["Exit codes asserted", e.exit_codes], ["Output checked", e.output], ["Error paths (non-zero exit)", e.error_paths], ["Persistence across two runs", e.persistence_across_runs]]
    : [["Called through an HTTP client", e.exercised], ["Status codes asserted", e.http_status], ["Error responses (4xx)", e.error_paths]]) as [string, boolean][] : [];
  return (
    <Card className="mb-5 p-5">
      <SectionTitle action={closable.length > 0 ? (
        <Button size="sm" variant="primary" disabled={busy} onClick={start} title="Wingman writes new tests only for these gaps; you review the diff before anything is written (about 1 AI call)">
          <Wand2 className="size-3.5" /> Close these gaps
        </Button>) : undefined}>
        Test quality (deterministic analysis)
      </SectionTitle>
      <p className="text-sm text-slate-300">{q.summary}</p>
      {error && <p className="mt-2 text-sm text-rose-300">{error}</p>}
      <div className="mt-4 grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        {e && (
          <div>
            <div className="mb-1.5 text-xs font-medium text-slate-400">The application's real boundary: <code className="font-mono text-slate-300">{e.run_command}</code></div>
            <ul className="space-y-1 text-sm">
              {checks.map(([label, ok]) => (
                <li key={label} className="flex items-center gap-2">
                  {ok ? <CheckCircle2 className="size-4 text-emerald-500" aria-label="yes" /> : <CircleDashed className="size-4 text-slate-500" aria-label="no" />}
                  <span className={ok ? "text-slate-200" : "text-slate-400"}>{label}</span>
                </li>
              ))}
            </ul>
            {e.env_vars.length > 0 && <p className="mt-2 text-[11px] text-slate-500">Reads environment variables: {e.env_vars.join(", ")}</p>}
          </div>
        )}
        <div>
          <div className="mb-1.5 text-xs font-medium text-slate-400">Gaps ({q.gaps.length})</div>
          {q.gaps.length === 0 ? <p className="text-sm text-slate-500">No gap found.</p> : (
            <ul className="max-h-64 space-y-1.5 overflow-y-auto text-sm">
              {q.gaps.map((g, i) => (
                <li key={i} className="flex items-start gap-2">
                  <Badge tone={g.severity === "high" ? "rose" : g.severity === "medium" ? "amber" : "slate"}>{g.severity}</Badge>
                  <span className="min-w-0 text-slate-300">
                    {g.requirement_id && <button className="mr-1 font-mono text-xs text-sky-300 hover:underline" onClick={() => onSelect(g.requirement_id)}>{g.requirement_id}</button>}
                    {g.detail}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      {q.inferred > 0 && <p className="mt-3 text-[11px] text-slate-500">{q.inferred} criterion mapping(s) are inferred from test names because the tests carry no criterion marker; new tests carry markers.</p>}
    </Card>
  );
}

function CriterionStatus({ c }: { c?: CriterionCoverage }) {
  const status = c?.status ?? "no_test";
  const map = { passed: ["verified", "passing test"], failed: ["failing", "failing test"], blocked: ["blocked", "could not run"], not_run: ["not_run", "not run"], stale: ["stale", "older run"], no_test: ["unverified", "no test"] } as const;
  const [pill] = map[status];
  return <span className="shrink-0"><StatusPill status={c?.mapping === "inferred" && status === "passed" ? "approved" : pill} title={c?.mapping === "inferred" ? "matched by wording only" : undefined} /></span>;
}

function SurvivorReview({ mutant, projectId, busy }: { mutant: MutationResult["mutants"][number]; projectId: string; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState(mutant.verdict_reason);
  const [error, setError] = useState<string | null>(null);
  if (mutant.verdict && !open) {
    return (
      <div className="mt-1 text-slate-400">
        Reviewed as <b>{mutant.verdict === "equivalent" ? "equivalent (excluded from the score)" : "a real gap"}</b>: {mutant.verdict_reason}{" "}
        <button className="underline" onClick={() => setOpen(true)}>change</button>
      </div>
    );
  }
  if (!open) return <button className="mt-1 text-slate-400 underline hover:text-slate-200" onClick={() => setOpen(true)}>Review this survivor</button>;
  const save = async (verdict: "equivalent" | "gap") => {
    try {
      await api.classifyMutant(projectId, mutant.id, verdict, reason);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <div className="mt-1.5 space-y-1.5">
      <input className={cn(FIELD, "py-1 text-xs")} placeholder="Why? e.g. the requirement only says non-zero" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
      <div className="flex gap-2">
        <Button size="sm" disabled={busy || reason.trim().length < 5} onClick={() => save("equivalent")}>Equivalent: no requirement is violated</Button>
        <Button size="sm" disabled={busy || reason.trim().length < 5} onClick={() => save("gap")}>Real gap in the tests</Button>
      </div>
      {error && <p className="text-rose-300">{error}</p>}
    </div>
  );
}

function openFile(path: string, goto: (view: string) => void) {
  try { sessionStorage.setItem("wingman-open-file", path); } catch { /* ignore */ }
  goto("code");
}
