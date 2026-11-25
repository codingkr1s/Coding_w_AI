import { CircleCheck, CircleCheckBig, History, Lightbulb, Loader2, MessageSquarePlus, RefreshCcw, Shapes, ShieldAlert, Wrench } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import { SemanticChanges } from "./BlueprintView";
import { blockerLines, pluralize, reviewState } from "../lib/designReview";
import { architectureStage, revisionLabel, type ArchitectureStage } from "../lib/architecture";
import type { CompareResponse, DesignModel, HistoryEntry } from "../lib/types";
import { DesignReviewPanel } from "./DesignReviewPanel";
import { DiagramViewer } from "./DiagramViewer";
import { GateDialog } from "./GateDialog";
import { CodeUpdateBanner } from "./CodeUpdateBanner";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

export function DesignView({ state, actions, selected, onSelect, goto, initialTab }: ViewProps & { initialTab?: string }) {
  const [tab, setTab] = useState(initialTab ?? "use-cases");
  const [sequence, setSequence] = useState<string | null>(null);
  const [gate, setGate] = useState(false);
  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);

  const meta = state.meta!;
  const design = state.design;
  const model = design?.model;
  const status = meta.phases.design.status;

  if (!design || !model) {
    return status === "active" ? (
      <EmptyState icon={<Loader2 className="size-5 animate-spin" />} title="The Architect is designing">
        Use cases, classes, sequences, components and deployment, all in one model. The Design Reviewer checks it next.
      </EmptyState>
    ) : (
      <EmptyState icon={<Shapes className="size-5" />} title="No design yet">
        Approve the requirements and the Software Architect turns them into a UML design.
      </EmptyState>
    );
  }

  const review = design.review;
  const quality = design.quality;
  // Counts come from the live re-check (quality), not only from the stored report, so a repair shows at once.
  const errors = quality?.blocking ?? review?.findings.filter((f) => f.severity === "error").length ?? 0;
  const warnings = quality ? quality.groups.filter((g) => g.severity === "warning").reduce((n, g) => n + g.finding_ids.length, 0)
    : review?.findings.filter((f) => f.severity === "warning").length ?? 0;
  const gateState = reviewState(quality, status);
  const lastResult = [...state.chat].reverse().find((m) => m.agent === "system" && m.kind === "notice"
    && (Array.isArray(m.payload?.repairs) || Array.isArray(m.payload?.still_open)) && /^(Applied|Re-checked|The Architect returned)/.test(m.text))?.text ?? null;
  const stage = architectureStage(tab);
  const versions = state.history.filter((h) => h.artefact === "design").sort((a, b) => b.version - a.version);
  const current = versions.find((h) => h.version === design.version);
  const approvedVersion = meta.approved_versions?.design ?? 0;
  const goStage = (s: ArchitectureStage) => setTab(s === "explore" ? (["review", "revisions"].includes(tab) ? "use-cases" : tab) : s);
  const sequences = design.views.filter((v) => v.kind === "sequence");
  const activeSequence = sequences.find((v) => v.name === sequence) ?? sequences[0];
  const view = tab === "sequences" ? activeSequence : design.views.find((v) => v.name === tab);

  const tabs = [
    { id: "use-cases", label: "Use cases", count: model.use_cases.length },
    { id: "classes", label: "Classes", count: model.classes.length },
    { id: "sequences", label: "Sequences", count: model.sequences.length },
    { id: "components", label: "Components", count: model.components.length },
    { id: "deployment", label: "Deployment", count: model.deployment.length },
    { id: "decisions", label: "Decisions", count: model.decisions.length },
  ];

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        code="P2 · P3"
        title="Architecture"
        subtitle={`Design v${design.version}${current ? ` · ${revisionLabel(current, approvedVersion)}` : ""}. One model, many views: every diagram is generated from it, so the diagrams always agree.`}
        status={status}
        version={design.version}
        actions={
          gateState.primary === "resolve" ? (
            <>
              <Button variant="ghost" onClick={() => setGate(true)} disabled={state.busy}>
                Approve with override…
              </Button>
              <Button variant="primary" onClick={() => setTab("review")} disabled={state.busy && tab === "review"} aria-pressed={tab === "review" ? true : undefined}>
                <Wrench className="size-4" /> Resolve design issues
              </Button>
            </>
          ) : gateState.primary === "approve" ? (
            <Button variant="primary" onClick={() => setGate(true)} disabled={state.busy}>
              <CircleCheckBig className="size-4" /> Approve design
            </Button>
          ) : null
        }
      />

      {status === "approved" && <CodeUpdateBanner alignment={state.alignment} projectId={meta.id} busy={state.busy} goto={goto} />}

      {gateState.primary === "resolve" && (
        <Banner tone="rose" icon={<ShieldAlert className="mt-0.5 size-4 shrink-0" />}>
          <span>
            Approval is blocked: {pluralize(gateState.blocking, "blocking finding")} from{" "}
            {pluralize(gateState.blockingGroups, "root cause")}. The code would be generated from an inconsistent design.{" "}
            {tab !== "review" && (
              <button className="underline underline-offset-2" onClick={() => setTab("review")}>Show the issues</button>
            )}
          </span>
        </Banner>
      )}

      {status === "stale" && (
        <Banner tone="rose" icon={<RefreshCcw className="mt-0.5 size-4 shrink-0" />}>
          <div className="flex items-center justify-between gap-4">
            <span>The requirements changed after this design was made. The Architect can carry the changes over.</span>
            <Button size="sm" onClick={actions.propagate} disabled={state.busy}>
              Update design now
            </Button>
          </div>
        </Banner>
      )}

      <Overview model={model} />

      {/* One workspace for P2 (design) and P3 (refinement): explore the model, review and refine it, compare revisions.
          The two phases and their approvals stay separate in the backend; this is one place to work on them. */}
      <div role="tablist" aria-label="Architecture" className="mb-4 grid grid-cols-3 gap-1 rounded-xl bg-[var(--surface-2)] p-1 ring-1 ring-inset ring-[var(--line)] sm:inline-grid sm:w-auto">
        {([
          ["explore", "Explore design", <Shapes key="i" className="size-4" aria-hidden />],
          ["review", "Review & refine", <ShieldAlert key="i" className="size-4" aria-hidden />],
          ["revisions", "Revisions", <History key="i" className="size-4" aria-hidden />],
        ] as const).map(([id, label, icon]) => (
          <button key={id} role="tab" aria-selected={stage === id} onClick={() => goStage(id)}
            className={cn("inline-flex items-center justify-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
              stage === id ? "bg-[var(--surface)] text-slate-100 shadow-sm ring-1 ring-[var(--line-strong)]" : "text-slate-400 hover:text-slate-200")}>
            {icon}<span className="max-sm:sr-only">{label}</span>
            {id === "review" && errors > 0 && <Badge tone="rose">{errors}</Badge>}
            {id === "review" && !errors && warnings > 0 && <Badge tone="amber">{warnings}</Badge>}
            {id === "review" && review && !errors && !warnings && <CircleCheck className="size-3.5 text-emerald-400" aria-label="no findings" />}
            {id === "revisions" && versions.length > 1 && <span className="text-xs text-slate-500">{versions.length}</span>}
          </button>
        ))}
      </div>

      {stage === "explore" && (
        <div className="mb-4 flex flex-wrap items-center gap-1 border-b border-[var(--line)]">
          {tabs.map((t) => (
            <TabButton key={t.id} active={tab === t.id} onClick={() => setTab(t.id)}>
              {t.label} <span className="text-slate-500">{t.count}</span>
            </TabButton>
          ))}
        </div>
      )}

      {tab === "sequences" && sequences.length > 1 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {sequences.map((v) => (
            <button
              key={v.name}
              onClick={() => setSequence(v.name)}
              className={cn(
                "rounded-full px-3 py-1 text-xs ring-1 transition",
                v.name === activeSequence?.name
                  ? "bg-indigo-500/20 text-indigo-100 ring-indigo-400/40"
                  : "bg-white/[0.03] text-slate-400 ring-white/10 hover:text-slate-200",
              )}
            >
              {v.title}
            </button>
          ))}
        </div>
      )}

      {tab === "decisions" && <Decisions model={model} onSelect={onSelect} />}
      {tab === "revisions" && <Revisions projectId={meta.id} versions={versions} approved={approvedVersion} current={design.version} onSelect={onSelect} />}
      {tab === "review" && (
        <DesignReviewPanel
          projectId={meta.id}
          tick={state.tick}
          review={review}
          quality={quality}
          trace={state.trace}
          busy={state.busy}
          busyLabel={state.busyLabel}
          lastResult={lastResult}
          onSelect={onSelect}
          onRepair={(ids) => void actions.repairDesign(ids)}
          onAskArchitect={(keys) => void actions.fixDesign(keys)}
          designVersion={meta.versions.design ?? 0}
          onRereview={() => void actions.rereviewDesign()}
        />
      )}
      {tab === "review" && (
        <RequestChange approved={status === "approved"} busy={state.busy} projectId={meta.id}
          onSend={(text) => void actions.sendMessage(text)} onOpenChange={(id) => {
            try { sessionStorage.setItem("wingman-open-change", id); } catch { /* ignore */ }
            goto("changes");
          }} />
      )}
      {view && !["decisions", "review", "revisions"].includes(tab) && (
        <DiagramViewer projectId={meta.id} view={view} version={design.version} selected={selected} onSelect={onSelect} />
      )}
      {gate && (
        <GateDialog
          info={{
            title: `Approve design v${design.version}?`,
            action: `Approve design v${design.version}`,
            happens: meta.versions.code
              ? "This version becomes the contract for the code. If the code was built from an older design, Wingman opens one tracked code update in Changes (no AI call, no file written). There you request a focused diff for only the affected files and approve it; full regeneration is not needed."
              : "This version becomes the contract for the code: the Developer implements exactly these classes and signatures in P4.",
            changes: [`${model.classes.length} classes, ${model.use_cases.length} use cases, ${model.sequences.length} sequences, ${model.decisions.length} decisions`],
            verified: [
              `Rule checks: ${errors} error(s), ${warnings} warning(s)`,
              ...(review?.findings.some((f) => f.source === "llm") ? ["AI design review ran on this version"] : []),
            ],
            notVerified: ["Behaviour: nothing is implemented or tested yet", ...(review?.findings.some((f) => f.source === "llm") ? [] : ["No AI review for this version (rule checks only)"])],
            undo: "You can change the design later (chat or Change Studio). Every version stays in the history.",
            blockers: quality ? blockerLines(quality) : review?.findings.filter((f) => f.severity === "error").map((f) => f.message) ?? [],
            blockerCount: errors,
            risk: "Approving anyway makes this inconsistent design the contract for the code: the Developer implements it as it is, and the problems reappear as wrong or failing code.",
          }}
          onCancel={() => setGate(false)}
          onConfirm={(reason) => {
            setGate(false);
            void actions.approve("design", reason);
          }}
        />
      )}
    </div>
  );
}

