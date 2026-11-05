import { AlertTriangle, CircleCheckBig, ClipboardList, Loader2, MessageCircleQuestion, Pencil, Plus, RefreshCcw, Search, Trash2, Waypoints, X } from "lucide-react";
import { useMemo, useState } from "react";

import { hintsFor } from "../lib/hints";
import { attentionFor } from "../lib/phase";
import type { Requirement, TraceRow } from "../lib/types";
import { QuestionsCard } from "./QuestionsCard";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, FIELD, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const PRIORITY = { must: { tone: "rose", dot: "bg-rose-500", help: "Must: the product is not acceptable without it" }, should: { tone: "amber", dot: "bg-amber-500", help: "Should: important, but a workaround exists" }, could: { tone: "slate", dot: "bg-slate-400", help: "Could: nice to have" } } as const;
const COVERAGE = { covered: "traced into the design", partial: "partly traced into the design", missing: "not in the design yet" } as const;

type Filter = "all" | "functional" | "non-functional" | "must" | "should" | "could";

export function RequirementsView({ state, actions, selected, onSelect, goto }: ViewProps) {
  const meta = state.meta!;
  const response = state.requirements;
  const doc = response?.document;
  const status = meta.phases.requirements.status;
  const [pick, setPick] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [showHints, setShowHints] = useState(false);
  const [showSummary, setShowSummary] = useState(false);

  const openRound = response?.clarifications?.rounds.at(-1);
  const trace = useMemo(() => new Map<string, TraceRow>((state.trace?.matrix ?? []).map((row) => [row.id, row])), [state.trace]);

  if (!doc && state.pendingQuestions && openRound && !openRound.answers.length) {
    return (
      <div className="px-6 py-8">
        <div className="mx-auto mb-6 max-w-2xl">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
            <MessageCircleQuestion className="size-4" /> P1 · Requirements Analyst
          </div>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-slate-100">A few decisions before I write anything down</h1>
          <p className="mt-2 rounded-lg bg-[var(--surface-2)] p-3 text-sm leading-relaxed text-slate-400">
            <span className="font-medium text-slate-300">What I understood so far: </span>
            {openRound.understanding}
          </p>
        </div>
        <QuestionsCard key={openRound.questions.map((q) => q.id).join()} questions={openRound.questions} interactive={!state.busy} onSubmit={actions.submitAnswers} />
      </div>
    );
  }

  if (!doc) {
    const failed = meta.phases.requirements.status === "failed";
    return (
      <EmptyState icon={failed ? <AlertTriangle className="size-5" /> : state.pendingQuestions ? <MessageCircleQuestion className="size-5" /> : <Loader2 className="size-5 animate-spin" />} title={failed ? "The requirements could not be created" : state.pendingQuestions ? "The Analyst has questions for you" : "The Requirements Analyst is working"}>
        {failed ? meta.phases.requirements.note : state.pendingQuestions ? "Answer them here to continue." : "It reads your description, looks for ambiguities and drafts testable requirements. This usually takes under a minute."}
      </EmptyState>
    );
  }

  const reqs = doc.requirements;
  const functional = reqs.filter((r) => r.type === "functional").length;
  const nonFunctional = reqs.length - functional;
  const counts = { must: reqs.filter((r) => r.priority === "must").length, should: reqs.filter((r) => r.priority === "should").length, could: reqs.filter((r) => r.priority === "could").length };
  const traced = reqs.filter((r) => trace.get(r.id)?.status === "covered").length;
  const hints = hintsFor(doc);
  const hasDesign = !!state.design?.model;
  const busy = state.busy;
  const readOnly = status === "approved";

  const q = query.trim().toLowerCase();
  const visible = reqs.filter((r) => (filter === "all" || r.type === filter || r.priority === filter) && (!q || `${r.id} ${r.title} ${r.statement} ${r.acceptance_criteria.join(" ")}`.toLowerCase().includes(q)));
  const current = reqs.find((r) => r.id === (pick ?? "")) ?? visible[0] ?? reqs[0];

  const save = (updated: Requirement, originalId?: string) => {
    const requirements = originalId ? reqs.map((r) => (r.id === originalId ? updated : r)) : [...reqs, updated];
    void actions.saveRequirements({ ...doc, requirements });
    setEditing(null);
    setPick(updated.id);
  };
  const remove = (id: string) => {
    void actions.saveRequirements({ ...doc, requirements: reqs.filter((r) => r.id !== id) });
    setConfirm(null);
    setPick(null);
  };

  return (
    <div className="mx-auto max-w-6xl px-6 py-6">
      <ViewHeader
        code="P1"
        title="Requirements"
        subtitle="Review what will be built. Edit anything, or ask the Analyst in the agent panel. Approving hands the requirements to the Architect."
        status={status}
        version={response?.version}
        actions={
          <>
            <Button onClick={() => setEditing("new")} disabled={busy}>
              <Plus className="size-4" /> Add requirement
            </Button>
            {status !== "approved" && (
              <Button variant="primary" onClick={() => actions.approve("requirements")} disabled={busy || reqs.length === 0} title={reqs.length === 0 ? "Add at least one requirement first" : "Approve and start the design"}>
                <CircleCheckBig className="size-4" /> Approve requirements
              </Button>
            )}
          </>
        }
      />

      {meta.phases.design.status === "stale" && (
        <Banner tone="rose" icon={<RefreshCcw className="mt-0.5 size-4 shrink-0" />}>
          The design was built from an earlier version of these requirements. Approve them again and the Architect carries the changes into the design.
        </Banner>
      )}
      {status === "approved" && attentionFor(meta).phase !== "requirements" && (
        <p className="mb-4 text-sm text-slate-400">Approved. Editing a requirement now marks the design as out of date until you approve again.</p>
      )}

      {/* ---- Overview ---- */}
      <Card className="mb-4 p-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Summary</div>
        <p className={cn("mt-1.5 max-w-3xl text-[15px] leading-relaxed text-slate-200", !showSummary && "line-clamp-3")}>{doc.summary}</p>
        {doc.summary.length > 220 && (
          <button onClick={() => setShowSummary(!showSummary)} className="mt-1 text-xs font-medium text-[var(--accent)] hover:underline">
            {showSummary ? "Show less" : "Show full summary"}
          </button>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2">
          <dl className="flex flex-wrap gap-x-6 gap-y-1">
            <Stat label="functional" value={functional} />
            <Stat label="non-functional" value={nonFunctional} muted={nonFunctional === 0} />
            <Stat label="must" value={counts.must} />
            <Stat label="should" value={counts.should} />
            <Stat label="could" value={counts.could} />
          </dl>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-500">Who uses it</span>
            {doc.user_roles.map((role) => (
              <span key={role.name} title={role.description}>
                <Badge tone="violet">{role.name}</Badge>
              </span>
            ))}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-[var(--line)] pt-3 text-xs text-slate-400">
          <span>{hasDesign ? `${traced} of ${reqs.length} traced into the design` : "Not traced into a design yet"}</span>
          <span>{doc.assumptions.length} assumption{doc.assumptions.length === 1 ? "" : "s"}</span>
          <span>{doc.out_of_scope.length} out of scope</span>
          <button onClick={() => setShowHints(!showHints)} className={cn("ml-auto inline-flex items-center gap-1.5 hover:text-slate-200", hints.length ? "text-amber-300" : "text-emerald-600")} aria-expanded={showHints}>
            {hints.length ? <AlertTriangle className="size-3.5" /> : <CircleCheckBig className="size-3.5" />}
            {hints.length ? `${hints.length} review hint${hints.length === 1 ? "" : "s"}` : "No review hints"}
          </button>
        </div>
        {showHints && hints.length > 0 && (
          <ul className="mt-3 space-y-1.5 rounded-md bg-amber-500/[0.07] p-3 text-sm text-slate-300">
            {hints.map((h, i) => (
              <li key={i}>
                {h.id ? (
                  <button className="text-left underline decoration-dotted underline-offset-4" onClick={() => { setPick(h.id!); setFilter("all"); setQuery(""); }}>
                    {h.text}
                  </button>
                ) : (
                  h.text
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* ---- Workbench: list + detail ---- */}
      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <div className="flex min-h-0 flex-col">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search requirements" aria-label="Search requirements" className={cn(FIELD, "pl-9")} />
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5" role="group" aria-label="Filter requirements">
            {(["all", "functional", "non-functional", "must", "should", "could"] as Filter[]).map((f) => (
              <button key={f} onClick={() => setFilter(f)} aria-pressed={filter === f} className={cn("rounded-full px-2.5 py-1 text-xs ring-1 ring-inset transition-colors", filter === f ? "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/40" : "text-slate-400 ring-[var(--line-strong)] hover:text-slate-200")}>
                {f === "all" ? `All ${reqs.length}` : f}
              </button>
            ))}
          </div>
          <ul className="mt-3 max-h-[60vh] space-y-1 overflow-y-auto pr-1" role="listbox" aria-label="Requirements">
            {visible.length === 0 && <li className="rounded-md bg-[var(--surface-2)] p-3 text-sm text-slate-400">No requirement matches. Clear the search or filter.</li>}
            {visible.map((r) => {
              const row = trace.get(r.id);
              const on = current?.id === r.id;
              return (
                <li key={r.id} role="option" aria-selected={on}>
                  <button onClick={() => { setPick(r.id); setEditing(null); }} className={cn("flex w-full items-start gap-2.5 rounded-lg px-3 py-2.5 text-left ring-1 ring-inset transition-colors", on ? "bg-[var(--accent-soft)] ring-[var(--accent)]/40" : "ring-transparent hover:bg-[var(--surface-2)]")}>
                    <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", PRIORITY[r.priority].dot)} title={PRIORITY[r.priority].help} />
                    <span className="min-w-0 flex-1">
                      <span className="flex items-baseline gap-2">
                        <span className="font-mono text-[11px] text-slate-500">{r.id}</span>
                        <span className="truncate text-sm font-medium text-slate-100">{r.title}</span>
                      </span>
                      <span className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
                        <span>{r.type === "functional" ? "functional" : "non-functional"}</span>
                        <span>·</span>
                        <span>{r.acceptance_criteria.length} {r.acceptance_criteria.length === 1 ? "criterion" : "criteria"}</span>
                        {row && <span title={COVERAGE[row.status]} className={cn("ml-auto size-1.5 rounded-full", row.status === "covered" ? "bg-emerald-500" : row.status === "partial" ? "bg-amber-500" : "bg-rose-400")} />}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="min-w-0">
          {editing === "new" ? (
            <RequirementEditor key="new" initial={{ id: response?.next_id ?? "REQ-?", title: "", statement: "The system shall ", type: "functional", priority: "should", acceptance_criteria: [""], source: ["developer edit"] }} isNew onCancel={() => setEditing(null)} onSave={(r) => save(r)} />
          ) : current && editing === current.id ? (
            <RequirementEditor key={current.id} initial={current} onCancel={() => setEditing(null)} onSave={(r) => save(r, current.id)} />
          ) : current ? (
            <Detail req={current} row={trace.get(current.id)} hasDesign={hasDesign} selected={selected} onSelect={onSelect} onEdit={() => setEditing(current.id)} onDelete={() => setConfirm(current.id)} onBlueprint={() => goto("blueprint")} busy={busy} readOnly={readOnly} />
          ) : (
            <EmptyState icon={<ClipboardList className="size-5" />} title="No requirements yet">
              Add the first requirement, or ask the Analyst in the agent panel.
            </EmptyState>
          )}
        </div>
      </div>

      {(doc.assumptions.length > 0 || doc.out_of_scope.length > 0) && (
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          <Card className="p-4">
            <SectionTitle>Assumptions the Analyst made</SectionTitle>
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-300">{doc.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
            {doc.assumptions.length === 0 && <p className="text-sm text-slate-500">None recorded.</p>}
          </Card>
          <Card className="p-4">
            <SectionTitle>Deliberately out of scope</SectionTitle>
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-300">{doc.out_of_scope.map((a, i) => <li key={i}>{a}</li>)}</ul>
            {doc.out_of_scope.length === 0 && <p className="text-sm text-slate-500">None recorded.</p>}
          </Card>
        </div>
      )}

      {confirm && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && setConfirm(null)}>
          <div role="alertdialog" aria-modal="true" aria-labelledby="del-title" className="fade-up w-full max-w-sm rounded-xl bg-[var(--surface)] p-5 shadow-2xl ring-1 ring-[var(--line-strong)]">
            <h2 id="del-title" className="text-base font-semibold text-slate-100">Delete {confirm}?</h2>
            <p className="mt-1.5 text-sm text-slate-400">The requirement is removed from the document. Its id is never reused, and the history keeps the earlier version. Design, code and tests that reference it are marked out of date.</p>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setConfirm(null)} autoFocus>Cancel</Button>
              <Button variant="danger" onClick={() => remove(confirm)}>
                <Trash2 className="size-4" /> Delete
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, muted }: { label: string; value: number; muted?: boolean }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <dd className={cn("text-lg font-semibold tabular-nums", muted ? "text-slate-500" : "text-slate-100")}>{value}</dd>
      <dt className="text-xs text-slate-500">{label}</dt>
    </div>
  );
}

function Criterion({ text }: { text: string }) {
  const parts = text.split(/\b(Given|when|then|When|Then|and|And)\b/);
  return (
    <>
      {parts.map((p, i) => (/^(Given|when|then|When|Then)$/.test(p) ? <b key={i} className="font-semibold text-slate-100">{p}</b> : <span key={i}>{p}</span>))}
    </>
  );
}

function Detail({ req, row, hasDesign, selected, onSelect, onEdit, onDelete, onBlueprint, busy, readOnly }: { req: Requirement; row?: TraceRow; hasDesign: boolean; selected: string | null; onSelect: (id: string) => void; onEdit: () => void; onDelete: () => void; onBlueprint: () => void; busy: boolean; readOnly: boolean }) {
  const links: [string, string[]][] = row ? [["Use cases", row.use_cases], ["Classes", row.classes], ["Sequences", row.sequences], ["Components", row.components], ["Code files", row.code], ["Tests", row.tests]] : [];
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs text-slate-500">{req.id}</span>
            <Badge tone={PRIORITY[req.priority].tone}>{req.priority}</Badge>
            <Badge tone="slate">{req.type}</Badge>
          </div>
          <h2 className="mt-1.5 text-lg font-semibold leading-snug text-slate-100">{req.title}</h2>
        </div>
        <div className="flex gap-1.5">
          <Button size="sm" onClick={onEdit} disabled={busy}>
            <Pencil className="size-3.5" /> Edit
          </Button>
          <Button size="sm" variant="danger" onClick={onDelete} disabled={busy} aria-label={`Delete ${req.id}`}>
            <Trash2 className="size-3.5" />
          </Button>
        </div>
      </div>

      <p className="mt-3 text-[15px] leading-relaxed text-slate-200">{req.statement}</p>

      <h3 className="mb-2 mt-6 text-xs font-semibold uppercase tracking-wider text-slate-500">Acceptance criteria ({req.acceptance_criteria.length})</h3>
      {req.acceptance_criteria.length === 0 ? (
        <p className="rounded-md bg-amber-500/10 p-3 text-sm text-amber-200">No acceptance criteria yet, so this cannot be tested. Edit the requirement to add some.</p>
      ) : (
        <ol className="space-y-2">
          {req.acceptance_criteria.map((c, i) => (
            <li key={i} className="flex gap-3 rounded-md bg-[var(--surface-2)] px-3 py-2 text-sm leading-relaxed text-slate-300">
              <span className="font-mono text-xs text-slate-500">{i + 1}</span>
              <span><Criterion text={c} /></span>
            </li>
          ))}
        </ol>
      )}

      <div className="mt-6 grid gap-5 sm:grid-cols-2">
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">Where it came from</h3>
          <div className="flex flex-wrap gap-1.5">
            {req.source.length ? req.source.map((s) => <Badge key={s} tone="slate">{s}</Badge>) : <span className="text-sm text-slate-500">Not recorded</span>}
          </div>
        </div>
        <div>
          <h3 className="mb-2 flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-500">
            Linked artefacts
            <button onClick={onBlueprint} className="inline-flex items-center gap-1 text-[11px] font-medium normal-case tracking-normal text-[var(--accent)] hover:underline">
              <Waypoints className="size-3" /> Living Blueprint
            </button>
          </h3>
          {!hasDesign ? (
            <p className="text-sm text-slate-500">Nothing is linked yet. Links appear once the design exists.</p>
          ) : links.every(([, ids]) => ids.length === 0) ? (
            <p className="text-sm text-rose-300">Not referenced by any design element yet.</p>
          ) : (
            <dl className="space-y-1.5">
              {links.filter(([, ids]) => ids.length).map(([label, ids]) => (
                <div key={label} className="flex flex-wrap items-center gap-1.5">
                  <dt className="w-24 shrink-0 text-xs text-slate-500">{label}</dt>
                  {ids.map((id) => <RefChip key={id} id={label === "Classes" ? `class:${id}` : label === "Components" ? `component:${id}` : label === "Code files" ? `file:${id}` : label === "Tests" ? id : id} onSelect={onSelect} active={selected === id} />)}
                </div>
              ))}
            </dl>
          )}
        </div>
      </div>
      {readOnly && <p className="mt-5 text-xs text-slate-500">These requirements are approved. Editing one reopens the approval.</p>}
    </Card>
  );
}

function RequirementEditor({ initial, isNew, onCancel, onSave }: { initial: Requirement; isNew?: boolean; onCancel: () => void; onSave: (r: Requirement) => void }) {
  const [r, setR] = useState<Requirement>(initial);
  const valid = r.title.trim().length > 0 && r.statement.trim().length > 8;
  const set = <K extends keyof Requirement>(key: K, value: Requirement[K]) => setR((prev) => ({ ...prev, [key]: value }));
  return (
    <Card className="p-5 ring-2 ring-[var(--accent)]/40">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-100">{isNew ? `New requirement ${r.id}` : `Edit ${r.id}`}</h2>
        <button onClick={onCancel} aria-label="Cancel editing" className="rounded-md p-1 text-slate-500 hover:bg-[var(--surface-2)]"><X className="size-4" /></button>
      </div>
      <label className="text-xs font-medium text-slate-400" htmlFor="rq-title">Title</label>
      <input id="rq-title" className={cn(FIELD, "mt-1")} value={r.title} onChange={(e) => set("title", e.target.value)} autoFocus />
      <label className="mt-3 block text-xs font-medium text-slate-400" htmlFor="rq-stmt">Statement</label>
      <textarea id="rq-stmt" className={cn(FIELD, "mt-1 resize-y")} rows={3} value={r.statement} onChange={(e) => set("statement", e.target.value)} />
      <div className="mt-3 grid grid-cols-2 gap-3">
        <div>
          <label className="text-xs font-medium text-slate-400" htmlFor="rq-type">Type</label>
          <select id="rq-type" className={cn(FIELD, "mt-1")} value={r.type} onChange={(e) => set("type", e.target.value as Requirement["type"])}>
            <option value="functional">Functional</option>
            <option value="non-functional">Non-functional</option>
          </select>
        </div>
        <div>
          <label className="text-xs font-medium text-slate-400" htmlFor="rq-prio">Priority</label>
          <select id="rq-prio" className={cn(FIELD, "mt-1")} value={r.priority} onChange={(e) => set("priority", e.target.value as Requirement["priority"])}>
            <option value="must">Must</option>
            <option value="should">Should</option>
            <option value="could">Could</option>
          </select>
        </div>
      </div>
      <div className="mt-4 text-xs font-medium text-slate-400">Acceptance criteria (Given … when … then …)</div>
      <div className="mt-1 space-y-2">
        {r.acceptance_criteria.map((c, i) => (
          <div key={i} className="flex gap-2">
            <textarea aria-label={`Criterion ${i + 1}`} className={cn(FIELD, "resize-y")} rows={2} value={c} onChange={(e) => set("acceptance_criteria", r.acceptance_criteria.map((x, j) => (j === i ? e.target.value : x)))} />
            <button onClick={() => set("acceptance_criteria", r.acceptance_criteria.filter((_, j) => j !== i))} aria-label={`Remove criterion ${i + 1}`} className="self-start rounded-md p-2 text-slate-500 hover:bg-[var(--surface-2)] hover:text-rose-400">
              <Trash2 className="size-4" />
            </button>
          </div>
        ))}
        <Button size="sm" onClick={() => set("acceptance_criteria", [...r.acceptance_criteria, ""])}>
          <Plus className="size-3.5" /> Add criterion
        </Button>
      </div>
      <div className="mt-5 flex items-center justify-end gap-2">
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" disabled={!valid} onClick={() => onSave({ ...r, title: r.title.trim(), statement: r.statement.trim(), acceptance_criteria: r.acceptance_criteria.map((c) => c.trim()).filter(Boolean), source: r.source.includes("developer edit") ? r.source : [...r.source, "developer edit"] })}>
          Save requirement
        </Button>
      </div>
    </Card>
  );
}
