import { History, Loader2, RotateCcw, ShieldAlert, ShieldCheck, Stethoscope } from "lucide-react";
import { useState } from "react";

import { api } from "../../lib/api";
import { canApplyRepair, REPAIR_OUTCOME, repairStep, type RepairStep } from "../../lib/testing";
import type { Proposal, RepairRecord, RepairValidation } from "../../lib/types";
import { useRemote } from "../../lib/useRemote";
import { DiffView } from "../CodeBlock";
import { Badge, Button, Card, cn } from "../ui";

const STEPS: { id: RepairStep; label: string }[] = [
  { id: "diagnosed", label: "Diagnosis" },
  { id: "candidate", label: "Candidate prepared" },
  { id: "validating", label: "Isolated validation" },
  { id: "validated", label: "Your decision" },
  { id: "applied", label: "Applied" },
];

const CLASS_LABEL: Record<string, string> = {
  code_defect: "Code defect", test_defect: "Test defect (the test is wrong)", requirement_ambiguity: "Ambiguous requirement",
  environment: "Environment", design_inconsistency: "Design inconsistency", collection_error: "Test collection error",
  multiple_causes: "Several independent causes", insufficient_evidence: "Not enough evidence",
};

/** The Tester's repair: diagnosis, the candidate diff, what isolated validation showed, and the decision. */
export function RepairCard({ projectId, proposal, busy, attempts, onError, blocker = "" }: {
  projectId: string; proposal: Proposal; busy: boolean; attempts: number; onError: (message: string | null) => void;
  /** why the server would refuse "Apply" now (stale files, older code, unsafe outcome); "" = it may apply */
  blocker?: string;
}) {
  const [override, setOverride] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  // A stored "validating" only means something while a job runs (a crashed validation must not wait forever).
  const stored = repairStep(proposal);
  const step = stored === "validating" && !busy ? (proposal.validation ? "validated" : "candidate") : stored;
  const v = proposal.validation ?? null;
  const files = Object.keys(proposal.diffs);
  const stale = !!blocker && !!v && /changed|older code version/.test(blocker);
  const act = async (fn: () => Promise<unknown>) => {
    if (pending) return;                              // a second click while the first request is on its way
    setPending(true);
    onError(null);
    try { await fn(); } catch (e) { onError(e instanceof Error ? e.message : String(e)); } finally { setPending(false); }
  };
  busy = busy || pending;
  const testsChange = proposal.scope === "tests";
  return (
    <Card className="mb-5 p-4" aria-label="Proposed repair">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Stethoscope className="size-4 text-[var(--accent)]" aria-hidden />
        <h2 className="text-sm font-semibold text-slate-100">Tester's diagnosis: {CLASS_LABEL[proposal.classification] ?? proposal.classification}</h2>
        {proposal.confidence && <Badge tone="slate">{proposal.confidence} confidence</Badge>}
        {files.length > 0 && <Badge tone={testsChange ? "violet" : "sky"}>{testsChange ? "Changes TESTS only" : "Changes application code only"}</Badge>}
      </div>
      <ol className="mb-3 flex flex-wrap gap-1.5 text-[11px]" aria-label="Repair progress">
        {STEPS.map((s) => {
          const order = STEPS.findIndex((x) => x.id === step);
          const here = s.id === step;
          const done = STEPS.findIndex((x) => x.id === s.id) < order;
          return (
            <li key={s.id} aria-current={here ? "step" : undefined}
              className={cn("rounded-full px-2 py-0.5 ring-1 ring-inset", here ? "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/40"
                : done ? "text-slate-300 ring-[var(--line)]" : "text-slate-500 ring-[var(--line)]")}>
              {s.label}
            </li>
          );
        })}
      </ol>
      <p className="mb-3 whitespace-pre-wrap text-sm text-slate-300">{proposal.explanation}</p>
      {(proposal.causes ?? []).length > 0 && (
        <div className="mb-3 space-y-2">
          {proposal.causes!.map((c, i) => (
            <div key={i} className="rounded-lg bg-[var(--surface-2)] p-3 text-xs ring-1 ring-inset ring-[var(--line)]">
              <div className="mb-1 flex flex-wrap gap-1.5"><Badge tone="slate">{CLASS_LABEL[c.classification] ?? c.classification}</Badge><Badge tone="slate">{c.confidence}</Badge>
                {c.tests.length > 0 && <span className="text-slate-500">{c.tests.length} test{c.tests.length === 1 ? "" : "s"}</span>}</div>
              <dl className="grid gap-x-3 gap-y-1 sm:grid-cols-[9rem_1fr]">
                {c.expected && <><dt className="text-slate-500">Test expected</dt><dd className="text-slate-300">{c.expected}</dd></>}
                {c.actual && <><dt className="text-slate-500">Application did</dt><dd className="text-slate-300">{c.actual}</dd></>}
                {c.requirement_says && <><dt className="text-slate-500">Requirement says</dt><dd className="text-slate-300">{c.requirement_says}</dd></>}
                {c.reasoning && <><dt className="text-slate-500">Why</dt><dd className="text-slate-300">{c.reasoning}</dd></>}
              </dl>
            </div>
          ))}
        </div>
      )}
      {files.length > 0 && <p className="mb-2 text-sm text-slate-400">{testsChange ? "Proposed test correction" : "Proposed repair"}: {proposal.summary}</p>}
      {(proposal.dropped ?? []).length > 0 && (
        <p className="mb-2 text-xs tone-warning">Not part of this proposal (outside its scope, never applied): {proposal.dropped!.join(", ")}</p>
      )}
      {files.map((path) => (
        <details key={path} className="mb-2" open={files.length === 1}>
          <summary className="cursor-pointer font-mono text-xs text-slate-400">{path}</summary>
          <div className="mt-1"><DiffView diff={proposal.diffs[path]} /></div>
        </details>
      ))}

      {step === "validating" && (
        <p className="mt-3 flex items-center gap-2 text-sm text-slate-300" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Running the candidate on an isolated copy. Your project is not changed.
        </p>
      )}
      {v && <ValidationResult v={v} />}

      {files.length > 0 && step !== "applied" && step !== "closed" && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {stale && (
            <p className="w-full text-xs tone-warning" role="status">{blocker}</p>
          )}
          {canApplyRepair(proposal) && !stale && (
            <Button variant="primary" disabled={busy} onClick={() => void act(() => api.applyProposal(projectId))}>
              <ShieldCheck className="size-4" aria-hidden /> Apply validated repair
            </Button>
          )}
          {step !== "validating" && (
            <Button disabled={busy} onClick={() => void act(() => api.validateProposal(projectId))}>
              {v ? "Validate again" : "Validate on an isolated copy"}
            </Button>
          )}
          <Button variant="ghost" disabled={busy} onClick={() => void act(() => api.rejectProposal(projectId))}>Reject</Button>
          {v && !canApplyRepair(proposal) && override === null && (
            <Button variant="ghost" disabled={busy} onClick={() => setOverride("")}>
              <ShieldAlert className="size-4" aria-hidden /> Apply anyway…
            </Button>
          )}
          <span className="text-xs text-slate-500">Validating runs the tests, no AI call. Repair attempts used: {attempts} / 3.</span>
        </div>
      )}
      {override !== null && (
        <div className="mt-3 rounded-lg p-3 ring-1 ring-inset ring-rose-400/30" role="group" aria-label="Override">
          <label htmlFor="repair-override" className="block text-xs font-medium tone-danger">
            Override: apply although validation did not show a safe improvement. The reason is recorded; the tests stay unverified.
          </label>
          <textarea id="repair-override" className="mt-2 w-full rounded-md bg-[var(--surface)] p-2 text-sm text-slate-100 ring-1 ring-inset ring-[var(--line-strong)]"
            rows={2} maxLength={500} value={override} onChange={(e) => setOverride(e.target.value)} placeholder="Why apply it anyway?" />
          <div className="mt-2 flex gap-2">
            <Button size="sm" disabled={busy || override.trim().length < 10}
              onClick={() => void act(async () => { await api.applyProposal(projectId, override.trim()); setOverride(null); })}>
              Apply with override
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setOverride(null)}>Cancel</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

function ValidationResult({ v }: { v: RepairValidation }) {
  const o = REPAIR_OUTCOME[v.outcome];
  const rows: [string, string][] = [["passed", "Passed"], ["failed", "Failed"], ["error", "Errors"], ["skipped", "Skipped"], ["collection_errors", "Modules not collected"]];
  return (
    <section className="mt-3 rounded-lg bg-[var(--surface-2)] p-3 ring-1 ring-inset ring-[var(--line)]" aria-label="Validation result">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={o.tone}>{o.label}</Badge>
        <span className="text-xs text-slate-400">{o.explain}</span>
      </div>
      <p className="mt-2 text-sm text-slate-300">{v.summary}</p>
      {(v.baseline_counts && Object.keys(v.baseline_counts).length > 0 || Object.keys(v.candidate_counts ?? {}).length > 0) && (
        <table className="mt-2 w-full max-w-md text-xs">
          <thead><tr className="text-left text-slate-500"><th className="font-medium"></th><th className="font-medium">Current run{v.baseline_run_version ? ` (v${v.baseline_run_version})` : ""}</th><th className="font-medium">With the candidate</th></tr></thead>
          <tbody>
            {rows.map(([k, label]) => (
              <tr key={k}><td className="text-slate-500">{label}</td><td className="tabular-nums text-slate-300">{v.baseline_counts?.[k] ?? "–"}</td>
                <td className={cn("tabular-nums", (v.candidate_counts?.[k] ?? 0) > (v.baseline_counts?.[k] ?? 0) && k !== "passed" ? "tone-danger" : "text-slate-300")}>{v.candidate_counts?.[k] ?? "–"}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <TestList title="Previously passing, now failing" ids={v.delta.regressed} danger />
      <TestList title="Missing from the candidate run" ids={v.delta.missing} danger />
      <TestList title="Newly skipped" ids={v.delta.newly_skipped} danger />
      <TestList title="Fixed" ids={v.delta.fixed} />
      {v.issues.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {v.issues.map((i, n) => <li key={n} className={i.blocking ? "tone-danger" : "tone-warning"}>{i.blocking ? "Blocking: " : "Note: "}{i.detail}</li>)}
        </ul>
      )}
      <p className="mt-2 text-[11px] text-slate-500">Run on an isolated copy{v.runner ? ` (${v.runner})` : ""}{v.duration ? `, ${v.duration}s` : ""}, based on code v{v.base_code_version}. A passing collection is not proof that the tests pass; passing tests are not proof that every requirement is met.</p>
    </section>
  );
}

function TestList({ title, ids, danger }: { title: string; ids: string[]; danger?: boolean }) {
  if (!ids.length) return null;
  return (
    <details className="mt-2 text-xs" open={danger}>
      <summary className={cn("cursor-pointer", danger ? "tone-danger" : "text-slate-300")}>{title}: {ids.length}</summary>
      <ul className="mt-1 max-h-32 overflow-auto pl-4 font-mono text-[11px] text-slate-400">{ids.slice(0, 40).map((t) => <li key={t}>{t}</li>)}</ul>
    </details>
  );
}

/** Every repair Wingman proposed, with its validation and whether it was applied; restore puts back the files it
 *  replaced (refused when they changed since). */
export function RepairHistory({ projectId, tick, busy, onError }: { projectId: string; tick: number; busy: boolean; onError: (m: string | null) => void }) {
  const items = useRemote<RepairRecord[]>(() => api.repairs(projectId), tick).data ?? [];
  if (!items.length) return null;
  return (
    <details className="mb-6 rounded-xl bg-[var(--surface)] px-4 py-3 ring-1 ring-inset ring-[var(--line)]">
      <summary className="flex cursor-pointer items-center gap-2 text-sm font-semibold text-slate-100">
        <History className="size-4 text-slate-500" aria-hidden /> Repair history <span className="text-xs font-normal text-slate-500">{items.length} proposal{items.length === 1 ? "" : "s"}</span>
      </summary>
      <ul className="mt-3 space-y-2">
        {items.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone={r.status === "applied" ? "emerald" : r.status === "rejected" || r.status === "superseded" ? "slate" : "amber"}>{r.restored ? "applied, restored" : r.status ?? (r.applied ? "applied" : "proposed")}</Badge>
            {r.validation && <Badge tone={REPAIR_OUTCOME[r.validation.outcome].tone}>{REPAIR_OUTCOME[r.validation.outcome].label}</Badge>}
            {r.override_reason && <Badge tone="rose">override</Badge>}
            <span className="min-w-0 flex-1 text-slate-300">{r.summary} <span className="font-mono text-slate-500">({r.files.join(", ") || "no files"})</span></span>
            {r.applied && !r.restored && (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void (async () => {
                onError(null);
                try { await api.restoreRepair(projectId, r.id); } catch (e) { onError(e instanceof Error ? e.message : String(e)); }
              })()}>
                <RotateCcw className="size-3.5" aria-hidden /> Restore the files before it
              </Button>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
