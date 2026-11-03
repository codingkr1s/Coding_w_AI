import {
  ChevronDown,
  CircleCheckBig,
  ClipboardList,
  Loader2,
  MessageCircleQuestion,
  Pencil,
  Plus,
  RefreshCcw,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import type { Clarifications, Requirement, TraceRow } from "../lib/types";
import { QuestionsCard } from "./QuestionsCard";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const PRIORITY_TONE = { must: "rose", should: "amber", could: "slate" } as const;
const COVERAGE = {
  covered: { dot: "bg-emerald-400", label: "traced to design" },
  partial: { dot: "bg-amber-400", label: "partially traced" },
  missing: { dot: "bg-rose-400", label: "not in the design" },
};

export function RequirementsView({ state, actions, selected, onSelect }: ViewProps) {
  const [editing, setEditing] = useState<string | null>(null);
  const meta = state.meta!;
  const response = state.requirements;
  const doc = response?.document;
  const status = meta.phases.requirements.status;

  const openRound = response?.clarifications?.rounds.at(-1);
  if (!doc && state.pendingQuestions && openRound && !openRound.answers.length) {
    return (
      <div className="mx-auto max-w-5xl px-8 py-8">
        <ViewHeader
          code="P1"
          title="Clarifying questions"
          subtitle="The Requirements Analyst asks before it guesses. Pick an option, write your own answer, or skip to accept the default."
          status={status}
        />
        <Card className="mb-5 flex items-start gap-3 p-4">
          <MessageCircleQuestion className="mt-0.5 size-5 shrink-0 text-sky-300" />
          <div className="text-sm">
            <div className="font-medium text-slate-100">The Analyst's understanding so far</div>
            <p className="mt-0.5 text-slate-400">{openRound.understanding}</p>
          </div>
        </Card>
        <QuestionsCard
          key={openRound.questions.map((q) => q.id).join()}
          questions={openRound.questions}
          interactive={!state.busy}
          onSubmit={actions.submitAnswers}
          wide
        />
      </div>
    );
  }

  if (!doc) {
    return (
      <EmptyState
        icon={state.pendingQuestions ? <MessageCircleQuestion className="size-5" /> : <Loader2 className="size-5 animate-spin" />}
        title={state.pendingQuestions ? "The Analyst has questions for you" : "The Requirements Analyst is working"}
      >
        {state.pendingQuestions
          ? "Answer them in the chat on the right. Every answer removes a guess from the requirements."
          : "It reads your description, looks for ambiguities and drafts testable requirements."}
      </EmptyState>
    );
  }

  const trace = new Map<string, TraceRow>((state.trace?.matrix ?? []).map((row) => [row.id, row]));
  const hasDesign = !!state.design?.model;
  const busy = state.busy;

  const save = (updated: Requirement, originalId?: string) => {
    const requirements = originalId
      ? doc.requirements.map((r) => (r.id === originalId ? updated : r))
      : [...doc.requirements, updated];
    actions.saveRequirements({ ...doc, requirements });
    setEditing(null);
  };
  const remove = (id: string) => {
    if (window.confirm(`Delete ${id}? Its id will never be reused.`)) {
      actions.saveRequirements({ ...doc, requirements: doc.requirements.filter((r) => r.id !== id) });
    }
  };
  const functional = doc.requirements.filter((r) => r.type === "functional").length;

  return (
    <div className="mx-auto max-w-4xl px-8 py-8">
      <ViewHeader
        code="P1"
        title="Requirements"
        subtitle="Edit anything directly or ask the Analyst in the chat. Approving hands them to the Architect."
        status={status}
        version={response?.version}
        actions={
          status !== "approved" && (
            <Button variant="primary" onClick={() => actions.approve("requirements")} disabled={busy}>
              <CircleCheckBig className="size-4" /> Approve requirements
            </Button>
          )
        }
      />

      {meta.phases.design.status === "stale" && (
        <Banner tone="rose" icon={<RefreshCcw className="mt-0.5 size-4 shrink-0" />}>
          The design was built from an earlier version of these requirements. Approve them again and the Architect
          carries the changes into the design.
        </Banner>
      )}

      <Card className="mb-6 p-5">
        <p className="text-[15px] leading-relaxed text-slate-200">{doc.summary}</p>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">User roles</span>
          {doc.user_roles.map((role) => (
            <span key={role.name} title={role.description}>
              <Badge tone="violet">{role.name}</Badge>
            </span>
          ))}
          <span className="ml-auto text-xs text-slate-500">
            {functional} functional · {doc.requirements.length - functional} non-functional
          </span>
        </div>
      </Card>

      <div className="space-y-3">
        {doc.requirements.map((req) =>
          editing === req.id ? (
            <RequirementEditor key={req.id} initial={req} onCancel={() => setEditing(null)} onSave={(r) => save(r, req.id)} />
          ) : (
            <RequirementCard
              key={req.id}
              req={req}
              row={hasDesign ? trace.get(req.id) : undefined}
              selected={selected === req.id}
              disabled={busy}
              onSelect={onSelect}
              onEdit={() => setEditing(req.id)}
              onDelete={() => remove(req.id)}
            />
          ),
        )}
        {editing === "__new__" ? (
          <RequirementEditor
            initial={{
              id: response!.next_id,
              title: "",
              statement: "The system shall ",
              type: "functional",
              priority: "should",
              acceptance_criteria: ["Given …, when …, then …"],
              source: ["developer edit"],
            }}
            onCancel={() => setEditing(null)}
            onSave={(r) => save(r)}
          />
        ) : (
          <button
            onClick={() => setEditing("__new__")}
            disabled={busy}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-white/10 py-3 text-sm text-slate-400 transition hover:border-white/20 hover:text-slate-200 disabled:opacity-40"
          >
            <Plus className="size-4" /> Add requirement {response?.next_id}
          </button>
        )}
      </div>

      <div className="mt-8 grid gap-4 md:grid-cols-2">
        <ListCard title="Assumptions" items={doc.assumptions} />
        <ListCard title="Out of scope" items={doc.out_of_scope} />
      </div>

      {state.requirements?.clarifications && <ClarificationHistory clarifications={state.requirements.clarifications} />}
    </div>
  );
}

function RequirementCard({
  req,
  row,
  selected,
  disabled,
  onSelect,
  onEdit,
  onDelete,
}: {
  req: Requirement;
  row?: TraceRow;
  selected: boolean;
  disabled: boolean;
  onSelect: (ref: string) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <Card className={cn("group p-4 transition", selected && "ring-amber-400/50")}>
      <div className="flex items-start gap-3">
        <RefChip id={req.id} onSelect={onSelect} active={selected} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h3 className="font-medium text-slate-100">{req.title}</h3>
            <Badge tone={PRIORITY_TONE[req.priority]}>{req.priority}</Badge>
            {req.type === "non-functional" && <Badge tone="teal">non-functional</Badge>}
            <div className="ml-auto flex gap-1 opacity-0 transition group-hover:opacity-100">
              <Button size="sm" variant="ghost" onClick={onEdit} disabled={disabled} title="Edit">
                <Pencil className="size-3.5" />
              </Button>
              <Button size="sm" variant="ghost" onClick={onDelete} disabled={disabled} title="Delete">
                <Trash2 className="size-3.5" />
              </Button>
            </div>
          </div>
          <p className="mt-1 text-sm leading-relaxed text-slate-300">{req.statement}</p>
          <ul className="mt-2.5 space-y-1">
            {req.acceptance_criteria.map((criterion, i) => (
              <li key={i} className="flex gap-2 text-xs leading-relaxed text-slate-400">
                <span className="mt-1.5 size-1 shrink-0 rounded-full bg-slate-500" />
                {criterion}
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-slate-500">
            <span>Source: {req.source.join(", ") || "n/a"}</span>
            {row && (
              <span className="flex flex-wrap items-center gap-1">
                <span className={cn("mr-1 size-1.5 rounded-full", COVERAGE[row.status].dot)} title={COVERAGE[row.status].label} />
                {[...row.use_cases, ...row.classes.map((c) => `class:${c}`), ...row.sequences].slice(0, 7).map((ref) => (
                  <RefChip key={ref} id={ref} onSelect={onSelect} />
                ))}
              </span>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}

function RequirementEditor({
  initial,
  onSave,
  onCancel,
}: {
  initial: Requirement;
  onSave: (req: Requirement) => void;
  onCancel: () => void;
}) {
  const [req, setReq] = useState(initial);
  const [criteria, setCriteria] = useState(initial.acceptance_criteria.join("\n"));
  const field =
    "w-full rounded-lg bg-black/30 px-3 py-2 text-sm text-slate-100 ring-1 ring-inset ring-white/10 outline-none focus:ring-indigo-400/60";
  const valid = req.title.trim() && req.statement.trim().length > 10;

  return (
    <Card className="p-4 ring-indigo-400/40">
      <div className="flex items-center gap-2">
        <RefChip id={req.id} />
        <input value={req.title} onChange={(e) => setReq({ ...req, title: e.target.value })} placeholder="Title" className={field} autoFocus />
        <select value={req.priority} onChange={(e) => setReq({ ...req, priority: e.target.value as Requirement["priority"] })} className={cn(field, "w-28")}>
          <option value="must">must</option>
          <option value="should">should</option>
          <option value="could">could</option>
        </select>
        <select value={req.type} onChange={(e) => setReq({ ...req, type: e.target.value as Requirement["type"] })} className={cn(field, "w-40")}>
          <option value="functional">functional</option>
          <option value="non-functional">non-functional</option>
        </select>
      </div>
      <textarea value={req.statement} onChange={(e) => setReq({ ...req, statement: e.target.value })} rows={2} className={cn(field, "mt-2 resize-none")} />
      <label className="mt-2 block text-xs text-slate-500">Acceptance criteria, one per line</label>
      <textarea value={criteria} onChange={(e) => setCriteria(e.target.value)} rows={3} className={cn(field, "mt-1 resize-none font-mono text-xs")} />
      <div className="mt-3 flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          size="sm"
          variant="primary"
          disabled={!valid}
          onClick={() =>
            onSave({
              ...req,
              title: req.title.trim(),
              statement: req.statement.trim(),
              acceptance_criteria: criteria.split("\n").map((c) => c.trim()).filter(Boolean),
              source: req.source.includes("developer edit") ? req.source : [...req.source, "developer edit"],
            })
          }
        >
          Save {req.id}
        </Button>
      </div>
    </Card>
  );
}

function ListCard({ title, items }: { title: string; items: string[] }) {
  return (
    <Card className="p-4">
      <SectionTitle>{title}</SectionTitle>
      {items.length === 0 ? (
        <p className="text-sm text-slate-500">None</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((item, i) => (
            <li key={i} className="flex gap-2 text-sm text-slate-300">
              <span className="mt-2 size-1 shrink-0 rounded-full bg-slate-500" />
              {item}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ClarificationHistory({ clarifications }: { clarifications: Clarifications }) {
  const [open, setOpen] = useState(false);
  const count = clarifications.rounds.reduce((n, r) => n + r.questions.length, 0);
  if (!count) return null;
  return (
    <Card className="mt-4">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-4 py-3 text-left">
        <ClipboardList className="size-4 text-slate-500" />
        <span className="text-sm text-slate-200">Clarification history</span>
        <span className="text-xs text-slate-500">
          {clarifications.rounds.length} round(s), {count} questions: where each requirement came from
        </span>
        <ChevronDown className={cn("ml-auto size-4 text-slate-500 transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-white/[0.06] px-4 py-3">
          {clarifications.rounds.flatMap((round) =>
            round.questions.map((q) => {
              const answer = round.answers.find((a) => a.question_id === q.id);
              return (
                <div key={q.id} className="text-sm">
                  <div className="flex gap-2">
                    <span className="font-mono text-xs text-indigo-300">{q.id}</span>
                    <span className="text-slate-300">{q.question}</span>
                  </div>
                  <div className="ml-7 mt-0.5 text-xs text-slate-400">
                    → {answer ? answer.answer : "not answered"}
                    {answer?.used_default && <span className="text-slate-600"> (default)</span>}
                  </div>
                </div>
              );
            }),
          )}
        </div>
      )}
    </Card>
  );
}
