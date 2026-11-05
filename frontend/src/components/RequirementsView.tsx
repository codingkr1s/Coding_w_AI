import { AlertTriangle, ArrowRight, ClipboardList, Loader2, MessageCircleQuestion, Plus, ScanSearch } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { groupRequirements } from "../lib/groups";
import { hintsFor } from "../lib/hints";
import { reqFlow, type Stage } from "../lib/reqflow";
import { reviewView } from "../lib/reqdiff";
import type { AssistAction, Requirement, TraceRow } from "../lib/types";
import { QuestionsCard } from "./QuestionsCard";
import { ApproveDialog, DeleteDialog, ReopenDialog } from "./requirements/Dialogs";
import { GroupList } from "./requirements/GroupList";
import { RequirementDetail } from "./requirements/RequirementDetail";
import { RequirementEditor } from "./requirements/RequirementEditor";
import { ReviewPanel } from "./requirements/ReviewPanel";
import { StepHeader } from "./requirements/StepHeader";
import { SuggestionCard } from "./requirements/SuggestionCard";
import { Button, cn, EmptyState, StatusBadge } from "./ui";
import type { ViewProps } from "./Workspace";

const REVIEW_CHIP = { not_reviewed: "Not reviewed", in_progress: "Reviewing…", no_issues: "No issues", issues: "findings", failed: "Failed" } as const;

