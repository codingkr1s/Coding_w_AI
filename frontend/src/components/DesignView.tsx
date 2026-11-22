import {
  Bot,
  CircleCheck,
  CircleCheckBig,
  Info,
  Lightbulb,
  Loader2,
  RefreshCcw,
  Shapes,
  TriangleAlert,
  Wrench,
} from "lucide-react";
import { useEffect, useState } from "react";

import { resolveRef } from "../lib/refs";
import type { DesignModel, Finding, ReviewReport, Trace } from "../lib/types";
import { DiagramViewer } from "./DiagramViewer";
import { GateDialog } from "./GateDialog";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

export function DesignView({ state, actions, selected, onSelect, initialTab }: ViewProps & { initialTab?: string }) {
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
  const errors = review?.findings.filter((f) => f.severity === "error").length ?? 0;
  const warnings = review?.findings.filter((f) => f.severity === "warning").length ?? 0;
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
        title="Design"
        subtitle="One model, many views: every diagram is generated from the same design model, so the diagrams always agree."
        status={status}
        version={design.version}
        actions={
          status === "review" && (
            <Button variant="primary" onClick={() => setGate(true)} disabled={state.busy}>
              <CircleCheckBig className="size-4" /> Approve design
            </Button>
          )
        }
      />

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

      <div className="mb-4 flex flex-wrap items-center gap-1 border-b border-white/[0.06]">
        {tabs.map((t) => (
          <TabButton key={t.id} active={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label} <span className="text-slate-500">{t.count}</span>
          </TabButton>
        ))}
        <TabButton active={tab === "review"} onClick={() => setTab("review")}>
          Review
          {errors > 0 && <Badge tone="rose">{errors}</Badge>}
          {warnings > 0 && <Badge tone="amber">{warnings}</Badge>}
          {review && !errors && !warnings && <CircleCheck className="size-3.5 text-emerald-400" />}
        </TabButton>
      </div>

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
      {tab === "review" && <ReviewPanel review={review} trace={state.trace} onSelect={onSelect} />}
      {view && !["decisions", "review"].includes(tab) && (
        <DiagramViewer projectId={meta.id} view={view} version={design.version} selected={selected} onSelect={onSelect} />
      )}
      {gate && (
        <GateDialog
          info={{
            title: `Approve design v${design.version}?`,
            action: `Approve design v${design.version}`,
            happens: meta.versions.code
              ? "This version becomes the contract for the code. If the code was built from an older design, it is marked out of date and the Change Studio can update it."
              : "This version becomes the contract for the code: the Developer implements exactly these classes and signatures in P4.",
            changes: [`${model.classes.length} classes, ${model.use_cases.length} use cases, ${model.sequences.length} sequences, ${model.decisions.length} decisions`],
            verified: [
              `Rule checks: ${errors} error(s), ${warnings} warning(s)`,
              ...(review?.findings.some((f) => f.source === "llm") ? ["AI design review ran on this version"] : []),
            ],
            notVerified: ["Behaviour: nothing is implemented or tested yet", ...(review?.findings.some((f) => f.source === "llm") ? [] : ["No AI review for this version (rule checks only)"])],
            undo: "You can change the design later (chat or Change Studio). Every version stays in the history.",
            blockers: review?.findings.filter((f) => f.severity === "error").map((f) => f.message) ?? [],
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

const SEVERITY = {
  error: { icon: TriangleAlert, color: "text-rose-400", label: "Errors" },
  warning: { icon: TriangleAlert, color: "text-amber-400", label: "Warnings" },
  info: { icon: Info, color: "text-sky-400", label: "Notes" },
};

function ReviewPanel({
  review,
  trace,
  onSelect,
}: {
  review: ReviewReport | null;
  trace: Trace | null;
  onSelect: (ref: string) => void;
}) {
  if (!review) {
    return <p className="text-sm text-slate-500">The Design Reviewer has not reviewed this design yet.</p>;
  }
  return (
    <div className="space-y-5">
      <Card className="flex items-start gap-3 p-4">
        <Bot className="mt-0.5 size-5 shrink-0 text-amber-300" />
        <div className="text-sm">
          <div className="font-medium text-slate-100">Design Reviewer</div>
          <p className="mt-0.5 text-slate-400">{review.summary}</p>
          <p className="mt-2 text-xs text-slate-500">
            Rule checks (coverage, dangling references, sequence ↔ class consistency, naming) run without an LLM; the AI
            review looks for problems that need judgement.
          </p>
        </div>
      </Card>
      {(["error", "warning", "info"] as const).map((severity) => {
        const findings = review.findings.filter((f) => f.severity === severity);
        if (!findings.length) return null;
        const { label } = SEVERITY[severity];
        return (
          <div key={severity}>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              {label} · {findings.length}
            </h3>
            <div className="space-y-2">
              {findings.map((f) => (
                <FindingRow key={f.id} finding={f} trace={trace} onSelect={onSelect} />
              ))}
            </div>
          </div>
        );
      })}
      {review.findings.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-emerald-300">
          <CircleCheck className="size-4" /> No findings: the design passed every check.
        </p>
      )}
    </div>
  );
}

function FindingRow({ finding, trace, onSelect }: { finding: Finding; trace: Trace | null; onSelect: (ref: string) => void }) {
  const { icon: Icon, color } = SEVERITY[finding.severity];
  return (
    <Card className="flex gap-3 p-3.5">
      <Icon className={cn("mt-0.5 size-4 shrink-0", color)} />
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-3">
          <p className="text-sm text-slate-200">{finding.message}</p>
          <Badge tone={finding.source === "rule" ? "slate" : "violet"}>{finding.source === "rule" ? "rule check" : "AI review"}</Badge>
        </div>
        {finding.suggestion && (
          <p className="mt-1.5 flex gap-1.5 text-xs text-slate-400">
            <Wrench className="mt-0.5 size-3 shrink-0" /> {finding.suggestion}
          </p>
        )}
        {finding.elements.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1">
            {finding.elements.map((ref) => (
              <RefChip key={ref} id={resolveRef(ref, trace)} onSelect={onSelect} />
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}
