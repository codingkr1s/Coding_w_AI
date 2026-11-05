import { AlertTriangle, Check, CircleCheckBig, Loader2, ScanSearch, Sparkles } from "lucide-react";
import { useState } from "react";

import { hintsFor } from "../../lib/hints";
import { reviewView } from "../../lib/reqdiff";
import type { AiReview, RequirementsDoc, ReviewIssue } from "../../lib/types";
import { Badge, Button, cn, timeAgo } from "../ui";
import { RequirementChange } from "./ChangeView";

const KIND = { unclear: "Unclear", contradiction: "Contradiction", missing_criteria: "Missing criteria", gap: "Possible gap", untestable: "Not testable", assumption: "Open assumption" } as const;
const SEVERITY = { high: "bg-rose-500", medium: "bg-amber-500", low: "bg-slate-400" } as const;

/**
 * Two clearly separate sources: instant checks computed from the text (no AI), and an AI review that only runs
 * when the person asks for it. "Not reviewed" is never shown as "no issues".
 */
export function ReviewPanel({
  doc,
  review,
  version,
  busy,
  onRun,
  onIssue,
  onOpenRequirement,
}: {
  doc: RequirementsDoc;
  review: AiReview | null;
  version: number;
  busy: boolean;
  onRun: () => void;
  onIssue: (id: string, decision: "accept" | "dismiss") => void;
  onOpenRequirement: (id: string) => void;
}) {
  const view = reviewView(review, version);
  const hints = hintsFor(doc);
  const [showDone, setShowDone] = useState(false);
  const open = review?.issues.filter((i) => i.status === "open") ?? [];
  const done = review?.issues.filter((i) => i.status !== "open") ?? [];

  return (
    <section aria-label="Requirements review" className="mb-6 rounded-xl bg-[var(--surface)] p-5 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
      <div className="grid gap-6 md:grid-cols-[1fr_1.4fr]">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            <ScanSearch className="size-4 text-slate-500" aria-hidden /> Quick checks
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">Instant, computed from your text. No AI involved.</p>
          {hints.length === 0 ? (
            <p className="mt-3 flex items-center gap-2 text-sm text-emerald-600">
              <CircleCheckBig className="size-4" aria-hidden /> Nothing to point out.
            </p>
          ) : (
            <ul className="mt-3 space-y-2">
              {hints.map((h, i) => (
                <li key={i} className="flex gap-2 text-sm leading-snug text-slate-300">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-500" aria-hidden />
                  <span>
                    {h.id ? (
                      <button className="text-left underline decoration-dotted underline-offset-4 hover:text-slate-100" onClick={() => onOpenRequirement(h.id!)}>
                        {h.text}
                      </button>
                    ) : (
                      h.text
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="md:border-l md:border-[var(--line)] md:pl-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                <Sparkles className="size-4 text-[var(--accent)]" aria-hidden /> AI review
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">Asks the Analyst to read everything once. Runs only when you start it.</p>
            </div>
            {view.kind !== "in_progress" && (
              <Button size="sm" variant={view.kind === "not_reviewed" ? "primary" : "secondary"} onClick={onRun} disabled={busy}>
                {view.kind === "not_reviewed" ? "Review requirements with AI" : "Run the review again"}
              </Button>
            )}
          </div>

          <div className="mt-3" role="status" aria-live="polite">
            {view.kind === "not_reviewed" && <p className="text-sm text-slate-400">Not reviewed yet. This is not the same as “no problems”.</p>}
            {view.kind === "in_progress" && (
              <p className="flex items-center gap-2 text-sm text-slate-300">
                <Loader2 className="size-4 animate-spin" aria-hidden /> The Analyst is reviewing {doc.requirements.length} requirements…
              </p>
            )}
            {view.kind === "failed" && (
              <p className="rounded-md bg-rose-500/[0.07] px-3 py-2 text-sm text-rose-300">
                The review failed, so nothing is known yet: {review?.error || "unknown error"}
              </p>
            )}
            {view.kind === "no_issues" && (
              <p className="flex items-center gap-2 text-sm text-emerald-600">
                <CircleCheckBig className="size-4" aria-hidden />
                {view.resolved ? `All ${review!.issues.length} finding${review!.issues.length === 1 ? " is" : "s are"} resolved` : "No issues found"}
                {review ? ` (reviewed version ${review.requirements_version}, ${timeAgo(review.ts)})` : ""}.
              </p>
            )}
            {view.kind === "issues" && (
              <p className="text-sm text-slate-300">
                {view.open} open finding{view.open === 1 ? "" : "s"}. {review?.summary}
              </p>
            )}
            {view.outdated && view.kind !== "not_reviewed" && (
              <p className="mt-1 text-xs text-amber-600">The requirements changed after this review (it looked at version {review!.requirements_version}, now version {version}). Run it again to be sure.</p>
            )}
          </div>

          {open.length > 0 && (
            <ul className="mt-4 space-y-3">
              {open.map((issue) => (
                <IssueCard key={issue.id} issue={issue} doc={doc} busy={busy} onIssue={onIssue} onOpenRequirement={onOpenRequirement} />
              ))}
            </ul>
          )}
          {done.length > 0 && (
            <div className="mt-3">
              <button className="text-xs text-slate-500 underline decoration-dotted underline-offset-4 hover:text-slate-300" aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>
                {showDone ? "Hide" : "Show"} {done.length} resolved finding{done.length === 1 ? "" : "s"}
              </button>
              {showDone && (
                <ul className="mt-2 space-y-1 text-xs text-slate-500">
                  {done.map((d) => (
                    <li key={d.id}>
                      {d.status === "accepted" ? "Applied" : "Dismissed"}: {d.title}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function IssueCard({ issue, doc, busy, onIssue, onOpenRequirement }: { issue: ReviewIssue; doc: RequirementsDoc; busy: boolean; onIssue: (id: string, d: "accept" | "dismiss") => void; onOpenRequirement: (id: string) => void }) {
  const fix = issue.fix[0];
  const before = fix ? doc.requirements.find((r) => r.id === fix.id) : undefined;
  return (
    <li className="rounded-lg bg-[var(--surface-2)] p-3.5 ring-1 ring-inset ring-[var(--line)]">
      <div className="flex items-start gap-2.5">
        <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", SEVERITY[issue.severity])} title={`${issue.severity} severity`} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-slate-100">{issue.title}</h3>
            <Badge tone="slate">{KIND[issue.kind]}</Badge>
          </div>
          <p className="mt-1 text-sm leading-relaxed text-slate-300">{issue.explanation}</p>
          {issue.requirement_ids.length > 0 && (
            <p className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
              Affects
              {issue.requirement_ids.map((id) => (
                <button key={id} onClick={() => onOpenRequirement(id)} className="rounded bg-[var(--surface)] px-1.5 py-0.5 font-mono text-[11px] text-slate-300 ring-1 ring-inset ring-[var(--line-strong)] hover:text-slate-100">
                  {id}
                </button>
              ))}
            </p>
          )}
          {fix && (
            <div className="mt-3 rounded-md bg-[var(--surface)] p-3 ring-1 ring-inset ring-[var(--line)]">
              <div className="mb-2 text-xs font-medium text-slate-400">{before ? `Proposed change to ${fix.id}` : "Proposed new requirement"}</div>
              {before ? <RequirementChange before={before} after={fix} /> : <p className="text-sm text-slate-100">{fix.title}: {fix.statement}</p>}
            </div>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {fix ? (
              <Button size="sm" variant="primary" disabled={busy} onClick={() => onIssue(issue.id, "accept")}>
                <Check className="size-3.5" /> {before ? "Apply this change" : "Add this requirement"}
              </Button>
            ) : (
              issue.requirement_ids[0] && (
                <Button size="sm" onClick={() => onOpenRequirement(issue.requirement_ids[0])}>
                  Open {issue.requirement_ids[0]}
                </Button>
              )
            )}
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onIssue(issue.id, "dismiss")}>
              Dismiss
            </Button>
            {fix && <span className="text-xs text-slate-500">Nothing changes until you apply it.</span>}
          </div>
        </div>
      </div>
    </li>
  );
}
