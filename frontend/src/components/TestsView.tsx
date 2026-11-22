import { AlertTriangle, Check, CircleCheckBig, FlaskConical, Play, ShieldAlert, Stethoscope, Wand2, X } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import type { SandboxStatus, TestCase } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { DiffView } from "./CodeBlock";
import { GateDialog } from "./GateDialog";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const OUTCOME = {
  passed: { tone: "emerald", icon: Check },
  failed: { tone: "rose", icon: X },
  error: { tone: "rose", icon: ShieldAlert },
  skipped: { tone: "slate", icon: AlertTriangle },
} as const;

export function TestsView({ state, actions, selected, onSelect }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.tests;
  const codeApproved = state.meta!.phases.code.status === "approved";
  const { data } = useRemote(() => api.tests(projectId), state.tick);
  const sandbox = useRemote<SandboxStatus>(() => api.sandbox(), state.tick).data;
  const [open, setOpen] = useState<string | null>(null);
  const [gate, setGate] = useState(false);

  const report = data?.report ?? null;
  const proposal = data?.proposal && !data.proposal.applied && data.proposal.kind === "test_fix" ? data.proposal : null;
  const failing = report?.cases.filter((c) => c.outcome === "failed" || c.outcome === "error") ?? [];
  const hasTests = phase.status !== "locked" && phase.status !== "active" ? true : !!report;

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P5"
        title="Tests"
        subtitle="Derived from acceptance criteria and sequence scenarios, run in an isolated sandbox. Failures are diagnosed and fixed with your approval."
        status={phase.status}
        actions={
          <>
            <Button disabled={!codeApproved || state.busy} onClick={() => api.generateTests(projectId)}>
              <FlaskConical className="size-4" /> {report ? "Regenerate tests" : "Generate tests"}
            </Button>
            <Button variant="primary" disabled={!hasTests || state.busy || phase.status === "locked"} loading={state.busy} onClick={() => api.runTests(projectId)}>
              <Play className="size-4" /> Run tests
            </Button>
            {report?.ok && phase.status !== "approved" && (
              <Button onClick={() => setGate(true)} disabled={state.busy}>
                <CircleCheckBig className="size-4" /> Approve
              </Button>
            )}
          </>
        }
      />

      {sandbox && (
        <Banner tone={sandbox.runner === "docker" ? "sky" : sandbox.available ? "amber" : "rose"} icon={<ShieldAlert className="size-4" />}>
          <b>
            {sandbox.runner === "docker" ? "Isolated Docker sandbox" : sandbox.available ? "UNSANDBOXED local execution" : "No sandbox available"}
          </b>
          <span className="text-[13px] opacity-90"> — {sandbox.detail}</span>
        </Banner>
      )}
      {phase.status === "stale" && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" />}>
          The code changed since these tests ran ({phase.note}). Re-run them.
        </Banner>
      )}

      {!report && (
        <EmptyState icon={<FlaskConical className="size-5" />} title={codeApproved ? "No test run yet" : "Approve the code first"}>
          Tests are written from the requirements and design, tagged with the requirement they verify, then executed in isolation.
        </EmptyState>
      )}

      {report && (
        <>
          <div className="mb-5 grid gap-3 sm:grid-cols-4">
            <Stat label="Result" value={report.ok ? "Green" : report.cases.length ? "Failing" : "No result"} tone={report.ok ? "emerald" : "rose"} />
            <Stat label="Passed" value={`${data?.counts?.passed ?? 0} / ${report.cases.length}`} />
            <Stat label="Runner" value={report.runner === "docker" ? "Docker" : report.runner === "local-unsandboxed" ? "Local (unsandboxed)" : "Unavailable"} />
            <Stat label="Duration" value={`${report.duration}s`} hint={report.attempt > 1 ? `repair attempt ${report.attempt - 1}` : undefined} />
          </div>

          {report.error && (
            <Banner tone="rose" icon={<AlertTriangle className="size-4" />}>
              {report.error}
              {report.output_tail && <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] opacity-80">{report.output_tail}</pre>}
            </Banner>
          )}

          {proposal && (
            <Card className="mb-5 p-4 ring-1 ring-indigo-400/30">
              <div className="mb-2 flex items-center gap-2">
                <Stethoscope className="size-4 text-indigo-300" />
                <span className="text-sm font-semibold text-white">Diagnosis: {proposal.classification.replace("_", " ")}</span>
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
                  <div className="flex gap-2">
                    <Button variant="primary" disabled={state.busy} onClick={() => api.applyProposal(projectId)}>
                      <Wand2 className="size-4" /> Apply fix and re-run tests
                    </Button>
                    <span className="self-center text-xs text-slate-500">Nothing is changed until you apply it.</span>
                  </div>
                </>
              ) : (
                <p className="text-sm text-amber-200">No file change is proposed for this kind of problem.</p>
              )}
            </Card>
          )}

          {failing.length > 0 && !proposal && (
            <div className="mb-4 flex items-center gap-3">
              <Button variant="primary" disabled={state.busy} onClick={() => api.diagnose(projectId)}>
                <Stethoscope className="size-4" /> Diagnose {failing.length} failure(s)
              </Button>
              <span className="text-xs text-slate-500">Repair attempts used: {data?.repair_attempts ?? 0} / 3</span>
            </div>
          )}

          <div className="grid gap-5 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <SectionTitle>Tests ({report.cases.length})</SectionTitle>
              <ul className="divide-y divide-white/[0.05]">
                {report.cases.map((c) => (
                  <TestRow key={c.id} c={c} open={open === c.id} onToggle={() => setOpen(open === c.id ? null : c.id)} onSelect={onSelect} selected={selected} />
                ))}
              </ul>
            </Card>
            <Card className="p-4">
              <SectionTitle>Requirement coverage</SectionTitle>
              {report.uncovered.length > 0 && (
                <p className="mb-2 text-xs text-amber-300">No test for: {report.uncovered.join(", ")}</p>
              )}
              <table className="w-full text-sm">
                <tbody>
                  {state.requirements?.document?.requirements.map((r) => {
                    const cov = report.coverage[r.id];
                    return (
                      <tr key={r.id} className="border-t border-white/[0.04]">
                        <td className="py-1.5">
                          <RefChip id={r.id} onSelect={onSelect} active={selected === r.id} />
                        </td>
                        <td className="px-2 text-slate-400">{cov ? `${cov.passed}/${cov.tests} pass` : r.type === "functional" ? "untested" : "n/a"}</td>
                        <td className="text-right">
                          {cov && <Badge tone={cov.passed === cov.tests ? "emerald" : "rose"}>{cov.passed === cov.tests ? "ok" : "fail"}</Badge>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          </div>
        </>
      )}
      {gate && report && (
        <GateDialog
          info={{
            title: "Approve the test results?",
            action: "Approve tests",
            happens: "The DevOps agent can then prepare the deployment files for this code version.",
            verified: [`${data?.counts?.passed ?? 0} test(s) passed (${report.runner}, code v${report.code_version})`],
            notVerified: [
              ...(report.uncovered.length ? [`No test for: ${report.uncovered.join(", ")}`] : []),
              "Test strength: run mutation testing in Verification to measure it",
            ],
            undo: "Any later code change marks the tests out of date again.",
          }}
          onCancel={() => setGate(false)}
          onConfirm={() => {
            setGate(false);
            void actions.approve("tests");
          }}
        />
      )}
    </div>
  );
}

function TestRow({ c, open, onToggle, onSelect, selected }: { c: TestCase; open: boolean; onToggle: () => void; onSelect: (id: string) => void; selected: string | null }) {
  const { tone, icon: Icon } = OUTCOME[c.outcome];
  return (
    <li className="py-1.5">
      <button onClick={onToggle} className="flex w-full items-center gap-2 text-left text-sm" aria-expanded={open}>
        <Badge tone={tone}>
          <Icon className="size-3" /> {c.outcome}
        </Badge>
        <span className="min-w-0 flex-1 truncate font-mono text-[12.5px] text-slate-200">{c.name}</span>
        <span className="flex gap-1">
          {c.requirement_ids.map((r) => (
            <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />
          ))}
        </span>
        <span className="w-12 text-right text-xs text-slate-500">{c.duration.toFixed(2)}s</span>
      </button>
      {open && (
        <div className={cn("mt-2 rounded-lg bg-[var(--surface-2)] p-3 text-xs", c.outcome === "passed" && "text-slate-400")}>
          <div className="mb-1 font-mono text-slate-500">{c.file}</div>
          {c.message && <div className="mb-2 text-rose-200">{c.message}</div>}
          {c.traceback && <pre className="max-h-56 overflow-auto whitespace-pre-wrap font-mono text-slate-300">{c.traceback}</pre>}
          {!c.message && !c.traceback && <span>No output.</span>}
        </div>
      )}
    </li>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "emerald" | "rose" }) {
  return (
    <Card className="p-3">
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold", tone === "emerald" ? "text-emerald-300" : tone === "rose" ? "text-rose-300" : "text-white")}>{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </Card>
  );
}
