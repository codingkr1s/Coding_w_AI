import { AlertTriangle, Check, ChevronDown, CircleCheckBig, FlaskConical, PackageCheck, Play, ShieldAlert, Stethoscope, Wand2, X } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import { CATEGORY, lead, recoveryFor, REQUIREMENT_STATE, SECTION_ORDER, semanticTests, type Recovery } from "../lib/testing";
import type { FailureGroup, PreflightReport, SandboxStatus, TestCase } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { DiffView } from "./CodeBlock";
import { GateDialog, type GateInfo } from "./GateDialog";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const OUTCOME = {
  passed: { tone: "emerald", icon: Check, label: "passed" },
  failed: { tone: "rose", icon: X, label: "failed" },
  error: { tone: "amber", icon: ShieldAlert, label: "could not run" },
  skipped: { tone: "slate", icon: AlertTriangle, label: "skipped" },
} as const;

/**
 * P5. The run is read through its root causes: a missing dependency that breaks 55 tests is one finding with one
 * repair, not 55 red rows. Every recovery says whether it uses AI, changes files and needs approval. The individual
 * results stay one click away.
 */
export function TestsView({ state, actions, selected, onSelect, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.tests;
  const codeApproved = state.meta!.phases.code.status === "approved";
  const { data } = useRemote(() => api.tests(projectId), state.tick);
  const sandbox = useRemote<SandboxStatus>(() => api.sandbox(), state.tick).data;
  const [gate, setGate] = useState<"approve" | { recovery: Recovery } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const report = data?.report ?? null;
  const analysis = data?.analysis ?? null;
  const preflight = data?.preflight ?? null;
  const proposal = data?.proposal && !data.proposal.applied && data.proposal.kind === "test_fix" ? data.proposal : null;
  const hasTests = phase.status !== "locked" && phase.status !== "active" ? true : !!report;
  const blocking = preflight?.issues.filter((i) => i.severity === "blocking") ?? [];
  // A blocking preflight taken after the last run ended: that run attempt stopped before the tests ("Run anyway" runs
  // them; its preflight then lies inside the run's time window).
  const notRun = blocking.length > 0 && (!report || preflight!.checked_at > (report.started_at ?? 0) + report.duration + 1);
  const top = lead(analysis, preflight, !notRun);
  const toDiagnose = analysis ? semanticTests(analysis) : 0;

  const perform = async (r: Recovery) => {
    setError(null);
    try {
      if (r.id === "prepare_environment") await api.prepareEnvironment(projectId);
      else if (r.id === "declare_dependency") await api.declareDependency(projectId, r.distribution!, data!.code_version);
      else if (r.id === "diagnose") await api.diagnose(projectId);
      else if (r.id === "preflight") await api.preflight(projectId);
      else if (r.id === "open_code") {
        try { sessionStorage.setItem("wingman-open-file", r.file ?? ""); } catch { /* ignore */ }
        goto("code");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const start = (r: Recovery) => (r.approval ? setGate({ recovery: r }) : void perform(r));

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P5"
        title="Tests"
        subtitle="Derived from the acceptance criteria and run in an isolated sandbox. Wingman groups failures by cause before anything is repaired."
        status={phase.status}
        actions={
          <>
            <Button disabled={!codeApproved || state.busy} onClick={() => api.generateTests(projectId)}>
              <FlaskConical className="size-4" aria-hidden /> {report ? "Regenerate tests" : "Generate tests"}
            </Button>
            <Button variant={blocking.length ? "secondary" : "primary"} disabled={!hasTests || state.busy || phase.status === "locked"} onClick={() => api.runTests(projectId)}>
              <Play className="size-4" aria-hidden /> Run tests
            </Button>
            {report?.ok && phase.status !== "approved" && (
              <Button onClick={() => setGate("approve")} disabled={state.busy}>
                <CircleCheckBig className="size-4" aria-hidden /> Approve
              </Button>
            )}
          </>
        }
      />

      {sandbox && sandbox.runner !== "docker" && (
        <Banner tone={sandbox.available ? "amber" : "rose"} icon={<ShieldAlert className="size-4" aria-hidden />}>
          <b>{sandbox.available ? "UNSANDBOXED local execution" : "No sandbox available"}</b>
          <span className="text-[13px] opacity-90"> — {sandbox.detail}</span>
        </Banner>
      )}
      {(phase.status === "stale" || analysis?.stale) && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" aria-hidden />}>
          These results are from code v{report?.code_version}; the code changed since ({phase.note || "newer version"}). Run the tests again before relying on them.
        </Banner>
      )}
      {error && <p role="alert" className="mb-3 text-sm tone-danger">{error}</p>}

      {preflight && (blocking.length > 0 || preflight.issues.some((i) => i.severity === "warning")) && (
        <PreflightCard preflight={preflight} busy={state.busy} notRun={notRun} onRecover={start}
          onRunAnyway={() => void api.runTests(projectId, true)} onCheck={() => void api.preflight(projectId)} />
      )}

      {!report && !notRun && (
        <EmptyState icon={<FlaskConical className="size-5" />} title={codeApproved ? "No test run yet" : "Approve the code first"}>
          Tests are written from the requirements and design, tagged with the requirement they verify, then executed in isolation.
          Before each run Wingman checks that the test environment can import the application.
        </EmptyState>
      )}

      {report && (
        <>
          {top && (
            <section aria-label="Diagnosis" className={cn("mb-5 rounded-xl p-4 ring-1 ring-inset",
              top.tone === "ok" ? "bg-tone-success ring-emerald-400/25" : top.tone === "warn" ? "bg-tone-warning ring-amber-400/25" : "bg-[var(--surface)] shadow-[var(--shadow)] ring-[var(--line)]")}>
              <h2 className="text-base font-semibold text-slate-100">{notRun ? `Last run (code v${report.code_version}): ` : ""}{top.title}</h2>
              {top.detail && <p className="mt-1 text-sm text-slate-400">{top.detail}</p>}
              {analysis?.groups[0] && !CATEGORY[analysis.groups[0].category].ran && (() => {
                const { recovery } = recoveryFor(analysis.groups[0], preflight);
                return recovery ? (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <Button variant="primary" disabled={state.busy} onClick={() => start(recovery)}>
                      <PackageCheck className="size-4" aria-hidden /> {recovery.label}
                    </Button>
                    <RecoveryFacts r={recovery} />
                  </div>
                ) : null;
              })()}
            </section>
          )}

          <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
            <Stat label="Passed" value={analysis?.summary.passed ?? data?.counts?.passed ?? 0} tone="emerald" />
            <Stat label="Failed assertions" value={analysis?.summary.failed_assertions ?? 0} tone="rose" hint="ran, wrong result" />
            <Stat label="Could not run" value={analysis?.summary.could_not_run ?? 0} tone="amber" hint="environment or setup" />
            <Stat label="Skipped" value={analysis?.summary.skipped ?? 0} />
            <Stat label="Distinct causes" value={analysis?.summary.groups ?? 0} hint={`${report.cases.length} tests · ${report.runner} · ${report.duration}s`} />
          </div>

          {report.error && !notRun && (
            <Banner tone="rose" icon={<AlertTriangle className="size-4" aria-hidden />}>
              {report.error}
              {report.output_tail && <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] opacity-80">{report.output_tail}</pre>}
            </Banner>
          )}

          {proposal && Object.keys(proposal.diffs).length === 0 && (
            <details className="mb-5 rounded-xl bg-[var(--surface)] px-4 py-3 text-sm ring-1 ring-inset ring-[var(--line)]">
              <summary className="cursor-pointer text-slate-300">Earlier AI diagnosis: {proposal.classification.replace("_", " ")} (no change proposed)</summary>
              <p className="mt-2 whitespace-pre-wrap text-slate-400">{proposal.explanation}</p>
            </details>
          )}
          {proposal && Object.keys(proposal.diffs).length > 0 && (
            <Card className="mb-5 p-4">
              <div className="mb-2 flex items-center gap-2">
                <Stethoscope className="size-4 text-[var(--accent)]" aria-hidden />
                <span className="text-sm font-semibold text-slate-100">Tester's diagnosis: {proposal.classification.replace("_", " ")}</span>
              </div>
              <p className="mb-3 whitespace-pre-wrap text-sm text-slate-300">{proposal.explanation}</p>
              {Object.keys(proposal.diffs).length > 0 ? (
                <>
                  <p className="mb-2 text-sm text-slate-400">Proposed fix: {proposal.summary}</p>
                  {Object.entries(proposal.diffs).map(([path, diff]) => (
                    <div key={path} className="mb-3">
                      <div className="mb-1 font-mono text-xs text-slate-500">{path}</div>
                      <DiffView diff={diff} />
                    </div>
                  ))}
                  <div className="flex flex-wrap gap-2">
                    <Button variant="primary" disabled={state.busy} onClick={() => api.applyProposal(projectId)}>
                      <Wand2 className="size-4" aria-hidden /> Apply fix and re-run tests
                    </Button>
                    <span className="self-center text-xs text-slate-500">Nothing is changed until you apply it. Repair attempts used: {data?.repair_attempts ?? 0} / 3</span>
                  </div>
                </>
              ) : (
                <p className="text-sm tone-warning">No file change is proposed for this kind of problem.</p>
              )}
            </Card>
          )}

          {analysis && analysis.groups.length > 0 && (
            <div className="mb-6 space-y-5">
              {SECTION_ORDER.map((cat) => {
                const groups = analysis.groups.filter((g) => g.category === cat);
                if (!groups.length) return null;
                return (
                  <section key={cat} aria-labelledby={`cat-${cat}`}>
                    <h3 id={`cat-${cat}`} className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-500">
                      {CATEGORY[cat].label} · {groups.reduce((n, g) => n + g.test_ids.length, 0)} test{groups.reduce((n, g) => n + g.test_ids.length, 0) === 1 ? "" : "s"}
                    </h3>
                    <p className="mb-2 text-xs text-slate-500">{CATEGORY[cat].blurb}</p>
                    <div className="space-y-2">
                      {groups.map((g) => (
                        <GroupCard key={g.key} group={g} cases={report.cases} preflight={preflight} busy={state.busy}
                          onRecover={start} onSelect={onSelect} selected={selected} diagnoseCount={toDiagnose} hasProposal={!!proposal && Object.keys(proposal.diffs).length > 0} />
                      ))}
                    </div>
                  </section>
                );
              })}
            </div>
          )}

          <div className="grid gap-5 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <details>
                <summary className="cursor-pointer text-sm font-medium text-slate-200">All test results ({report.cases.length})</summary>
                <ul className="mt-2 divide-y divide-[var(--line)]">
                  {report.cases.map((c) => <TestRow key={c.id} c={c} onSelect={onSelect} selected={selected} />)}
                </ul>
              </details>
            </Card>
            <Card className="p-4">
              <SectionTitle>Requirement verification</SectionTitle>
              <p className="mb-2 text-xs text-slate-500">Only tests that ran can verify or disprove a requirement.</p>
              {report.uncovered.length > 0 && <p className="mb-2 text-xs tone-warning">No test for: {report.uncovered.join(", ")}</p>}
              <table className="w-full text-sm">
                <tbody>
                  {state.requirements?.document?.requirements.map((r) => {
                    const cov = report.coverage[r.id];
                    const st = analysis?.requirements[r.id];
                    const meta = st ? REQUIREMENT_STATE[st] : null;
                    return (
                      <tr key={r.id} className="border-t border-[var(--line)]">
                        <td className="py-1.5"><RefChip id={r.id} onSelect={onSelect} active={selected === r.id} /></td>
                        <td className="px-2 text-xs text-slate-400">{cov ? `${cov.passed}/${cov.tests} passed` : r.type === "functional" ? "untested" : "n/a"}</td>
                        <td className="text-right">{meta && <Badge tone={meta.tone}>{meta.label}</Badge>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          </div>
        </>
      )}

      {gate === "approve" && report && (
        <GateDialog
          info={{
            title: "Approve the test results?",
            action: "Approve tests",
            happens: "The DevOps agent can then prepare the deployment files for this code version.",
            verified: [`${data?.counts?.passed ?? 0} test(s) passed (${report.runner}, code v${report.code_version})`],
            notVerified: [...(report.uncovered.length ? [`No test for: ${report.uncovered.join(", ")}`] : []), "Test strength: run mutation testing in Verification to measure it"],
            undo: "Any later code change marks the tests out of date again.",
          }}
          onCancel={() => setGate(null)}
          onConfirm={() => { setGate(null); void actions.approve("tests"); }}
        />
      )}
      {gate && gate !== "approve" && (
        <GateDialog info={recoveryGate(gate.recovery, preflight)} onCancel={() => setGate(null)}
          onConfirm={() => { const r = gate.recovery; setGate(null); void perform(r); }} />
      )}
    </div>
  );
}

function recoveryGate(r: Recovery, preflight: PreflightReport | null): GateInfo {
  if (r.id === "prepare_environment") {
    return {
      title: "Prepare the test environment?",
      action: "Build the environment",
      happens: "Docker builds a project test image from the sandbox image and installs exactly the packages requirements.txt declares. Packages are downloaded during this build only; the tests still run without network, read-only and as a non-root user.",
      changes: (preflight?.installable ?? []).map((p) => `install ${p}`),
      verified: ["Every line was validated: plain package names only (no URLs, paths or pip options)"],
      notVerified: ["Behaviour: only the test run afterwards shows whether the application works"],
      undo: "No project file changes. The image can be removed with docker image rm; the next run would then use the base sandbox again.",
    };
  }
  return {
    title: `Declare ${r.distribution} in requirements.txt?`,
    action: `Declare ${r.distribution}`,
    happens: `Adds the line "${r.distribution}" to requirements.txt as a new code version (tests and deployment install from this file). Then the preflight runs again; prepare the environment afterwards to install it.`,
    changes: ["requirements.txt"],
    verified: ["The package was identified from installed package metadata, not guessed"],
    notVerified: ["Whether this version works with the code: the test run shows it"],
    undo: "Every code version stays in the history; the line can be removed again.",
  };
}

function RecoveryFacts({ r }: { r: Recovery }) {
  return (
    <span className="flex flex-wrap gap-1.5 text-[11px]">
      <Badge tone={r.ai ? "violet" : "slate"}>{r.ai ? "1 AI call" : "no AI call"}</Badge>
      <Badge tone={r.changesFiles ? "amber" : "slate"}>{r.changesFiles ? "changes files" : "no file changes"}</Badge>
      {r.approval && <Badge tone="slate">asks for approval</Badge>}
    </span>
  );
}

function PreflightCard({ preflight, busy, notRun, onRecover, onRunAnyway, onCheck }: {
  preflight: PreflightReport; busy: boolean; notRun: boolean; onRecover: (r: Recovery) => void; onRunAnyway: () => void; onCheck: () => void;
}) {
  const blocking = preflight.issues.filter((i) => i.severity === "blocking");
  const warnings = preflight.issues.filter((i) => i.severity === "warning");
  const notInstalled = blocking.filter((i) => i.kind === "not_installed");
  const undeclared = blocking.filter((i) => i.kind === "not_declared" && i.distribution);
  const docker = preflight.image !== "local";
  return (
    <Card className={cn("mb-5 p-4", blocking.length > 0 && "ring-1 ring-amber-400/30")}>
      <div className="flex flex-wrap items-start gap-2">
        <PackageCheck className="mt-0.5 size-4 shrink-0 tone-warning" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-slate-100">
            {blocking.length ? `Test environment: ${blocking.length} blocking problem${blocking.length === 1 ? "" : "s"}` : "Test environment: warnings"}
          </h2>
          <p className="text-xs text-slate-500">
            Preflight (no AI): imports of the code vs requirements.txt vs what the {preflight.environment === "project" ? "project test environment" : "base sandbox"} provides
            {preflight.python ? ` (Python ${preflight.python})` : ""}. {notRun ? "The tests were not run, because every test would fail the same way." : ""}
          </p>
        </div>
      </div>
      <ul className="mt-3 space-y-1.5 text-sm">
        {[...blocking, ...warnings].map((i, n) => (
          <li key={n} className="flex gap-2">
            <Badge tone={i.severity === "blocking" ? "amber" : "slate"}>{i.severity}</Badge>
            <span className="min-w-0 text-slate-300">{i.detail}{i.files.length > 0 && <span className="text-xs text-slate-500"> ({i.files.slice(0, 2).join(", ")})</span>}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {undeclared.map((i) => (
          <Button key={i.distribution} variant="primary" disabled={busy}
            onClick={() => onRecover({ id: "declare_dependency", label: "", ai: false, changesFiles: true, approval: true, distribution: i.distribution })}>
            Review dependency fix: {i.distribution}
          </Button>
        ))}
        {notInstalled.length > 0 && docker && (
          <Button variant={undeclared.length ? "secondary" : "primary"} disabled={busy}
            onClick={() => onRecover({ id: "prepare_environment", label: "", ai: false, changesFiles: false, approval: true })}>
            <PackageCheck className="size-4" aria-hidden /> Prepare test environment ({notInstalled.map((i) => i.distribution).join(", ")})
          </Button>
        )}
        <Button variant="ghost" disabled={busy} onClick={onCheck}>Check again</Button>
        {blocking.length > 0 && <Button variant="ghost" disabled={busy} onClick={onRunAnyway}>Run the tests anyway</Button>}
        <span className="text-xs text-slate-500">No AI call. Building the environment changes no project file.</span>
      </div>
    </Card>
  );
}

function GroupCard({ group, cases, preflight, busy, onRecover, onSelect, selected, diagnoseCount, hasProposal }: {
  group: FailureGroup; cases: TestCase[]; preflight: PreflightReport | null; busy: boolean; onRecover: (r: Recovery) => void;
  onSelect: (id: string) => void; selected: string | null; diagnoseCount: number; hasProposal: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [showTests, setShowTests] = useState(false);
  const { recovery, note } = recoveryFor(group, preflight);
  const id = group.key.replace(/[^a-zA-Z0-9_-]/g, "_");
  const affected = cases.filter((c) => group.test_ids.includes(c.id));
  const phases = Object.entries(group.phases).map(([p, n]) => `${n} in ${p}`).join(", ");
  const diagnose = recovery?.id === "diagnose";
  return (
    <div data-failure-group={group.key} className="rounded-xl bg-[var(--surface)] px-4 py-3 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
      <div className="flex flex-wrap items-start gap-x-2 gap-y-1">
        <h4 className="min-w-0 flex-1 text-sm font-medium text-slate-100">{group.title}</h4>
        <Badge tone={CATEGORY[group.category].ran ? "rose" : "amber"}>{group.test_ids.length} test{group.test_ids.length === 1 ? "" : "s"}</Badge>
        <Badge tone="slate">{group.confidence} confidence</Badge>
      </div>
      <p className={cn("mt-1 text-sm text-slate-400", !open && "line-clamp-2")}>{group.explanation}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {recovery && !(diagnose && hasProposal) && (
          <Button size="sm" variant={diagnose ? "secondary" : "primary"} disabled={busy} onClick={() => onRecover(recovery)}>
            {diagnose ? `${recovery.label} (${diagnoseCount} failing test${diagnoseCount === 1 ? "" : "s"})` : recovery.label}
          </Button>
        )}
        {recovery && <RecoveryFacts r={recovery} />}
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={`fg-${id}`}
          className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
          <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden /> {open ? "Hide details" : "Details and evidence"}
        </button>
      </div>
      {!recovery && note && <p className="mt-1.5 text-xs text-slate-500">{note}</p>}
      {open && (
        <div id={`fg-${id}`} className="mt-3 space-y-3 border-t border-[var(--line)] pt-3 text-xs">
          {recovery && note && <p className="text-slate-400"><span className="font-medium text-slate-300">Recommended: </span>{note}</p>}
          <div>
            <div className="font-medium text-slate-300">Evidence</div>
            <ul className="mt-1 list-disc pl-5 text-slate-400">
              {group.evidence.map((e, i) => <li key={i}>{e}</li>)}
              {phases && <li>{phases}</li>}
            </ul>
          </div>
          {group.files.length > 0 && <p className="text-slate-400"><span className="font-medium text-slate-300">Files on the failing path: </span><span className="font-mono">{group.files.join(", ")}</span></p>}
          {group.requirement_ids.length > 0 && (
            <div className="flex flex-wrap items-center gap-2"><span className="mr-1 font-medium text-slate-300">Requirements</span>{group.requirement_ids.map((r) => <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />)}</div>
          )}
          {group.traceback && (
            <div>
              <div className="font-medium text-slate-300">Representative traceback <span className="font-normal text-slate-500">({group.representative.split("::").pop()})</span></div>
              <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--surface-2)] p-2 font-mono text-[11px] text-slate-300">{group.traceback}</pre>
            </div>
          )}
          <button onClick={() => setShowTests(!showTests)} aria-expanded={showTests} className="font-medium text-[var(--accent)] hover:underline">
            {showTests ? "Hide" : "Show"} the {affected.length} affected test{affected.length === 1 ? "" : "s"}
          </button>
          {showTests && <ul className="divide-y divide-[var(--line)]">{affected.map((c) => <TestRow key={c.id} c={c} onSelect={onSelect} selected={selected} />)}</ul>}
        </div>
      )}
    </div>
  );
}

function TestRow({ c, onSelect, selected }: { c: TestCase; onSelect: (id: string) => void; selected: string | null }) {
  const [open, setOpen] = useState(false);
  const { tone, icon: Icon, label } = OUTCOME[c.outcome];
  return (
    <li className="py-1.5">
      <div className="flex items-center gap-2">
        <button onClick={() => setOpen(!open)} className="flex min-w-0 flex-1 items-center gap-2 text-left text-sm" aria-expanded={open}>
          <Badge tone={tone}><Icon className="size-3" aria-hidden /> {label}</Badge>
          <span className="min-w-0 flex-1 truncate font-mono text-[12.5px] text-slate-200">{c.name}</span>
        </button>
        {/* plain text here (small adjacent chips would be too small to tap); links in the expanded row */}
        <span className="hidden font-mono text-[11px] text-slate-500 sm:inline">{c.requirement_ids.join(" ")}</span>
        <span className="w-12 text-right text-xs text-slate-500">{c.duration.toFixed(2)}s</span>
      </div>
      {open && (
        <div className={cn("mt-2 rounded-lg bg-[var(--surface-2)] p-3 text-xs", c.outcome === "passed" && "text-slate-400")}>
          <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-slate-500">{c.file}
            {c.requirement_ids.map((r) => <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />)}</div>
          {c.message && <div className="mb-2 tone-danger">{c.message}</div>}
          {c.traceback && <pre className="max-h-56 overflow-auto whitespace-pre-wrap font-mono text-slate-300">{c.traceback}</pre>}
          {!c.message && !c.traceback && <span>No output.</span>}
        </div>
      )}
    </li>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: number | string; hint?: string; tone?: "emerald" | "rose" | "amber" }) {
  return (
    <Card className="p-3">
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold tabular-nums", tone === "emerald" ? "tone-success" : tone === "rose" ? "tone-danger" : tone === "amber" ? "tone-warning" : "text-slate-100")}>{value}</div>
      {hint && <div className="truncate text-xs text-slate-500">{hint}</div>}
    </Card>
  );
}