/**
 * Refinement (P3) in the words of the developer. Before the design is approved, the Architect revises it directly: a
 * new version, re-checked by the reviewer. After approval the design is the contract for the code, so a change becomes
 * a plan in the Change Studio with its impact and its own approvals. Both send exactly one explicit request.
 */
function RequestChange({ approved, busy, projectId, onSend, onOpenChange }: { approved: boolean; busy: boolean; projectId: string; onSend: (text: string) => void; onOpenChange: (id: string) => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const submit = async () => {
    setError(null);
    if (!approved) {
      onSend(text.trim());
      setText("");
      setSent(true);
      return;
    }
    try {
      const plan = await api.createChange(projectId, "design", text.trim());
      onOpenChange(plan.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Card className="mt-6 p-4">
      <label htmlFor="refine-text" className="flex items-center gap-2 text-sm font-medium text-slate-100">
        <MessageSquarePlus className="size-4 text-[var(--accent)]" aria-hidden /> Request a change to the architecture
      </label>
      <p className="mt-1 text-xs text-slate-500">
        {approved
          ? "This design is approved and is the contract for the code. Your request becomes a change plan: Wingman shows its impact on code and tests, and nothing is applied before you approve it."
          : "The Architect revises the current design (a new version; the reviewer checks it again). You review the revision here before approving the design."}
      </p>
      <div className="mt-2 flex flex-col gap-2 sm:flex-row">
        <textarea id="refine-text" rows={2} value={text} onChange={(e) => { setText(e.target.value); setSent(false); }}
          placeholder="e.g. Make the shipping provider a replaceable adapter behind an interface."
          className="min-h-16 flex-1 resize-y rounded-lg bg-[var(--surface)] px-3 py-2 text-sm text-slate-100 ring-1 ring-inset ring-[var(--line-strong)] outline-none placeholder:text-slate-500 focus:ring-2 focus:ring-[var(--accent)]" />
        <Button className="sm:self-end" variant="secondary" disabled={busy || text.trim().length < 3} onClick={() => void submit()}>
          {approved ? "Plan this change" : "Ask the Architect"}
        </Button>
      </div>
      <p className="mt-1.5 text-[11px] text-slate-500">One AI request. {sent ? "Sent: the revision appears here as a new version when it is ready." : ""}</p>
      {error && <p role="alert" className="mt-1 text-sm tone-danger">{error}</p>}
    </Card>
  );
}

/** The design versions, newest first, and what changed between a version and the one before it. */
function Revisions({ projectId, versions, approved, current, onSelect }: { projectId: string; versions: HistoryEntry[]; approved: number; current: number; onSelect: (ref: string) => void }) {
  const [picked, setPicked] = useState<number>(current);
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setResult(null);
    setError(null);
    if (picked <= 1) return;
    api.compare(projectId, "design", picked - 1, picked).then(setResult).catch((e: Error) => setError(e.message));
  }, [projectId, picked]);
  if (!versions.length) return <p className="text-sm text-slate-500">No earlier versions.</p>;
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
      <ol className="space-y-1.5" aria-label="Design versions">
        {versions.map((h) => (
          <li key={h.version}>
            <button onClick={() => setPicked(h.version)} aria-current={picked === h.version ? "true" : undefined}
              className={cn("w-full rounded-lg px-3 py-2 text-left text-sm ring-1 ring-inset", picked === h.version ? "bg-[var(--accent-soft)] ring-[var(--accent)]/30" : "ring-[var(--line)] hover:bg-[var(--surface-2)]")}>
              <span className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-400">v{h.version}</span>
                <span className="text-slate-200">{revisionLabel(h, approved)}</span>
                {h.version === current && <Badge tone="indigo">current</Badge>}
              </span>
              {h.summary && <span className="mt-0.5 line-clamp-2 block text-xs text-slate-500">{h.summary}</span>}
            </button>
          </li>
        ))}
      </ol>
      <Card className="p-4">
        {picked <= 1 ? (
          <p className="text-sm text-slate-400">Version 1 is the Architect's original design; there is nothing before it to compare with.</p>
        ) : error ? (
          <p className="text-sm tone-danger">{error}</p>
        ) : !result ? (
          <Loader2 className="size-4 animate-spin text-slate-500" aria-label="Comparing" />
        ) : (
          <>
            <h3 className="text-sm font-medium text-slate-100">v{picked - 1} → v{picked}</h3>
            {result.changes && result.changes.length > 0 && <div className="mt-3"><SemanticChanges changes={result.changes} onSelect={onSelect} /></div>}
            <details className="mt-3">
              <summary className="cursor-pointer text-xs font-medium text-slate-400">Technical details: element ids</summary>
            {(["added", "changed", "removed"] as const).map((k) => (
              <div key={k} className="mt-3">
                <div className="mb-1 text-xs font-medium capitalize text-slate-400">{k} ({result.diff[k].length})</div>
                <div className="flex flex-wrap gap-1">
                  {result.diff[k].length ? result.diff[k].map((ref) => <RefChip key={ref} id={ref} onSelect={k === "removed" ? undefined : onSelect} />) : <span className="text-xs text-slate-500">none</span>}
                </div>
              </div>
            ))}
            {(result.relationships.added.length > 0 || result.relationships.removed.length > 0) && (
              <p className="mt-3 text-xs text-slate-400">Relationships: {result.relationships.added.length} added, {result.relationships.removed.length} removed.</p>
            )}
            </details>
          </>
        )}
      </Card>
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm transition",
        active ? "border-indigo-400 text-white" : "border-transparent text-slate-400 hover:text-slate-200",
      )}
    >
      {children}
    </button>
  );
}