export function RequirementsView({ state, actions, selected, onSelect, goto, askAbout }: ViewProps) {
  const meta = state.meta!;
  const response = state.requirements;
  const doc = response?.document ?? null;
  const phase = meta.phases.requirements;
  const status = phase.status;
  const busy = state.busy;

  const [pick, setPick] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [approveOpen, setApproveOpen] = useState(false);
  const [guard, setGuard] = useState<{ run: () => void } | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [moreAbout, setMoreAbout] = useState(false);
  const [view, setView] = useState<"topics" | "all">("topics");

  const openRound = response?.clarifications?.rounds.at(-1);
  const flow = reqFlow({ status, note: phase.note, hasDoc: !!doc, pendingQuestions: state.pendingQuestions, clarifications: response?.clarifications ?? null });
  const trace = useMemo(() => new Map<string, TraceRow>((state.trace?.matrix ?? []).map((row) => [row.id, row])), [state.trace]);
  const reqs = useMemo(() => doc?.requirements ?? [], [doc]);
  const grouping = useMemo(() => groupRequirements(reqs), [reqs]);
  const plain = useMemo(() => ({ mode: "flat" as const, groups: [{ key: "all", label: "All requirements", blurb: "", ids: reqs.map((r) => r.id), kind: "other" as const }] }), [reqs]);
  const hints = useMemo(() => (doc ? hintsFor(doc) : []), [doc]);
  const hintCount = useMemo(() => {
    const m = new Map<string, number>();
    hints.forEach((h) => h.id && m.set(h.id, (m.get(h.id) ?? 0) + 1));
    return m;
  }, [hints]);
  const pending = (response?.suggestions ?? []).filter((s) => s.status === "pending");
  const pendingIds = new Set(pending.flatMap((s) => (s.requirement_id ? [s.requirement_id] : s.diff.changed)));
  const review = reviewView(response?.ai_review, response?.version ?? 0);

  useEffect(() => {
    if (status !== "approved") setAcknowledged(false);
  }, [status]);
  // A requirement that disappeared (deleted, or the project changed) can no longer be open.
  useEffect(() => {
    if (pick && doc && !doc.requirements.some((r) => r.id === pick)) setPick(null);
  }, [pick, doc]);
  useEffect(() => {
    if (review.kind === "issues" && review.open > 0) setReviewOpen(true);
  }, [review.kind, review.open]);

  /** Changing approved requirements asks once, with the real consequences for this project. */
  const guarded = (run: () => void) => (status === "approved" && !acknowledged ? setGuard({ run }) : run());

  // ---------- before there is a document ----------
  if (!doc) {
    const failed = flow.stage === "failed";
    const intro: Record<Stage, string> = {
      understanding: "Your Requirements Analyst is reading your idea and looking for anything that is still unclear.",
      clarify: "Your Requirements Analyst needs a few decisions before it writes anything down. Answer what you can. Whatever you skip uses a stated default.",
      drafting: "Thank you. The Analyst is now turning your idea and your answers into requirements. This usually takes under a minute.",
      review: "",
      reopened: "",
      approved: "",
      failed: phase.note || "Something went wrong while creating the requirements.",
    };
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <StepHeader flow={flow} intro={intro[flow.stage]} status={<StatusBadge status={status} />} />
        {flow.stage === "clarify" && openRound && !openRound.answers.length ? (
          <>
            <p className="mb-5 rounded-lg bg-[var(--surface-2)] p-3.5 text-sm leading-relaxed text-slate-400">
              <span className="font-medium text-slate-300">What I understood so far: </span>
              {openRound.understanding}
            </p>
            <QuestionsCard key={openRound.questions.map((q) => q.id).join()} questions={openRound.questions} interactive={!busy} onSubmit={actions.submitAnswers} />
          </>
        ) : (
          <EmptyState icon={failed ? <AlertTriangle className="size-5" /> : state.pendingQuestions ? <MessageCircleQuestion className="size-5" /> : <Loader2 className="size-5 animate-spin" />} title={failed ? "The requirements could not be created" : state.pendingQuestions ? "Questions are waiting" : "Working on it"}>
            {failed ? "Open the agent panel for details, or start again from the dashboard." : "You can leave this page; the result appears here as soon as it is ready."}
          </EmptyState>
        )}
      </div>
    );
  }

  // ---------- the document exists ----------
  const designPhase = meta.phases.design.status;
  const designExists = !!state.design?.model;
  const isApproved = flow.stage === "approved";
  const n = reqs.length;
  const intro =
    flow.stage === "approved"
      ? `Approved as version ${response?.version}. The Architect uses these ${n} requirements to design your application.`
      : flow.stage === "reopened"
        ? "You changed requirements that were approved. Check the changes and approve again, so the design can follow."
        : `Your Requirements Analyst has prepared ${n} requirement${n === 1 ? "" : "s"} based on your idea. Review ${n === 1 ? "it" : "them"}, make any changes, and approve when you're ready.`;

  const note = (() => {
    if (pending.length) return <span className="text-[var(--accent)]">{pending.length} AI suggestion{pending.length === 1 ? " is" : "s are"} waiting for your decision.</span>;
    if (designPhase === "stale" && !isApproved) return <span className="text-amber-600">The design was built from an earlier version. Approving again lets the Architect carry your changes into it.</span>;
    if (isApproved && designPhase === "active") return <span className="inline-flex items-center gap-1.5"><Loader2 className="size-3.5 animate-spin" aria-hidden /> The Architect is creating the design now.</span>;
    if (isApproved && (designPhase === "review" || designPhase === "approved")) return <span>The design is ready to look at.</span>;
    return null;
  })();

  const action = isApproved ? (
    <Button variant="primary" onClick={() => goto("design")}>
      Continue to Design <ArrowRight className="size-4" />
    </Button>
  ) : (
    <Button variant="primary" onClick={() => setApproveOpen(true)} disabled={busy || n === 0} title={n === 0 ? "Add at least one requirement first" : "Check what you are approving, then continue"}>
      Approve requirements
    </Button>
  );

  const save = (updated: Requirement, originalId?: string) => {
    const requirements = originalId ? reqs.map((r) => (r.id === originalId ? updated : r)) : [...reqs, updated];
    void actions.saveRequirements({ ...doc, requirements });
    setEditing(null);
    setPick(updated.id);
  };
  const remove = (id: string) => {
    void actions.saveRequirements({ ...doc, requirements: reqs.filter((r) => r.id !== id) });
    setConfirmDelete(null);
    setPick(null);
  };
  const setPriority = (r: Requirement, priority: Requirement["priority"]) => guarded(() => void actions.saveRequirements({ ...doc, requirements: reqs.map((x) => (x.id === r.id ? { ...x, priority, source: x.source.includes("developer edit") ? x.source : [...x.source, "developer edit"] } : x)) }));

  const ordered = grouping.mode === "grouped" && view === "topics" ? grouping.groups.flatMap((g) => g.ids) : reqs.map((r) => r.id);
  const current = pick ? reqs.find((r) => r.id === pick) : undefined;
  const groupOf = current && grouping.mode === "grouped" && view === "topics" ? grouping.groups.find((g) => g.ids.includes(current.id))?.label ?? null : null;
  const resolve = (id: string, decision: "accept" | "reject") => (decision === "accept" ? guarded(() => void actions.resolveSuggestion(id, decision)) : void actions.resolveSuggestion(id, decision));
  const openRequirement = (id: string) => {
    setEditing(null);
    setPick(id);
  };

  return (
    <div className="mx-auto max-w-3xl px-6 py-8">
      <StepHeader
        flow={flow}
        intro={intro}
        note={note}
        action={action}
        status={
          <>
            <StatusBadge status={status} />
            <span className="text-slate-500">version {response?.version} · {n} requirement{n === 1 ? "" : "s"}</span>
          </>
        }
      />

      {editing === "new" ? (
        <RequirementEditor key="new" isNew initial={{ id: response?.next_id ?? "REQ-?", title: "", statement: "The system shall ", type: "functional", priority: "should", acceptance_criteria: [""], source: ["developer edit"] }} onCancel={() => setEditing(null)} onSave={(r) => save(r)} />
      ) : current && editing === current.id ? (
        <RequirementEditor key={current.id} initial={current} onCancel={() => setEditing(null)} onSave={(r) => save(r, current.id)} />
      ) : current ? (
        <RequirementDetail
          key={current.id}
          req={current}
          doc={doc}
          groupLabel={groupOf}
          position={{ index: ordered.indexOf(current.id), total: ordered.length }}
          version={response?.version ?? 0}
          clarifications={response?.clarifications ?? null}
          history={state.history}
          trace={trace.get(current.id)}
          hasDesign={designExists}
          suggestions={pending.filter((s) => s.requirement_id === current.id)}
          selected={selected}
          busy={busy}
          onSelect={onSelect}
          onBack={() => setPick(null)}
          onStep={(d) => ordered[ordered.indexOf(current.id) + d] && setPick(ordered[ordered.indexOf(current.id) + d])}
          onEdit={() => guarded(() => setEditing(current.id))}
          onDelete={() => guarded(() => setConfirmDelete(current.id))}
          onPriority={(p) => setPriority(current, p)}
          onAsk={(a: AssistAction) => askAbout(current.id, a)}
          onFree={() => askAbout(current.id)}
          onResolve={resolve}
          onBlueprint={() => goto("blueprint")}
        />
      ) : (
        <>
          <Summary doc={doc} open={moreAbout} onToggle={() => setMoreAbout(!moreAbout)} />

          {pending.length > 0 ? (
            <div className="mb-6 space-y-3" aria-label="Suggestions waiting for your decision">
              {pending.map((s) => (
                <SuggestionCard key={s.id} suggestion={s} doc={doc} busy={busy} onResolve={(d) => resolve(s.id, d)} />
              ))}
            </div>
          ) : null}

          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <h2 className="text-sm font-semibold text-slate-100">Requirements</h2>
              {grouping.mode === "grouped" && (
                <div role="group" aria-label="How to list requirements" className="inline-flex rounded-lg bg-[var(--surface-2)] p-0.5 ring-1 ring-inset ring-[var(--line)]">
                  {(["topics", "all"] as const).map((v) => (
                    <button key={v} aria-pressed={view === v} onClick={() => setView(v)} className={cn("rounded-md px-2.5 py-1 text-xs font-medium", view === v ? "bg-[var(--surface)] text-slate-100 shadow-sm ring-1 ring-[var(--line-strong)]" : "text-slate-500 hover:text-slate-200")}>
                      {v === "topics" ? "By topic" : "All"}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setReviewOpen(!reviewOpen)}
                aria-expanded={reviewOpen}
                title="Quick checks and the optional AI review"
                className="inline-flex h-8 items-center gap-2 rounded-lg px-2.5 text-xs font-medium text-slate-300 ring-1 ring-inset ring-[var(--line-strong)] hover:bg-[var(--surface-2)]"
              >
                <ScanSearch className="size-3.5 text-slate-500" aria-hidden /> Review
                <span className={cn("rounded px-1.5 py-0.5 text-[11px]", review.kind === "issues" || (review.outdated && review.kind !== "not_reviewed") ? "bg-amber-500/15 text-amber-700" : review.kind === "failed" ? "bg-rose-500/15 text-rose-600" : review.kind === "no_issues" ? "bg-emerald-500/15 text-emerald-700" : "bg-[var(--surface-2)] text-slate-500")}>
                  {review.kind === "issues" ? `${review.open} ${review.open === 1 ? "finding" : "findings"}` : review.outdated && review.kind !== "not_reviewed" && review.kind !== "in_progress" ? "Out of date" : review.resolved ? "Resolved" : REVIEW_CHIP[review.kind]}
                </span>
              </button>
              <Button size="sm" onClick={() => guarded(() => setEditing("new"))} disabled={busy}>
                <Plus className="size-3.5" /> Add requirement
              </Button>
            </div>
          </div>

          {reviewOpen && (
            <ReviewPanel
              doc={doc}
              review={response?.ai_review ?? null}
              version={response?.version ?? 0}
              busy={busy}
              onRun={() => void actions.reviewRequirements()}
              onIssue={(id, d) => (d === "accept" ? guarded(() => void actions.resolveIssue(id, d)) : void actions.resolveIssue(id, d))}
              onOpenRequirement={openRequirement}
            />
          )}

          {n === 0 ? (
            <EmptyState icon={<ClipboardList className="size-5" />} title="No requirements yet">
              Add the first one yourself, or describe what is missing in the agent panel.
            </EmptyState>
          ) : (
            <GroupList reqs={reqs} grouping={view === "all" ? plain : grouping} hintCount={hintCount} pending={pendingIds} onOpen={openRequirement} />
          )}
        </>
      )}

      {approveOpen && (
        <ApproveDialog
          doc={doc}
          review={response?.ai_review ?? null}
          version={response?.version ?? 0}
          designExists={designExists}
          onCancel={() => setApproveOpen(false)}
          onApprove={() => {
            setApproveOpen(false);
            setPick(null);
            void actions.approve("requirements");
          }}
        />
      )}
      {guard && (
        <ReopenDialog
          designStatus={designPhase}
          onCancel={() => setGuard(null)}
          onConfirm={() => {
            const run = guard.run;
            setAcknowledged(true);
            setGuard(null);
            run();
          }}
        />
      )}
      {confirmDelete && <DeleteDialog id={confirmDelete} title={reqs.find((r) => r.id === confirmDelete)?.title ?? ""} onCancel={() => setConfirmDelete(null)} onConfirm={() => remove(confirmDelete)} />}
    </div>
  );
}

/** Quiet summary: what it does, for whom, how many. Longer text and the assumptions are one click away. */
function Summary({ doc, open, onToggle }: { doc: NonNullable<ViewProps["state"]["requirements"]>["document"] & object; open: boolean; onToggle: () => void }) {
  const count = (p: string) => doc.requirements.filter((r) => r.priority === p).length;
  return (
    <section aria-label="Summary" className="mb-7">
      <p className={cn("max-w-2xl text-[15px] leading-relaxed text-slate-300", !open && "line-clamp-2")}>{doc.summary}</p>
      <p className="mt-2 text-sm text-slate-500">
        {doc.user_roles.length > 0 && <>For {doc.user_roles.map((r) => r.name).join(", ")} · </>}
        {count("must")} must have, {count("should")} should have, {count("could")} nice to have
      </p>
      <button onClick={onToggle} aria-expanded={open} className="mt-1.5 text-xs font-medium text-[var(--accent)] hover:underline">
        {open ? "Show less" : "More about this project"}
      </button>
      {open && (
        <div className="mt-4 grid gap-6 rounded-xl bg-[var(--surface-2)] p-5 text-sm sm:grid-cols-2">
          {doc.user_roles.length > 0 && (
            <div className="sm:col-span-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Who uses it</h3>
              <ul className="mt-1.5 space-y-1 text-slate-300">
                {doc.user_roles.map((r) => (
                  <li key={r.name}><span className="font-medium text-slate-100">{r.name}</span>: {r.description}</li>
                ))}
              </ul>
            </div>
          )}
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Assumptions the Analyst made</h3>
            {doc.assumptions.length ? <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-300">{doc.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul> : <p className="mt-1.5 text-slate-500">None recorded.</p>}
          </div>
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Deliberately not included</h3>
            {doc.out_of_scope.length ? <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-300">{doc.out_of_scope.map((a, i) => <li key={i}>{a}</li>)}</ul> : <p className="mt-1.5 text-slate-500">None recorded.</p>}
          </div>
        </div>
      )}
    </section>
  );
}
