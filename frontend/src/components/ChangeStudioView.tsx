import {
  AlertTriangle,
  Bug,
  Check,
  ChevronRight,
  ClipboardList,
  Code2,
  FlaskConical,
  GitCompareArrows,
  Loader2,
  PenLine,
  Plus,
  Shapes,
  Waypoints,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { agentMeta } from "../lib/agents";
import { api } from "../lib/api";
import { actionsFor, blockerDetail, CHANGE_STEPS, compactSteps, headline, isActive, KIND_LABEL, positionOf, statusBadge, type ChangeAction } from "../lib/changeflow";
import type { ChangeKind, ChangePlan, ChangeSuggestion, ImpactItem, Requirement } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { DiffView } from "./CodeBlock";
import { GateDialog, type GateInfo } from "./GateDialog";
import { StatusPill } from "./StatusPill";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, FIELD, RefChip, SectionTitle, timeAgo } from "./ui";
import type { ViewProps } from "./Workspace";

const KINDS: { kind: ChangeKind; icon: typeof Bug; title: string; text: string; placeholder: string; cost: string }[] = [
  {
    kind: "edit",
    icon: PenLine,
    title: "Edit code",
    text: "A direct edit of a file: a comment, a label, a message text, a rename. No architecture change. You see the exact diff before anything is written.",
    placeholder: "e.g. Add a comment at the top of main.py saying 'entry point'.",
    cost: "no AI call for comments with given text; otherwise 1 AI call limited to the named file",
  },
  {
    kind: "requirement",
    icon: ClipboardList,
    title: "Feature or requirement",
    text: "New or changed behaviour. The Analyst updates the requirements, the Architect the design; the code follows as a reviewed diff.",
    placeholder: "e.g. Users must not reserve more items than are available.",
    cost: "about 2 AI calls to analyse, 1 more for the code diff",
  },
  {
    kind: "design",
    icon: Shapes,
    title: "Architecture change",
    text: "Change classes, methods, relationships or components. All diagrams follow from the one design model.",
    placeholder: "e.g. Make the shipping provider a replaceable adapter behind an interface.",
    cost: "about 1 AI call to analyse, 1 more for the code diff",
  },
  {
    kind: "code",
    icon: Code2,
    title: "Reconcile code and design",
    text: "You edited code by hand. Wingman compares it with the design (AST) and lets you choose which side wins.",
    placeholder: "Reconcile my hand edits.",
    cost: "no AI call (deterministic); 1 call only if the code is updated from the design",
  },
  {
    kind: "bug",
    icon: Bug,
    title: "Bug fix",
    text: "Describe what goes wrong. Wingman runs the tests to reproduce it, the Tester diagnoses it and proposes a fix as a diff.",
    placeholder: "e.g. A task with an empty title is accepted.",
    cost: "the tests run without AI; diagnosis about 2–6 AI calls",
  },
  {
    kind: "tests",
    icon: FlaskConical,
    title: "Test improvement",
    text: "Wingman analyses the tests without AI (criteria without a test, untested entry point, surviving mutants) and writes new tests only for those gaps.",
    placeholder: "Close the verification gaps.",
    cost: "analysis without AI; about 1 AI call for the new tests",
  },
];