function Overview({ model }: { model: DesignModel }) {
  const stack = model.tech_stack;
  return (
    <Card className="mb-6 flex flex-wrap items-center gap-x-6 gap-y-3 px-5 py-4">
      <div className="min-w-0">
        <div className="text-base font-semibold text-white">{model.system_name}</div>
        <div className="text-sm text-slate-400">{model.architecture_style}</div>
      </div>
      <div className="ml-auto flex flex-wrap gap-1.5">
        <Badge tone="indigo">{stack.language}</Badge>
        <Badge tone="violet">{stack.interface}</Badge>
        {stack.frameworks.map((f) => (
          <Badge key={f}>{f}</Badge>
        ))}
        <Badge tone="teal">{stack.persistence}</Badge>
      </div>
    </Card>
  );
}

function Decisions({ model, onSelect }: { model: DesignModel; onSelect: (ref: string) => void }) {
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      {model.decisions.map((d) => (
        <Card key={d.id} className="p-4">
          <div className="flex items-center gap-2">
            <RefChip id={d.id} onSelect={onSelect} />
            <h3 className="font-medium text-slate-100">{d.title}</h3>
          </div>
          <p className="mt-2 text-sm text-slate-300">{d.decision}</p>
          <p className="mt-2 flex gap-2 text-sm text-slate-400">
            <Lightbulb className="mt-0.5 size-4 shrink-0 text-amber-400/80" />
            {d.rationale}
          </p>
          {d.alternatives.length > 0 && (
            <div className="mt-3 text-xs text-slate-500">
              <div className="mb-1 font-medium text-slate-400">Alternatives considered</div>
              <ul className="space-y-0.5">
                {d.alternatives.map((a, i) => (
                  <li key={i}>• {a}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-1">
            {d.requirement_ids.map((r) => (
              <RefChip key={r} id={r} onSelect={onSelect} />
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}
