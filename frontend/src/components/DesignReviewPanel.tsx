import { Bot, ChevronDown, CircleCheck, Info, Loader2, ShieldCheck, Sparkles, TriangleAlert, Wrench } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import { aiBlockedReason, pluralize, repairsFor } from "../lib/designReview";
import { reviewFreshness } from "../lib/testing";
import { resolveRef } from "../lib/refs";
import type { DesignQuality, FindingGroup, Repair, ReviewReport, Trace } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { Badge, Button, Card, cn, RefChip } from "./ui";

const RECONCILED: Record<string, string> = {
  still_open: "still open", new: "new", uncertain: "uncertain (not reported again)", resolved: "resolved (AI judgement)",
  superseded: "superseded (element removed)",
};

const SEVERITY = {
  error: { icon: TriangleAlert, tone: "danger", label: "Blocking" },
  warning: { icon: TriangleAlert, tone: "warning", label: "Warnings" },
  info: { icon: Info, tone: "info", label: "Notes" },
} as const;

export interface ReviewPanelProps {
  projectId: string;
  tick: number;
  review: ReviewReport | null;
  quality: DesignQuality | null | undefined;
  trace: Trace | null;
  busy: boolean;
  busyLabel: string;
  /** the last repair or fix result Wingman reported (from the chat), shown so the outcome is visible here too */
  lastResult: string | null;
  onSelect: (ref: string) => void;
  onRepair: (repairIds: string[]) => void;
  onAskArchitect: (groupKeys: string[]) => void;
  /** the current design version (the AI review may be for an older one) */
  designVersion?: number;
  /** re-run the AI review on the current design (one AI call; read-only for the design) */
  onRereview?: () => void;
}

/**
 * The design review grouped by root cause. Each group says what is wrong in plain words, which elements it affects,
 * and offers only the actions that exist for it: a deterministic repair (no AI call), a suggested fix that needs the
 * developer's approval, or a targeted Architect revision (one AI call).
 */