export function ChangeStudioView({ state, onSelect, selected, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const list = useRemote(() => api.changes(projectId), state.tick);
  const [current, setCurrent] = useState<string | null>(() => {
    try {
      const wanted = sessionStorage.getItem("wingman-open-change");
      if (wanted) sessionStorage.removeItem("wingman-open-change");
      return wanted;
    } catch {
      return null;
    }
  });
  const [preset] = useState<ChangeKind | null>(() => {
    try {
      const kind = sessionStorage.getItem("wingman-new-change");
      if (kind) sessionStorage.removeItem("wingman-new-change");
      return (kind as ChangeKind) || null;
    } catch {
      return null;
    }
  });
  const [creating, setCreating] = useState(!!preset);
  const plans = list.data ?? [];

  useEffect(() => {
    if (!current && !creating && plans.length) setCurrent(plans[0].id);
  }, [plans, current, creating]);

  const showForm = creating || (!list.loading && plans.length === 0);

  return (
    <div className="mx-auto max-w-[1400px] px-6 py-6">
      <ViewHeader
        title="Changes"
        subtitle="Request a change, see what it affects, review the proposed edits, approve, and watch it being verified. Nothing is applied without your approval."
        actions={
          !showForm && (
            <Button variant="primary" onClick={() => { setCreating(true); setCurrent(null); }} disabled={state.busy}>
              <Plus className="size-4" aria-hidden /> New change
            </Button>
          )
        }
      />
      <div className={cn("grid gap-5", plans.length > 0 && "lg:grid-cols-[300px_minmax(0,1fr)]")}>
        <nav aria-label="Changes" className={cn("space-y-1.5", plans.length === 0 && "hidden")}>
          {plans.length === 0 && !list.loading && <p className="px-1 text-sm text-slate-500">No changes yet.</p>}
          {plans.map((p) => (
            <button
              key={p.id}
              onClick={() => { setCurrent(p.id); setCreating(false); }}
              aria-current={current === p.id && !creating ? "true" : undefined}
              className={cn(
                "w-full rounded-lg px-3 py-2.5 text-left ring-1 ring-inset transition-colors",
                current === p.id && !creating ? "bg-[var(--accent-soft)] ring-[var(--accent)]/30" : "ring-[var(--line)] hover:bg-[var(--surface-2)]",
              )}
            >
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-500">{p.id}</span>
                <span className="text-[11px] text-slate-500">{KIND_LABEL[p.kind] ?? p.kind}</span>
                {isActive(p.status) && <Loader2 className="ml-auto size-3.5 animate-spin text-slate-500" aria-label="working" />}
              </div>
              <div className="mt-0.5 line-clamp-2 text-sm text-slate-200">{p.request}</div>
              <div className="mt-1 flex items-center gap-2 text-[11px]">
                <PlanStatus plan={p} />
                <span className="text-slate-500">{timeAgo(p.updated_at)}</span>
              </div>
            </button>
          ))}
        </nav>
        <div className="min-w-0">
          {showForm ? (
            <NewChange projectId={projectId} busy={state.busy} preset={preset} codeExists={!!state.meta!.versions.code} designExists={!!state.meta!.versions.design}
              onCreated={(id) => { setCreating(false); setCurrent(id); void list.reload(); }} onCancel={plans.length ? () => setCreating(false) : undefined} />
          ) : current ? (
            <PlanDetail key={current} projectId={projectId} changeId={current} tick={state.tick} busy={state.busy}
              requirements={state.requirements?.document?.requirements ?? []} onSelect={onSelect} selected={selected} goto={goto} />
          ) : (
            <EmptyState icon={<GitCompareArrows className="size-5" />} title="Pick a change">Select a change on the left, or start a new one.</EmptyState>
          )}
        </div>
      </div>
    </div>
  );
}

function PlanStatus({ plan }: { plan: ChangePlan }) {
  const { text, tone } = statusBadge(plan);
  return <Badge tone={tone}>{text}</Badge>;
}

const EXAMPLES = [
  "Users should be able to cancel reservations.",
  "Add a comment at the top of main.py saying 'entry point'.",
  "Fix an error when deleting an item.",
  "Make persistence a replaceable repository.",
];

/** The workflow Wingman suggests for the text, from the backend (deterministic, no AI call), debounced while typing. */
function useSuggestion(projectId: string, text: string): ChangeSuggestion | null {
  const [result, setResult] = useState<ChangeSuggestion | null>(null);
  useEffect(() => {
    const value = text.trim();
    if (value.length < 3) {
      setResult(null);
      return;
    }
    let alive = true;
    const timer = setTimeout(() => {
      api.suggestChange(projectId, value).then((r) => alive && setResult(r)).catch(() => alive && setResult(null));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [projectId, text]);
  return result;
}

function NewChange({ projectId, busy, preset, codeExists, designExists, onCreated, onCancel }: { projectId: string; busy: boolean; preset: ChangeKind | null; codeExists: boolean; designExists: boolean; onCreated: (id: string) => void; onCancel?: () => void }) {
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState<ChangeKind | null>(preset);      // an explicit choice overrides the suggestion
  const [advanced, setAdvanced] = useState(!!preset);
  const [file, setFile] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const suggestion = useSuggestion(projectId, text);
  const kind: ChangeKind = chosen ?? suggestion?.kind ?? "requirement";
  const spec = KINDS.find((k) => k.kind === kind)!;
  const unavailable = (k: ChangeKind) => (k === "code" || k === "bug" || k === "tests" || k === "edit") && !codeExists ? "needs generated code" : k === "design" && !designExists ? "needs a design" : null;
  const blocked = unavailable(kind);
  const needsText = kind !== "code" && kind !== "tests";
  const missing = kind === "edit" && !file && suggestion?.code_exists ? suggestion.missing : [];
  const unsure = !chosen && suggestion?.confidence === "low";
  const submit = async () => {
    setSending(true);
    setError(null);
    try {
      const plan = await api.createChange(projectId, kind, text.trim() || spec.placeholder, kind === "edit" ? file : "");
      onCreated(plan.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSending(false);
    }
  };
  return (
    <Card className="p-6">
      <label htmlFor="change-text" className="block text-lg font-semibold text-slate-100">What would you like to change?</label>
      <p className="mt-1 text-sm text-slate-400">Describe it in your own words: a new feature, a different behaviour, a bug, or a change to the architecture.</p>
      <textarea id="change-text" data-autofocus className={`${FIELD} mt-3 min-h-28 text-[15px]`} placeholder="e.g. Tasks should have a priority, and high-priority tasks come first." value={text}
        onChange={(e) => { setText(e.target.value); setFile(""); }} />
      {!text && (
        <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Examples">
          {EXAMPLES.map((ex) => (
            <button key={ex} onClick={() => setText(ex)} className="min-h-7 rounded-full bg-[var(--surface-2)] px-2.5 py-1 text-xs text-slate-300 ring-1 ring-inset ring-[var(--line)] hover:text-slate-100">{ex}</button>
          ))}
        </div>
      )}

      <div className="mt-4 rounded-lg bg-[var(--surface-2)] p-3 text-sm" aria-live="polite">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-slate-400">{chosen ? "You chose" : "Suggested action"}</span>
          <span className="inline-flex items-center gap-1.5 rounded-md bg-[var(--surface)] px-2 py-0.5 font-medium text-slate-100 ring-1 ring-inset ring-[var(--line)]">
            <spec.icon className="size-3.5 text-[var(--accent)]" aria-hidden /> {spec.title}
          </span>
          <button className="text-xs font-medium text-[var(--accent)] hover:underline" onClick={() => setAdvanced(!advanced)} aria-expanded={advanced}>
            {advanced ? "Hide the options" : "Choose another type"}
          </button>
        </div>
        <p className="mt-1.5 text-xs text-slate-500">
          {!chosen && suggestion ? `The request ${suggestion.reason}. ` : ""}{spec.text}
        </p>
        {unsure && <p className="mt-1.5 text-xs tone-warning">Wingman is not sure about this one. Confirm the suggestion or choose another type.</p>}
        {kind === "edit" && suggestion && suggestion.resolved.length > 0 && !file && (
          <p className="mt-1.5 text-xs tone-success">Found in the generated code: <span className="font-mono">{suggestion.resolved.join(", ")}</span></p>
        )}
        {kind === "edit" && file && <p className="mt-1.5 text-xs tone-success">File to edit: <span className="font-mono">{file}</span></p>}
        {missing.length > 0 && (
          <div className="mt-2 text-xs">
            <p className="tone-warning">{missing.join(", ")} was not found in the generated code. Nothing will be invented; pick the file you meant:</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {suggestion!.similar.map((f) => (
                <button key={f} onClick={() => setFile(f)} className="rounded-md bg-[var(--surface)] px-2 py-1 font-mono text-[11px] text-slate-300 ring-1 ring-inset ring-[var(--line-strong)] hover:text-slate-100">{f}</button>
              ))}
            </div>
          </div>
        )}
        <p className="mt-1 text-xs text-slate-500">AI cost: {spec.cost}. Nothing is applied before you approve.</p>
      </div>

      {advanced && (
        <div role="radiogroup" aria-label="Type of change" className="mt-3 grid gap-2 sm:grid-cols-2">
          {KINDS.map((k) => {
            const reason = unavailable(k.kind);
            const Icon = k.icon;
            return (
              <button key={k.kind} role="radio" aria-checked={kind === k.kind} disabled={!!reason} onClick={() => setChosen(k.kind)}
                className={cn("rounded-lg p-3 text-left ring-1 ring-inset transition-colors disabled:opacity-50",
                  kind === k.kind ? "bg-[var(--accent-soft)] ring-[var(--accent)]/40" : "ring-[var(--line-strong)] hover:bg-[var(--surface-2)]")}>
                <div className="flex items-center gap-2 text-sm font-medium text-slate-100">
                  <Icon className="size-4 text-[var(--accent)]" aria-hidden /> {k.title}
                  {reason && <span className="ml-auto text-[11px] font-normal text-slate-500">{reason}</span>}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{k.text}</p>
              </button>
            );
          })}
        </div>
      )}

      {blocked && <p className="mt-3 text-sm tone-warning">This type of change {blocked}. Choose another type or finish the earlier phases first.</p>}
      {error && <p role="alert" className="mt-2 text-sm tone-danger">{error}</p>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="primary" loading={sending} disabled={busy || (needsText && text.trim().length < 3) || !!blocked || missing.length > 0} onClick={submit}>
          {kind === "edit" ? "Prepare the edit" : "Analyse the change"} <ChevronRight className="size-4" aria-hidden />
        </Button>
        {onCancel && <Button variant="ghost" onClick={onCancel}>Cancel</Button>}
        {busy && <span className="text-xs text-slate-500">The agents are busy with another step.</span>}
      </div>
    </Card>
  );
}

function PlanDetail({ projectId, changeId, tick, busy, requirements, onSelect, selected, goto }: {
  projectId: string; changeId: string; tick: number; busy: boolean; requirements: Requirement[];
  onSelect: (id: string) => void; selected: string | null; goto: (view: string) => void;
}) {
  const { data: plan, error } = useRemote(() => api.change(projectId, changeId), tick);
  const [pending, setPending] = useState<ChangeAction | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [picker, setPicker] = useState<"file" | "kind" | null>(null);

  if (error) return <Banner tone="rose" icon={<AlertTriangle className="size-4" />}>{error}</Banner>;
  if (!plan) return <div className="grid h-40 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>;

  const pos = positionOf(plan);
  const head = headline(plan);
  const actions = actionsFor(plan);
  const retarget = async (kind: ChangeKind, file = "") => {
    setActionError(null);
    try {
      await api.retargetChange(projectId, plan.id, kind, file);
      setPicker(null);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
  };

  const perform = async (action: ChangeAction) => {
    setActionError(null);
    try {
      if (action.id === "approve") await api.approveChange(projectId, plan.id, action.resolution);
      else if (action.id === "approve-code") await api.approveChangeCode(projectId, plan.id);
      else if (action.id === "reject") await api.rejectChange(projectId, plan.id);
      else if (action.id === "reanalyze") await api.reanalyzeChange(projectId, plan.id, action.fresh);
      else if (action.id === "repair") await api.repairChange(projectId, plan.id);
      else if (action.id === "restore") await api.restoreChange(projectId, plan.id);
      else if (action.id === "open") goto(action.view);
      else if (action.id === "pick-file") setPicker(picker === "file" ? null : "file");
      else if (action.id === "choose-kind") setPicker(picker === "kind" ? null : "kind");
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-4">
      <Card className="p-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-sm text-slate-500">{plan.id}</span>
          <Badge tone="slate">{KIND_LABEL[plan.kind] ?? plan.kind}</Badge>
          <PlanStatus plan={plan} />
          {plan.source === "chat" && <Badge tone="indigo">from the chat</Badge>}
          <span className="ml-auto text-xs text-slate-500" title="AI calls spent on this change (cached answers cost nothing)">
            {plan.llm_calls} AI call{plan.llm_calls === 1 ? "" : "s"}{plan.llm_cached ? ` · ${plan.llm_cached} from cache` : ""}
          </span>
        </div>
        <blockquote className="mt-3 border-l-2 border-[var(--accent)]/50 pl-3 text-[15px] text-slate-100">{plan.request}</blockquote>
        {plan.intent_reason && <p className="mt-1.5 pl-3.5 text-xs text-slate-500">{plan.intent_reason}</p>}
        <Stepper current={pos.current} state={pos.state} />
        <div role="status" className={cn("mt-4 flex items-start gap-2 rounded-lg px-3 py-2.5 text-sm ring-1 ring-inset",
          head.needsYou ? "bg-amber-500/[0.08] text-amber-100 ring-amber-400/30" : "bg-[var(--surface-2)] text-slate-200 ring-[var(--line)]")}>
          {isActive(plan.status) ? <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin" aria-hidden /> : head.needsYou ? <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden /> : <Check className="mt-0.5 size-4 shrink-0" aria-hidden />}
          <span>{head.text}</span>
        </div>
        {blockerDetail(plan) && <p className={cn("mt-2 text-sm", plan.blocker ? "text-slate-300" : "text-rose-300")}>{blockerDetail(plan)}</p>}
        {actionError && <p role="alert" className="mt-2 text-sm text-rose-300">{actionError}</p>}
        {actions.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {actions.map((a, i) => (
              <Button key={i} variant={"primary" in a && a.primary ? "primary" : a.id === "restore" || (a.id === "reject" && !plan.blocker) ? "ghost" : "secondary"}
                disabled={busy && a.id !== "open"} aria-expanded={a.id === "pick-file" ? picker === "file" : a.id === "choose-kind" ? picker === "kind" : undefined}
                onClick={() => (["reanalyze", "open", "pick-file", "choose-kind"].includes(a.id) || (a.id === "reject" && plan.blocker) ? perform(a) : setPending(a))}>
                {a.label}
              </Button>
            ))}
            {plan.impact.length > 0 && (
              <Button variant="ghost" onClick={() => { try { sessionStorage.setItem("wingman-overlay", plan.id); } catch { /* ignore */ } goto("blueprint"); }}>
                <Waypoints className="size-4" /> Show impact in the Blueprint
              </Button>
            )}
          </div>
        )}
        {picker === "file" && <FilePicker plan={plan} busy={busy} onPick={(f) => retarget("edit", f)} />}
        {picker === "kind" && <KindPicker current={plan.kind} busy={busy} onPick={(k) => retarget(k)} />}
      </Card>

      {plan.understanding && (
        <Card className="p-5">
          <SectionTitle>What Wingman understood</SectionTitle>
          <p className="whitespace-pre-line text-sm leading-relaxed text-slate-300">{plan.understanding}</p>
        </Card>
      )}

      {plan.risks.length > 0 && (
        <Banner tone="amber" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" />}>
          <div className="font-medium">{plan.status === "awaiting_approval" || plan.status === "awaiting_code_approval" ? "Check before approving" : "Risks noted during the analysis"}</div>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{plan.risks.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </Banner>
      )}

      {plan.impact.length > 0 && <ImpactCard items={plan.impact} onSelect={onSelect} selected={selected} files={plan.affected_files} tests={plan.tests_to_run} toWrite={plan.tests_to_write} />}

      <RequirementChanges plan={plan} current={requirements} />
      <DesignChanges plan={plan} onSelect={onSelect} selected={selected} />
      <CodeFindings plan={plan} />

      {(plan.code_changes?.length ?? 0) > 0 && (
        <Card className="p-5">
          <SectionTitle>{plan.kind === "edit" ? "Proposed edit" : `Proposed code changes (${plan.code_changes!.length})`}</SectionTitle>
          {plan.kind === "edit" && (
            <p className="mb-3 text-sm text-slate-400">
              {plan.edit_mode === "deterministic" ? "Prepared without AI from your request." : "Prepared by the Developer, limited to the file you named."} Computed against the current file; if the file changes before you apply it, nothing is written.
            </p>
          )}
          {plan.code_note && <p className="mb-3 text-sm text-slate-400">{plan.code_note}</p>}
          <div className="space-y-4">
            {plan.code_changes!.map((c) => (
              <div key={c.path}>
                <div className="mb-1.5 flex items-center gap-2 text-sm">
                  <span className="font-mono text-slate-200">{c.path}</span>
                  {c.new_file && <Badge tone="emerald">new file</Badge>}
                  {c.hand_edited && plan.kind !== "edit" && <Badge tone="amber">contains your hand edits: they are replaced</Badge>}
                </div>
                <DiffView diff={c.diff} />
              </div>
            ))}
          </div>
        </Card>
      )}

      {plan.verification && <VerificationCard plan={plan} />}

      <Card className="p-5">
        <SectionTitle>Timeline</SectionTitle>
        <ol className="space-y-2.5">
          {compactSteps(plan.steps).map(({ step: s, repeats }, i) => {
            const agent = s.actor.startsWith("tool:") ? null : agentMeta(s.actor);
            return (
              <li key={i} className="flex gap-3 text-sm">
                <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", s.status === "failed" ? "bg-rose-500" : s.status === "warning" ? "bg-amber-500" : s.status === "info" ? "bg-slate-500" : "bg-emerald-500")} aria-hidden />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className={cn("text-xs font-medium", agent ? agent.label : "text-slate-400")}>{agent ? agent.short : s.actor.replace("tool:", "tool · ")}</span>
                    <span className="text-slate-200">{s.action}</span>
                    {repeats > 1 && <span className="rounded bg-[var(--surface-2)] px-1.5 text-[11px] text-slate-400">{repeats}×</span>}
                    <span className="ml-auto text-[11px] text-slate-500">{new Date(s.ts * 1000).toLocaleTimeString()}</span>
                  </div>
                  {s.detail && <p className="mt-0.5 whitespace-pre-line text-xs leading-relaxed text-slate-400">{s.detail}</p>}
                </div>
              </li>
            );
          })}
        </ol>
      </Card>

      {pending && (
        <GateDialog info={gateFor(plan, pending)} onCancel={() => setPending(null)} onConfirm={() => { const a = pending; setPending(null); void perform(a); }} />
      )}
    </div>
  );
}

function Stepper({ current, state }: { current: number; state: string }) {
  return (
    <ol className="mt-4 grid grid-cols-2 gap-1.5 sm:grid-cols-5" aria-label="Progress of this change">
      {CHANGE_STEPS.map((step, i) => {
        const done = i < current || (i === current && state === "done");
        const here = i === current && state !== "done";
        const failed = here && (state === "failed" || state === "stopped");
        return (
          <li key={step} aria-current={here ? "step" : undefined}
            className={cn("rounded-md px-2 py-1.5 text-xs ring-1 ring-inset",
              done ? "bg-emerald-500/10 text-emerald-300 ring-emerald-400/25" : failed ? "bg-rose-500/10 text-rose-300 ring-rose-400/25"
                : here ? "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/30" : "text-slate-500 ring-[var(--line)]")}>
            <span className="flex min-w-0 items-center gap-1 truncate">
              {done ? <Check className="size-3" aria-hidden /> : failed ? <X className="size-3" aria-hidden /> : here && state === "working" ? <Loader2 className="size-3 animate-spin" aria-hidden /> : <span className="font-mono text-[10px]">{i + 1}</span>}
              {step}
            </span>
            <span className="sr-only">{done ? " (done)" : failed ? " (stopped here)" : here ? state === "waiting" ? " (waiting for you)" : " (in progress)" : ""}</span>
          </li>
        );
      })}
    </ol>
  );
}

function ImpactCard({ items, onSelect, selected, files, tests, toWrite }: { items: ImpactItem[]; onSelect: (id: string) => void; selected: string | null; files: string[]; tests: string[]; toWrite: string[] }) {
  const groups: [ImpactItem["relation"], string, string][] = [
    ["confirmed", "Changed by this proposal", "These elements are edited by the proposal itself."],
    ["direct", "Directly linked", "Referenced explicitly by an id; likely to need attention."],
    ["inferred", "Possibly affected", "Reached through other artefacts. Review them; they are not certain to change."],
  ];
  return (
    <Card className="p-5">
      <SectionTitle>Impact</SectionTitle>
      <p className="mb-4 text-[15px] leading-relaxed text-slate-200">{impactSentence(items, files, tests)}</p>
      <details>
        <summary className="mb-3 cursor-pointer text-xs font-medium text-[var(--accent)]">Show the affected artefacts</summary>
      <div className="grid gap-4 md:grid-cols-3">
        {groups.map(([rel, title, hint]) => {
          const list = items.filter((i) => i.relation === rel);
          return (
            <div key={rel}>
              <div className="text-sm font-medium text-slate-200">{title} <span className="text-slate-500">({list.length})</span></div>
              <p className="mb-2 text-xs text-slate-500">{hint}</p>
              {list.length === 0 ? <p className="text-xs text-slate-500">none</p> : (
                <div className="flex flex-wrap gap-1">
                  {list.slice(0, 40).map((i) => <span key={i.id} title={i.reason}><RefChip id={i.id} onSelect={onSelect} active={selected === i.id} /></span>)}
                  {list.length > 40 && <span className="text-xs text-slate-500">+{list.length - 40} more</span>}
                </div>
              )}
            </div>
          );
        })}
      </div>
      </details>
      <div className="mt-4 grid gap-3 border-t border-[var(--line)] pt-3 text-sm text-slate-400 md:grid-cols-3">
        <div><b className="text-slate-200">{files.length}</b> file(s) in scope{files.length ? ": " : ""}<span className="font-mono text-xs">{files.slice(0, 4).join(", ")}{files.length > 4 ? " …" : ""}</span></div>
        <div><b className="text-slate-200">{tests.length}</b> linked test(s) run after the change</div>
        <div>{toWrite.length ? <>New tests needed for <b className="text-slate-200">{toWrite.join(", ")}</b></> : "No new requirement needs a new test"}</div>
      </div>
    </Card>
  );
}

function RequirementChanges({ plan, current }: { plan: ChangePlan; current: Requirement[] }) {
  const diff = plan.requirements_diff;
  const ids = [...(diff.added ?? []), ...(diff.changed ?? []), ...(diff.removed ?? [])];
  const after = useMemo(() => new Map((plan.proposed_requirements?.requirements ?? []).map((r) => [r.id, r])), [plan.proposed_requirements]);
  const before = new Map(current.map((r) => [r.id, r]));
  const showBefore = plan.status === "awaiting_approval";
  if (!ids.length) return null;
  return (
    <Card className="p-5">
      <SectionTitle>Requirement changes</SectionTitle>
      <ul className="space-y-3">
        {ids.map((id) => {
          const verb = diff.added?.includes(id) ? "added" : diff.removed?.includes(id) ? "removed" : "changed";
          const a = after.get(id);
          const b = before.get(id);
          return (
            <li key={id} className="rounded-lg bg-[var(--surface-2)] p-3 text-sm">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-400">{id}</span>
                <Badge tone={verb === "added" ? "emerald" : verb === "removed" ? "rose" : "amber"}>{verb}</Badge>
                <span className="font-medium text-slate-100">{(a ?? b)?.title}</span>
              </div>
              {showBefore && verb === "changed" && b && <p className="mt-1.5 text-slate-500 line-through decoration-rose-400/60">{b.statement}</p>}
              {verb !== "removed" && a && <p className="mt-1 text-slate-300">{a.statement}</p>}
              {verb !== "removed" && a && a.acceptance_criteria.length > 0 && (
                <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-xs text-slate-400">{a.acceptance_criteria.map((c, i) => <li key={i}>{c}</li>)}</ul>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function DesignChanges({ plan, onSelect, selected }: { plan: ChangePlan; onSelect: (id: string) => void; selected: string | null }) {
  const d = plan.design_diff;
  const total = (d.added?.length ?? 0) + (d.changed?.length ?? 0) + (d.removed?.length ?? 0);
  const unexpected = [...(plan.unexpected_changes.removed ?? []), ...(plan.unexpected_changes.changed ?? [])];
  const errors = plan.kind !== "code" ? plan.findings.filter((f) => f.severity === "error") : [];
  const warnings = plan.kind !== "code" ? plan.findings.filter((f) => f.severity === "warning") : [];
  if (!total) return null;
  return (
    <Card className="p-5">
      <SectionTitle>Design changes</SectionTitle>
      <div className="grid gap-3 sm:grid-cols-3">
        {(["added", "changed", "removed"] as const).map((k) => (
          <div key={k}>
            <div className="mb-1 text-xs font-medium capitalize text-slate-400">{k} ({d[k]?.length ?? 0})</div>
            <div className="flex flex-wrap gap-1">{(d[k] ?? []).map((ref) => <RefChip key={ref} id={ref} onSelect={onSelect} active={selected === ref} />)}</div>
          </div>
        ))}
      </div>
      {unexpected.length > 0 && (
        <p className="mt-3 flex items-start gap-1.5 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden /> Not mentioned by the request: {unexpected.join(", ")}
        </p>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Design review (rule-based): {errors.length} error(s), {warnings.length} warning(s). All diagrams are regenerated from the model when it is applied.
      </p>
      {errors.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-rose-300">{errors.slice(0, 5).map((f, i) => <li key={i}>{f.message}</li>)}</ul>}
    </Card>
  );
}

function CodeFindings({ plan }: { plan: ChangePlan }) {
  if (plan.kind !== "code" || !plan.findings.length) return null;
  return (
    <Card className="p-5">
      <SectionTitle>Differences between design and code</SectionTitle>
      <ul className="space-y-1.5 text-sm">
        {plan.findings.map((f, i) => (
          <li key={i} className="flex items-start gap-2">
            <Badge tone={f.severity === "error" ? "rose" : f.kind === "file_edited" ? "violet" : "amber"}>{String(f.kind).replace("_", " ")}</Badge>
            <span className="text-slate-300">{f.detail}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-slate-500">Structure only (classes, methods, signatures, bases). Behaviour inside methods is evidenced by the tests.</p>
    </Card>
  );
}

function VerificationCard({ plan }: { plan: ChangePlan }) {
  const v = plan.verification!;
  return (
    <Card className="p-5">
      <SectionTitle>Verification</SectionTitle>
      <div className="grid gap-3 sm:grid-cols-3">
        <Metric label="Tests" value={v.tests_ran ? `${v.passed} passed · ${v.failed + v.errors} failing` : "not run"} tone={v.tests_ran ? (v.failed + v.errors ? "rose" : "emerald") : "slate"} hint={v.tests_ran ? `${v.runner}, code v${v.code_version}` : v.note} />
        <Metric label="Structure (design ↔ code)" value={`${v.structural_differences} difference${v.structural_differences === 1 ? "" : "s"}`} tone={v.structural_differences ? "rose" : "emerald"} hint="AST comparison" />
        <Metric label="Behaviour" value={v.tests_ran && !(v.failed + v.errors) ? "evidenced by passing tests" : "not evidenced"} tone={v.tests_ran && !(v.failed + v.errors) ? "emerald" : "slate"} hint="only tests count as behavioural evidence" />
      </div>
      {Object.keys(v.affected_requirements).length > 0 && (
        <div className="mt-4">
          <div className="mb-1.5 text-xs font-medium text-slate-400">Affected requirements</div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(v.affected_requirements).map(([rid, s]) => (
              <span key={rid} className="flex items-center gap-1.5 text-sm"><span className="font-mono text-xs text-slate-400">{rid}</span><StatusPill status={s} /></span>
            ))}
          </div>
        </div>
      )}
      {v.failing_tests.length > 0 && (
        <ul className="mt-3 list-disc pl-5 font-mono text-xs text-rose-300">{v.failing_tests.slice(0, 8).map((t) => <li key={t}>{t}</li>)}</ul>
      )}
    </Card>
  );
}

function Metric({ label, value, tone, hint }: { label: string; value: string; tone: "emerald" | "rose" | "slate"; hint?: string }) {
  return (
    <div className="rounded-lg bg-[var(--surface-2)] p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cn("mt-0.5 text-sm font-medium", tone === "emerald" ? "text-emerald-300" : tone === "rose" ? "text-rose-300" : "text-slate-300")}>{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-slate-500">{hint}</div>}
    </div>
  );
}

function gateFor(plan: ChangePlan, action: ChangeAction): GateInfo {
  const req = plan.requirements_diff;
  const reqLine = [req.added?.length && `add ${req.added.join(", ")}`, req.changed?.length && `change ${req.changed.join(", ")}`, req.removed?.length && `remove ${req.removed.join(", ")}`].filter(Boolean).join("; ");
  const d = plan.design_diff;
  const designLine = [d.added?.length && `${d.added.length} added`, d.changed?.length && `${d.changed.length} changed`, d.removed?.length && `${d.removed.length} removed`].filter(Boolean).join(", ");
  const restoreNote = "Restore returns requirements, design and the touched files to the snapshot taken before applying; every version stays in the history.";
  switch (action.id) {
    case "approve":
      if (plan.kind === "code" || action.resolution) {
        const what: Record<string, string> = {
          code_to_design: "The design takes over the structure of the code (deterministic, no AI). The diagrams are regenerated and the design needs your approval again.",
          design_to_code: "The Developer proposes a code diff so the code matches the design. You review the diff before any file is written.",
          defer: "Nothing changes. The differences stay listed in Maintenance.",
          close: "The report is closed without a code change.",
        };
        return { title: `${action.label}?`, action: action.label, happens: what[action.resolution ?? "defer"] ?? action.label, undo: restoreNote };
      }
      return {
        title: `Approve ${plan.id}?`,
        action: action.label,
        happens: "Wingman writes the new requirement and design versions (diagrams are regenerated) and marks them approved. If code exists, the Developer then proposes a diff for only the affected modules, which you review separately.",
        changes: [...(reqLine ? [`Requirements: ${reqLine}`] : []), ...(designLine ? [`Design: ${designLine}`] : []), ...(plan.affected_files.length ? [`Code in scope: ${plan.affected_files.join(", ")}`] : [])],
        verified: ["Impact computed from the stored trace graph", "Design checked by the rule-based reviewer"],
        notVerified: ["Behaviour: tests run only after the code is updated", ...plan.risks.slice(0, 3)],
        undo: restoreNote,
      };
    case "approve-code":
      if (plan.kind === "edit") {
        return {
          title: `Apply the edit to ${(plan.code_changes ?? []).map((c) => c.path).join(", ")}?`,
          action: action.label,
          happens: "The file is written through the guarded writer after checking it has not changed since the diff was made. Wingman then re-reads it, and runs the existing tests if there are any.",
          changes: (plan.code_changes ?? []).map((c) => c.path),
          verified: ["The diff was computed from the current file content"],
          notVerified: ["Behaviour: only the existing tests can show it; a comment or text edit is not tested by itself"],
          undo: restoreNote,
        };
      }
      return {
        title: `Apply the code change of ${plan.id}?`,
        action: action.label,
        happens: "The files are written through the guarded writer. Then the tests run in the sandbox and the code is compared with the design.",
        changes: (plan.code_changes ?? []).map((c) => `${c.path}${c.new_file ? " (new)" : ""}${c.hand_edited ? " — replaces your hand edits" : ""}`),
        notVerified: ["Behaviour: verified only after the test run that follows"],
        undo: restoreNote,
      };
    case "repair":
      return { title: "Diagnose the failures?", action: action.label, happens: "The Tester reads the failing tests and the code (read-only tools) and proposes a fix as a diff. Nothing is written until you approve it.", undo: "Costs a few AI calls. Nothing changes until you approve the diff." };
    case "restore":
      return { title: `Restore the state before ${plan.id}?`, action: action.label, happens: "Requirements and design are written back as new versions, touched files get their earlier content, files the change created are removed. Tests and deployment are marked out of date.", changes: plan.applied, undo: "The restored state is itself versioned; you can apply the change again by analysing a new one." };
    case "reject":
      return { title: `Reject ${plan.id}?`, action: action.label, happens: plan.applied.length ? "The code proposal is dropped. Requirements and design changes that were already applied stay; restore to undo them." : "The proposal is dropped. Nothing was applied.", undo: "You can analyse it again later." };
    default:
      return { title: action.label, action: action.label, happens: "", undo: "" };
  }
}


/** "This change may affect two requirements, one class, three code files and four tests." From the computed impact. */
function impactSentence(items: ImpactItem[], files: string[], tests: string[]): string {
  const count = (types: string[]) => items.filter((i) => types.includes(i.type) && i.relation !== "inferred").length;
  const parts: string[] = [];
  const add = (n: number, one: string, many: string) => { if (n) parts.push(`${n} ${n === 1 ? one : many}`); };
  add(count(["requirement"]), "requirement", "requirements");
  add(count(["use-case"]), "use case", "use cases");
  add(count(["class"]), "class", "classes");
  add(count(["component"]), "component", "components");
  add(files.length, "code file", "code files");
  add(tests.length, "test", "tests");
  const inferred = items.filter((i) => i.relation === "inferred").length;
  if (!parts.length) return inferred ? `No artefact is linked directly; ${inferred} may be affected indirectly.` : "No existing artefact is affected.";
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  return `This change affects ${list}` + (inferred ? `, and may indirectly touch ${inferred} more.` : ".");
}

/** Existing files to choose from when the named file is missing, ambiguous or not named. Never a free-text path. */
function FilePicker({ plan, busy, onPick }: { plan: ChangePlan; busy: boolean; onPick: (file: string) => void }) {
  const [query, setQuery] = useState("");
  const files = (plan.candidates ?? []).filter((f) => f.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="mt-4 rounded-lg bg-[var(--surface-2)] p-3">
      <label htmlFor={`file-${plan.id}`} className="text-sm font-medium text-slate-200">Which file did you mean?</label>
      <p className="mt-0.5 text-xs text-slate-500">Files of the generated application{plan.blocker === "missing_file" ? " with a similar name" : ""}. The request is analysed again for the file you pick.</p>
      {(plan.candidates?.length ?? 0) > 8 && (
        <input id={`file-${plan.id}`} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter files…" className={`${FIELD} mt-2 h-8 text-sm`} />
      )}
      <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto" aria-label="Files">
        {files.map((f) => (
          <li key={f}>
            <button disabled={busy} onClick={() => onPick(f)} className="w-full rounded-md px-2 py-1.5 text-left font-mono text-xs text-slate-300 ring-1 ring-inset ring-[var(--line)] hover:bg-[var(--surface)] hover:text-slate-100 disabled:opacity-50">
              {f}
            </button>
          </li>
        ))}
        {!files.length && <li className="text-xs text-slate-500">No file matches.</li>}
      </ul>
    </div>
  );
}

/** Analyse the same request again as another kind of change. */
function KindPicker({ current, busy, onPick }: { current: ChangeKind; busy: boolean; onPick: (kind: ChangeKind) => void }) {
  return (
    <div className="mt-4 rounded-lg bg-[var(--surface-2)] p-3">
      <div className="text-sm font-medium text-slate-200">How should Wingman handle this request?</div>
      <p className="mt-0.5 text-xs text-slate-500">The request stays as you wrote it; only the workflow changes. The earlier attempt stays in the timeline.</p>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {KINDS.filter((k) => k.kind !== current).map((k) => (
          <button key={k.kind} disabled={busy} onClick={() => onPick(k.kind)} className="rounded-lg p-2.5 text-left ring-1 ring-inset ring-[var(--line-strong)] hover:bg-[var(--surface)] disabled:opacity-50">
            <span className="flex items-center gap-2 text-sm font-medium text-slate-100"><k.icon className="size-4 text-[var(--accent)]" aria-hidden /> {k.title}</span>
            <span className="mt-0.5 block text-xs text-slate-400">{k.text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
