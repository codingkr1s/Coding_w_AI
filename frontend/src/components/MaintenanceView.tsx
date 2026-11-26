import { AlertTriangle, ArrowLeftRight, Check, Clock, Radar, Send, Wand2, Wrench } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { driftState } from "../lib/alignment";
import { api } from "../lib/api";
import type { ChangeEntry, ImpactResult } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { DiffView } from "./CodeBlock";
import { CodeUpdateBanner, openChange } from "./CodeUpdateBanner";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip, SectionTitle, timeAgo } from "./ui";
import type { ViewProps } from "./Workspace";

const SEVERITY = { error: "rose", warning: "amber", info: "slate" } as const;
const KIND = {
  missing_class: "Class missing in code",
  extra_class: "Class only in code",
  missing_method: "Method missing in code",
  extra_method: "Method only in code",
  signature_changed: "Signature differs",
  base_changed: "Inheritance differs",
  enum_changed: "Enum values differ",
  file_edited: "File edited by hand",
  syntax_error: "Syntax error",
} as Record<string, string>;

export function MaintenanceView({ state, actions, selected, onSelect, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.maintenance;
  const { data } = useRemote(() => api.maintenance(projectId), state.tick);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [resolveError, setResolveError] = useState<string | null>(null);
  const openStudio = (kind: string) => {
    try {
      sessionStorage.setItem("wingman-new-change", kind);
    } catch {
      /* ignore */
    }
    goto("changes");
  };
  const resolveTracked = async () => {
    setResolveError(null);
    try {
      const plan = await api.createChange(projectId, "code", "Reconcile the differences between design and code.");
      try {
        sessionStorage.setItem("wingman-open-change", plan.id);
      } catch {
        /* ignore */
      }
      goto("changes");
    } catch (e) {
      setResolveError((e as Error).message);
    }
  };
  const [seed, setSeed] = useState("");
  const [impact, setImpact] = useState<ImpactResult | null>(null);
  const [impactError, setImpactError] = useState<string | null>(null);

  const drift = data?.drift ?? null;
  const items = drift?.items.filter((i) => i.kind !== "file_edited") ?? [];
  // The stored scan is only shown as current when it compared the current design and code versions.
  const driftNow = driftState(data?.alignment ?? state.alignment);
  const actionable = items.filter((i) => i.severity !== "info");
  const proposal = data?.proposal && !data.proposal.applied && data.proposal.kind === "sync_code"
    && data.proposal.status !== "rejected" && data.proposal.status !== "superseded" ? data.proposal : null;

  useEffect(() => {
    setChosen(new Set(actionable.map((i) => i.element)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drift?.scanned_at]);

  const toggle = (element: string) =>
    setChosen((prev) => {
      const next = new Set(prev);
      if (next.has(element)) next.delete(element);
      else next.add(element);
      return next;
    });

  const accept = [...chosen];
  const hasCode = state.meta!.phases.code.status !== "locked" && state.meta!.phases.code.status !== "active";

  const runImpact = async () => {
    setImpactError(null);
    try {
      setImpact(await api.impact(projectId, seed.split(/[\s,]+/).filter(Boolean)));
    } catch (e) {
      setImpactError((e as Error).message);
    }
  };

  if (!hasCode) {
    return (
      <div className="mx-auto max-w-[1280px] px-6 py-6">
        <ViewHeader code="P7" title="Maintenance" subtitle="Keep requirements, design, code and tests consistent as things change." status={phase.status} />
        <EmptyState icon={<Wrench className="size-5" />} title="Generate code first">
          Once code exists, Wingman watches it for drift against the design and propagates requirement changes through every artefact.
        </EmptyState>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        code="P7"
        title="Maintenance"
        subtitle="Change requests with impact preview, drift between design and code, and reconciliation in either direction."
        status={phase.status}
        actions={
          <Button disabled={state.busy} onClick={() => void actions.call(() => api.scanDrift(projectId))}>
            <Radar className="size-4" /> Scan for drift
          </Button>
        }
      />

      <CodeUpdateBanner alignment={state.alignment} projectId={projectId} busy={state.busy} goto={goto} />

      <Card className="mb-5 p-4">
        <SectionTitle>Change something</SectionTitle>
        <p className="mb-3 text-sm text-slate-400">
          Every change goes through the Change Studio: Wingman shows what it affects, proposes the edits as diffs, and verifies the result with the tests. Nothing is applied before you approve.
        </p>
        <div className="flex flex-wrap gap-2">
          {/* one primary action per screen: drift to resolve takes precedence over a new request */}
          <Button variant={actionable.length > 0 || (drift?.edited_files.length ?? 0) > 0 ? "secondary" : "primary"} onClick={() => openStudio("requirement")}><Send className="size-4" aria-hidden /> Request a feature or requirement change</Button>
          <Button onClick={() => openStudio("bug")}>Report a bug</Button>
          <Button onClick={() => openStudio("design")}>Change the design</Button>
        </div>
        <NextSteps state={state} goto={goto} />
      </Card>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-2">
          <SectionTitle>
            Design ↔ code differences {drift && <span className="font-normal text-slate-500">· scanned {timeAgo(drift.scanned_at)}</span>}
          </SectionTitle>
          {!drift && <p className="text-sm text-slate-500">No scan yet.</p>}
          {drift && !driftNow.current && (
            <Banner tone="amber" icon={<Radar className="mt-0.5 size-4 shrink-0" />}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span>{driftNow.text}</span>
                <Button size="sm" disabled={state.busy} onClick={() => void actions.call(() => api.scanDrift(projectId))}>Scan now (no AI)</Button>
              </div>
            </Banner>
          )}
          {drift && driftNow.current && actionable.length === 0 && items.length === 0 && (
            <Banner tone="sky" icon={<Check className="size-4" />}>
              {driftNow.text}
            </Banner>
          )}
          {drift && drift.edited_files.length > 0 && (
            <p className="mb-3 text-xs text-amber-300">
              Edited by hand since generation: <span className="font-mono">{drift.edited_files.join(", ")}</span>
            </p>
          )}
          {items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-[11px] uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="w-8 py-2" />
                    <th>Difference</th>
                    <th>Design says</th>
                    <th>Code says</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((i) => (
                    <tr key={i.id} className="border-t border-white/[0.05] align-top">
                      <td className="py-2">
                        {i.severity !== "info" && (
                          <input type="checkbox" checked={chosen.has(i.element)} onChange={() => toggle(i.element)} aria-label={`Include ${i.element}`} />
                        )}
                      </td>
                      <td className="py-2 pr-3">
                        <Badge tone={SEVERITY[i.severity]}>{KIND[i.kind] ?? i.kind}</Badge>
                        <div className="mt-1 font-mono text-[12.5px] text-slate-200">{i.element}</div>
                        <div className="text-xs text-slate-500">{i.path}</div>
                      </td>
                      <td className="py-2 pr-3 font-mono text-xs text-slate-400">{i.design || "–"}</td>
                      <td className="py-2 font-mono text-xs text-slate-400">{i.code || "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {drift && <p className="mt-3 text-xs text-slate-500">{drift.note}</p>}

          {(actionable.length > 0 || (drift?.edited_files.length ?? 0) > 0) && (
            <div className="mt-4 border-t border-white/[0.06] pt-4">
              <Button variant="primary" disabled={state.busy} onClick={resolveTracked}>
                <ArrowLeftRight className="size-4" /> Resolve as a tracked change
              </Button>
              <span className="ml-2 text-xs text-slate-500">Choose which side wins, review the diff, and the tests verify the result. Restorable.</span>
              {resolveError && <p className="mt-2 text-sm text-rose-300">{resolveError}</p>}
            </div>
          )}
          {actionable.length > 0 && (
            <details className="mt-3">
              <summary className="cursor-pointer text-xs text-slate-500">Advanced: reconcile only the selected items directly</summary>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <span className="text-sm text-slate-300">Reconcile {accept.length} selected:</span>
              <Button disabled={state.busy || !accept.length} onClick={() => void actions.call(() => api.reconcile(projectId, "code_to_design", accept))}>
                <ArrowLeftRight className="size-4" /> Update design from code
              </Button>
              <span className="w-full text-xs text-slate-500 sm:w-auto">No AI call. The updated design is not approved automatically: approve it in Architecture, then the code.</span>
              <Button disabled={state.busy || !accept.length} onClick={() => void actions.call(() => api.reconcile(projectId, "design_to_code", accept))}>
                <Wand2 className="size-4" /> Update code from design
              </Button>
              <Button variant="ghost" disabled={state.busy} onClick={() => void actions.call(() => api.reconcile(projectId, "defer"))}>
                <Clock className="size-4" /> Decide later
              </Button>
            </div>
            </details>
          )}
        </Card>

        <Card className="p-4">
          <SectionTitle>Impact preview</SectionTitle>
          <p className="mb-2 text-xs text-slate-500">What would a change to these ids touch? (requirement, class or file ids)</p>
          <div className="flex gap-2">
            <input
              value={seed}
              onChange={(e) => setSeed(e.target.value)}
              placeholder="REQ-4, class:Task"
              aria-label="Ids to analyse"
              className="min-w-0 flex-1 rounded-lg bg-[var(--surface-2)] px-3 py-1.5 text-sm text-slate-100 ring-1 ring-white/10 focus:outline-none focus:ring-indigo-400/50"
            />
            <Button disabled={!seed.trim()} onClick={runImpact}>
              Analyse
            </Button>
          </div>
          {impactError && <p className="mt-2 text-xs text-rose-300">{impactError}</p>}
          {impact && (
            <div className="mt-3 space-y-3">
              <p className="text-xs text-slate-400">{impact.total} artefact(s) affected.</p>
              {Object.entries(impact.affected).map(([type, list]) => (
                <div key={type}>
                  <div className="mb-1 text-[11px] uppercase tracking-wider text-slate-500">{type}</div>
                  <div className="flex flex-wrap gap-1.5">
                    {list.map((a) => (
                      <span key={a.id} title={a.relation} className={cn(a.relation === "inferred" && "opacity-60")}>
                        <RefChip id={a.id} onSelect={onSelect} active={selected === a.id} />
                      </span>
                    ))}
                  </div>
                </div>
              ))}
              <p className="text-[11px] text-slate-500">Faded = inferred through other artefacts, not an explicit reference.</p>
            </div>
          )}
        </Card>
      </div>

      {proposal && (
        <Card className="mt-5 p-4 ring-1 ring-indigo-400/30">
          <SectionTitle>Proposed code update: {proposal.summary}</SectionTitle>
          <p className="mb-3 whitespace-pre-wrap text-sm text-slate-300">{proposal.explanation}</p>
          {Object.entries(proposal.diffs).map(([path, diff]) => (
            <div key={path} className="mb-3">
              <div className="mb-1 font-mono text-xs text-slate-500">{path}</div>
              <DiffView diff={diff} />
            </div>
          ))}
          <Button variant="primary" disabled={state.busy} onClick={() => void actions.call(() => api.applyProposal(projectId))}>
            <Wand2 className="size-4" /> Apply to the code
          </Button>
          <span className="ml-3 text-xs text-slate-500">Hand edits in these files will be overwritten. Review the diff first.</span>
        </Card>
      )}

      <Card className="mt-5 p-4">
        <SectionTitle>Change history</SectionTitle>
        {(data?.changes.length ?? 0) === 0 ? (
          <p className="text-sm text-slate-500">No recorded changes yet.</p>
        ) : (
          <ul className="space-y-3">
            {[...(data?.changes ?? [])].reverse().map((c) => (
              <ChangeRow key={c.id} c={c} />
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function ChangeRow({ c }: { c: ChangeEntry }) {
  const rows =
    c.before && c.after
      ? (Object.keys(c.after) as string[]).map((kind) => {
          const before = new Set(c.before![kind] ?? []);
          const after = new Set(c.after![kind] ?? []);
          return { kind, added: [...after].filter((x) => !before.has(x)), removed: [...before].filter((x) => !after.has(x)), total: after.size };
        })
      : [];
  return (
    <li className="rounded-lg bg-[var(--surface-2)] p-3">
      <div className="flex items-center gap-2 text-sm">
        <Badge tone="indigo">{c.kind.replace(/_/g, " ")}</Badge>
        <span className="text-slate-200">{c.summary}</span>
        <span className="ml-auto text-xs text-slate-500">{timeAgo(c.ts)}</span>
      </div>
      {rows.some((r) => r.added.length || r.removed.length) && (
        <div className="mt-2 grid gap-2 text-xs sm:grid-cols-4">
          {rows.map((r) => (
            <div key={r.kind}>
              <div className="text-slate-500">
                {r.kind} ({r.total})
              </div>
              {r.added.map((x) => (
                <div key={x} className="font-mono text-emerald-300">
                  + {x}
                </div>
              ))}
              {r.removed.map((x) => (
                <div key={x} className="font-mono text-rose-300">
                  − {x}
                </div>
              ))}
              {!r.added.length && !r.removed.length && <div className="text-slate-500">unchanged</div>}
            </div>
          ))}
        </div>
      )}
    </li>
  );
}

function NextSteps({ state, goto }: { state: ViewProps["state"]; goto: (view: string) => void }) {
  const p = state.meta!.phases;
  const pending = state.alignment?.pending_change;
  const steps: ReactNode[] = [];
  if (p.requirements.status === "review") steps.push("Approve the requirements (Requirements tab) so the Architect updates the design.");
  if (p.design.status === "review") steps.push(state.alignment?.code_state === "design_from_code"
    ? "Review and approve the design taken from the code (Architecture tab); then approve the code. Nothing was approved automatically."
    : "Review and approve the design (Architecture tab).");
  if (pending) {
    steps.push(<>Review the tracked code update <button className="underline underline-offset-2" onClick={() => openChange(pending.id, goto)}>{pending.id}</button> (a focused diff; no full regeneration).</>);
  } else if (p.code.status === "stale") {
    steps.push(state.alignment?.code_state === "update_required"
      ? "Create the code update for the approved design (banner above), then review its diff."
      : "The code is out of date; re-run the tests to see whether it still behaves as specified.");
  }
  if (p.tests.status === "stale") steps.push("Re-run the existing tests (Tests tab). Rewrite tests only when a requirement changed or the Tester diagnoses a test defect.");
  if (p.deploy.status === "stale") steps.push("Validate the deployment again (Deployment tab).");
  if (!steps.length) return null;
  return (
    <div className="mt-3 rounded-lg bg-amber-500/[0.07] p-3 text-xs text-amber-100 ring-1 ring-amber-400/20">
      <div className="mb-1 flex items-center gap-1.5 font-semibold">
        <AlertTriangle className="size-3.5" /> Next steps to restore consistency
      </div>
      <ol className="list-decimal pl-5">
        {steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>
    </div>
  );
}