export function DesignReviewPanel(props: ReviewPanelProps) {
  const { review, quality, busy, busyLabel, lastResult } = props;
  const { data: budget } = useRemote(() => api.budget(props.projectId), props.tick);
  if (!review) return <p className="text-sm text-slate-500">The Design Reviewer has not reviewed this design yet.</p>;
  if (!quality) {
    // No grouped assessment (e.g. no requirements to check against): show the stored findings as they are.
    return (
      <div className="space-y-2">
        <p className="text-sm text-slate-400">{review.summary}</p>
        {review.findings.map((f) => {
          const { icon: Icon, tone } = SEVERITY[f.severity];
          return (
            <Card key={f.id} className="flex gap-3 p-3.5">
              <Icon className={cn("mt-0.5 size-4 shrink-0", `tone-${tone}`)} aria-hidden />
              <p className="text-sm text-slate-200">{f.message}</p>
            </Card>
          );
        })}
      </div>
    );
  }

  const aiBlocked = aiBlockedReason(budget);
  const safe = quality.repairs.filter((r) => r.safe);
  const working = busy && /repairing the design|fixing design issues/.test(busyLabel);
  const reviewing = busy && /re-running the AI design review/.test(busyLabel);
  const fresh = reviewFreshness(review.ai_design_version, props.designVersion ?? 0);
  const reconciled = Object.entries(review.reconciled ?? {}).filter(([, n]) => n > 0);
  const total = quality.groups.reduce((n, g) => n + g.finding_ids.length, 0);

  return (
    <div className="space-y-5">
      <Card className="flex items-start gap-3 p-4">
        <Bot className="mt-0.5 size-5 shrink-0 text-amber-300" aria-hidden />
        <div className="min-w-0 flex-1 text-sm">
          <div className="font-medium text-slate-100">Design Reviewer</div>
          <p className="mt-0.5 text-slate-300">
            {quality.blocking > 0
              ? `${pluralize(quality.blocking, "blocking finding")} from ${pluralize(quality.blocking_groups, "root cause")}. Normal approval is blocked until they are resolved.`
              : total
                ? "No blocking problems. The warnings and notes below are worth a look before you approve."
                : "No findings: the design passed every check."}
          </p>
          {total > quality.groups.length && (
            <p className="mt-1 text-xs text-slate-500">
              {pluralize(total, "finding")} grouped into {pluralize(quality.groups.length, "problem")} by cause.
            </p>
          )}
          <p className="mt-2 text-xs text-slate-500">
            Rule checks run without AI and are always for the current design. The AI review is a semantic judgement: it
            costs an AI call, its results can vary, and a review without findings is not a guarantee.
          </p>
          <div className={cn("mt-3 flex flex-wrap items-center gap-2 rounded-lg p-2.5 text-xs ring-1 ring-inset",
            fresh.state === "stale" ? "bg-tone-warning ring-amber-400/25" : "ring-[var(--line)]")} data-review-freshness={fresh.state}>
            <span className={cn("min-w-0 flex-1", fresh.state === "stale" ? "tone-warning" : "text-slate-400")}>{fresh.text}</span>
            {props.onRereview && (
              <Button size="sm" variant={fresh.state === "current" ? "secondary" : "primary"} disabled={busy || !!aiBlocked}
                onClick={props.onRereview} title={aiBlocked ?? "Reviews the current design version again. The design itself is not changed."}>
                {reviewing ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Sparkles className="size-3.5" aria-hidden />} Re-run AI review
              </Button>
            )}
            <Badge tone="violet">1 AI call · uses the budget</Badge>
          </div>
          {aiBlocked && <p className="mt-1 text-xs tone-warning">{aiBlocked}</p>}
          {reconciled.length > 0 && (
            <p className="mt-2 text-xs text-slate-400">
              Last re-review (design v{review.ai_design_version}): {reconciled.map(([k, n]) => `${n} ${RECONCILED[k] ?? k}`).join(" · ")}.
            </p>
          )}
        </div>
        {safe.length > 1 && (
          <Button size="sm" onClick={() => props.onRepair(safe.map((r) => r.id))} disabled={busy}>
            <ShieldCheck className="size-4" aria-hidden /> Apply {safe.length} safe repairs
          </Button>
        )}
      </Card>

      {working && (
        <p role="status" className="flex items-center gap-2 rounded-lg bg-tone-info p-3 text-sm tone-info">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          {/repairing/.test(busyLabel)
            ? "Applying the repair and re-checking the design (no AI call)…"
            : "The Architect is revising the chosen problems (one AI call), then Wingman re-checks the design…"}
        </p>
      )}
      {!working && lastResult && (
        <p role="status" className="rounded-lg bg-tone-neutral p-3 text-sm text-slate-300">
          <span className="font-medium text-slate-100">Last fix: </span>
          {lastResult}
        </p>
      )}

      {(["error", "warning", "info"] as const).map((severity) => {
        const groups = quality.groups.filter((g) => g.severity === severity);
        if (!groups.length) return null;
        return (
          <section key={severity} aria-labelledby={`review-${severity}`}>
            <h3 id={`review-${severity}`} className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              {SEVERITY[severity].label} · {groups.length}
            </h3>
            <div className="space-y-2">
              {groups.map((g) => (
                <GroupCard key={g.key} group={g} repairs={repairsFor(g, quality)} aiBlocked={aiBlocked} {...props} />
              ))}
            </div>
          </section>
        );
      })}
      {reviewing && (
        <p role="status" className="flex items-center gap-2 rounded-lg bg-tone-info p-3 text-sm tone-info">
          <Loader2 className="size-4 animate-spin" aria-hidden /> The Design Reviewer is re-checking design v{props.designVersion} (one AI call). Existing findings stay until it finishes.
        </p>
      )}
      {(review.closed ?? []).length > 0 && (
        <details className="rounded-xl bg-[var(--surface)] px-4 py-3 ring-1 ring-inset ring-[var(--line)]">
          <summary className="cursor-pointer text-sm font-medium text-slate-200">Closed by AI re-reviews · {review.closed!.length}</summary>
          <ul className="mt-2 space-y-2 text-xs">
            {review.closed!.map((f) => (
              <li key={`${f.id}-${f.reconciliation}`} className="flex flex-wrap gap-2">
                <Badge tone={f.reconciliation === "superseded" ? "slate" : "emerald"}>{f.reconciliation === "superseded" ? "superseded" : "resolved (AI judgement)"}</Badge>
                <span className="min-w-0 flex-1 text-slate-300">{f.message}<span className="block text-slate-500">{f.status_note}</span></span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {total === 0 && (
        <p className="flex items-center gap-2 text-sm tone-success">
          <CircleCheck className="size-4" aria-hidden /> The design passed every check.
        </p>
      )}
    </div>
  );
}

function GroupCard({
  group, repairs, aiBlocked, trace, busy, onSelect, onRepair, onAskArchitect, projectId,
}: ReviewPanelProps & { group: FindingGroup; repairs: Repair[]; aiBlocked: string | null }) {
  const { icon: Icon, tone } = SEVERITY[group.severity];
  const [open, setOpen] = useState(false);
  const count = group.finding_ids.length;
  const id = cssId(group.key);
  // An AI fix is offered where no deterministic repair exists and the problem is worth an AI call (not for notes).
  const askable = group.severity !== "info" && !repairs.some((r) => r.safe);
  const askBlocked = group.fix_unchanged
    ? "The Architect already returned this design unchanged for this problem; asking again would repeat the same call. Describe the fix yourself under “Request a change” below."
    : aiBlocked;
  const isRequirement = (e: string) => /^REQ-\d+$/.test(e);
  const requirements = group.elements.filter(isRequirement);
  const others = group.elements.filter((e) => !isRequirement(e));
  return (
    <div data-group={group.key} className="rounded-xl bg-[var(--surface)] shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
      <div className="flex gap-3 px-4 py-3">
        <Icon className={cn("mt-0.5 size-4 shrink-0", `tone-${tone}`)} aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start gap-x-2 gap-y-1">
            <h4 className="min-w-0 flex-1 text-sm font-medium leading-snug text-slate-100">{group.title}</h4>
            <span className="flex shrink-0 gap-1.5">
              {count > 1 && <Badge tone={group.severity === "error" ? "rose" : "slate"}>{count} findings</Badge>}
              <Badge tone={group.source === "rule" ? "slate" : "violet"}>{group.source === "rule" ? "rule check" : "AI review"}</Badge>
              {group.source === "llm" && <Badge tone={group.status === "accepted" ? "emerald" : group.status === "revised" ? "amber" : "slate"}>
                {group.status === "accepted" ? "accepted" : group.status === "revised" ? "revised · not re-checked" : group.status === "uncertain" ? "uncertain · not reported again" : "open"}</Badge>}
            </span>
          </div>
          {group.explanation && <p className={cn("mt-1 text-sm leading-relaxed text-slate-400", !open && "line-clamp-2")}>{group.explanation}</p>}
          {group.source === "llm" && group.status_note && <p className="mt-1 text-xs text-slate-500">{group.status_note}</p>}
          {group.source === "llm" && <FindingStatus projectId={projectId} group={group} busy={busy} />}
          {others.length > 0 && !open && (
            <p className="mt-1 truncate text-xs text-slate-500">Affects {others.slice(0, 4).join(", ")}{others.length > 4 ? ` and ${others.length - 4} more` : ""}</p>
          )}

          {repairs.map((r) => (
            <RepairCard key={r.id} repair={r} busy={busy} onApply={() => onRepair([r.id])} />
          ))}

          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            {askable && (
              <>
                <Button size="sm" onClick={() => onAskArchitect([group.key])} disabled={busy || !!askBlocked} aria-describedby={`ai-${id}`}>
                  <Sparkles className="size-3.5" aria-hidden /> Ask the Architect to fix
                </Button>
                <span id={`ai-${id}`} className="text-xs text-slate-500">
                  {askBlocked ?? "One AI call (uses the AI budget). Only this problem is sent; the result is re-checked."}
                </span>
              </>
            )}
            <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={`details-${id}`}
              className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
              <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden /> {open ? "Hide details" : "Show full finding"}
            </button>
          </div>

          {open && (
            <div id={`details-${id}`} className="mt-3 space-y-3 border-t border-[var(--line)] pt-3 text-xs">
              <div>
                <div className="font-medium text-slate-300">{count > 1 ? `The ${count} original findings` : "Original finding"}</div>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-400">
                  {group.messages.map((m, i) => <li key={i}>{m}</li>)}
                </ul>
              </div>
              {requirements.length > 0 && (
                <div>
                  <div className="font-medium text-slate-300">Relevant requirements</div>
                  <div className="mt-1 flex flex-wrap gap-1">{requirements.map((ref) => <RefChip key={ref} id={resolveRef(ref, trace)} onSelect={onSelect} />)}</div>
                </div>
              )}
              {others.length > 0 && (
                <div>
                  <div className="font-medium text-slate-300">Affected UML elements ({others.length})</div>
                  <div className="mt-1 flex flex-wrap gap-1">{others.map((ref) => <RefChip key={ref} id={resolveRef(ref, trace)} onSelect={onSelect} />)}</div>
                </div>
              )}
              {group.suggestion && (
                <p className="flex gap-1.5 text-slate-400"><Wrench className="mt-0.5 size-3 shrink-0" aria-hidden /> <span><span className="font-medium text-slate-300">Suggested resolution: </span>{group.suggestion}</span></p>
              )}
              <p className="text-slate-500">
                {group.source === "rule"
                  ? "After any fix, the rule checks run again automatically (no AI); this problem disappears only when the model is consistent."
                  : "AI findings are not re-checked automatically after a fix (that would be another AI review); they stay listed until a new review or your judgement closes them."}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Accept an AI finding with a reason (it stops blocking; recorded) or reopen it. No AI call. */
function FindingStatus({ projectId, group, busy }: { projectId: string; group: FindingGroup; busy: boolean }) {
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = async (status: "accepted" | "open") => {
    setError(null);
    try {
      for (const id of group.finding_ids) await api.setFindingStatus(projectId, id, status, reason);   // the whole group
      setEditing(false);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  if (group.status === "accepted") return <button className="mt-1.5 text-xs font-medium text-[var(--accent)] hover:underline" disabled={busy} onClick={() => void set("open")}>Reopen</button>;
  return editing ? (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <input aria-label="Why is this finding acceptable?" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why is it acceptable? (recorded)"
        className="h-8 min-w-0 flex-1 rounded-md bg-[var(--surface)] px-2 text-sm ring-1 ring-inset ring-[var(--line-strong)]" />
      <Button size="sm" disabled={busy || reason.trim().length < 5} onClick={() => void set("accepted")}>Accept finding</Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
      {error && <span role="alert" className="text-xs tone-danger">{error}</span>}
    </div>
  ) : <button className="mt-1.5 text-xs font-medium text-[var(--accent)] hover:underline" disabled={busy} onClick={() => setEditing(true)}>Accept this finding…</button>;
}

function RepairCard({ repair, busy, onApply }: { repair: Repair; busy: boolean; onApply: () => void }) {
  const [open, setOpen] = useState(repair.safe);
  const [checked, setChecked] = useState(false);
  return (
    <div className={cn("mt-3 rounded-lg p-3 ring-1 ring-inset", repair.safe ? "bg-tone-success ring-emerald-400/20" : "bg-tone-neutral ring-[var(--line)]")}>
      <div className="flex flex-wrap items-center gap-2">
        {repair.safe ? (
          <span className="inline-flex items-center gap-1 text-xs font-medium tone-success"><ShieldCheck className="size-3.5" aria-hidden /> Safe repair · no AI call</span>
        ) : (
          <span className="inline-flex items-center gap-1 text-xs font-medium tone-warning"><Wrench className="size-3.5" aria-hidden /> Suggested fix · needs your approval</span>
        )}
      </div>
      <p className="mt-1 text-sm font-medium text-slate-100">{repair.title}</p>
      <p className="mt-0.5 text-sm text-slate-400">{repair.explanation}</p>
      {open ? (
        <>
          <div className="mt-2 text-xs">
            <div className="font-medium text-slate-300">What changes</div>
            <ul className="mt-1 space-y-0.5 text-slate-400">
              {repair.changes.slice(0, 12).map((c, i) => (
                <li key={i}>
                  <span className="font-mono text-slate-300">{c.element}</span>: {c.before} → {c.after}
                </li>
              ))}
              {repair.changes.length > 12 && <li>… and {repair.changes.length - 12} more</li>}
            </ul>
            <p className="mt-1.5 text-slate-500">Evidence: {repair.evidence}</p>
            <p className="mt-0.5 text-slate-500">Saved as a new design version; the current one stays in the history.</p>
          </div>
          {!repair.safe && (
            <label className="mt-2 flex items-center gap-2 text-xs text-slate-300">
              <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
              I checked this change and want it in the design
            </label>
          )}
          <Button size="sm" className="mt-2" onClick={onApply} disabled={busy || (!repair.safe && !checked)}>
            {repair.safe ? "Apply safe repair" : "Apply this fix"}
          </Button>
        </>
      ) : (
        <Button size="sm" className="mt-2" onClick={() => setOpen(true)}>
          Review suggested fix
        </Button>
      )}
    </div>
  );
}

function cssId(key: string): string {
  return key.replace(/[^a-zA-Z0-9_-]/g, "_");
}
