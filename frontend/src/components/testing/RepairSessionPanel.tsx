import { Check, ChevronDown, CircleSlash, Loader2, Sparkles, Square } from "lucide-react";
import { useState } from "react";

import { api } from "../../lib/api";
import { GROUP_STATUS, pipelineIndex, REPAIR_PIPELINE, REPAIR_STEP, sessionActive, sessionHeadline } from "../../lib/testing";
import type { GroupRepair, RepairSession } from "../../lib/types";
import { Badge, Button, Card, cn } from "../ui";

/** "Fix failing tests with AI": live progress of the session, the real before/after counts, every group's state,
 *  the focused decisions it needs from the developer, and what is left. Nothing here applies a change: validated
 *  repairs are approved in the repair card below. */
export function RepairSessionPanel({ projectId, session, busy, onError }: {
  projectId: string; session: RepairSession; busy: boolean; onError: (message: string | null) => void;
}) {
  const [pending, setPending] = useState(false);
  const active = sessionActive(session, busy);
  const act = async (fn: () => Promise<unknown>) => {
    if (pending) return;
    setPending(true);
    onError(null);
    try { await fn(); } catch (e) { onError(e instanceof Error ? e.message : String(e)); } finally { setPending(false); }
  };
  const current = pipelineIndex(session.step);
  const finished = ["completed", "partial", "blocked", "stopped"].includes(session.status);
  const retrying = session.step === "regression_retry";
  const tone = session.status === "completed" ? "emerald" : session.status === "awaiting_approval" ? "sky"
    : session.status === "blocked" ? "rose" : session.status === "partial" || session.status === "stopped" ? "amber" : "violet";
  const groups = session.groups;
  return (
    <Card className="mb-5 p-4" aria-label="Fix failing tests with AI">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Sparkles className="size-4 text-[var(--accent)]" aria-hidden />
        <h2 className="text-sm font-semibold text-slate-100">Fix failing tests with AI</h2>
        <Badge tone={tone}>{active ? "Working" : session.status === "awaiting_approval" ? "Awaiting approval" : REPAIR_STEP[session.status as keyof typeof REPAIR_STEP] ?? session.status}</Badge>
        <span className="text-xs text-slate-500">{session.diagnoses} AI diagnos{session.diagnoses === 1 ? "is" : "es"} · {session.applied} applied</span>
        {active && (
          <Button size="sm" variant="ghost" className="ml-auto" disabled={pending} onClick={() => void act(() => api.stopFixTests(projectId))}>
            <Square className="size-3.5" aria-hidden /> Stop after this step
          </Button>
        )}
      </div>

      <p className="text-sm text-slate-200" role="status" aria-live="polite">{sessionHeadline(session, busy)}</p>
      {session.detail && <p className="mt-1 text-xs text-slate-400">{session.detail}</p>}

      {!finished && (
        <ol className="mt-3 flex flex-wrap gap-1.5 text-[11px]" aria-label="Repair progress">
          {REPAIR_PIPELINE.map((p, i) => {
            const here = i === current;
            const done = current > i;
            return (
              <li key={p.step} aria-current={here ? "step" : undefined}
                className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 ring-1 ring-inset",
                  here ? (retrying ? "bg-amber-500/10 text-amber-300 ring-amber-400/40" : "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/40")
                    : done ? "text-slate-300 ring-[var(--line)]" : "text-slate-500 ring-[var(--line)]")}>
                {here && active ? <Loader2 className="size-3 animate-spin" aria-hidden /> : done ? <Check className="size-3" aria-hidden /> : null}
                {here && retrying ? REPAIR_STEP.regression_retry : p.label}
              </li>
            );
          })}
        </ol>
      )}

      <dl className="mt-3 grid max-w-md grid-cols-3 gap-2 text-xs">
        <Count label="Failing at start" value={session.before.failed} />
        <Count label="Failing now" value={session.after.failed} strong />
        <Count label="Passing now" value={session.after.passed} />
      </dl>

      {groups.length > 0 && (
        <ul className="mt-4 space-y-2" aria-label="Failure groups in this session">
          {groups.map((g) => <GroupRow key={g.key} g={g} busy={busy || pending}
            onDecide={(decision) => void act(() => api.fixTests(projectId, [g.key], decision))}
            onRetry={() => void act(() => api.fixTests(projectId, [g.key]))} />)}
        </ul>
      )}

      {finished && session.blockers.length > 0 && (
        <section className="mt-4 rounded-lg p-3 ring-1 ring-inset ring-amber-400/30" aria-label="What is left">
          <h3 className="text-xs font-semibold text-slate-200">What is left, and why</h3>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-xs text-slate-300">
            {session.blockers.map((b, i) => <li key={i}>{b}</li>)}
          </ul>
          <p className="mt-2 text-xs text-slate-500">
            Wingman never weakens a test to make it pass and never applies a change that was not validated. Answer the
            open questions above, retry a single group, or inspect the code yourself.
          </p>
        </section>
      )}

      {finished && session.status !== "completed" && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="primary" disabled={busy || pending} onClick={() => void act(() => api.fixTests(projectId))}>
            <Sparkles className="size-4" aria-hidden /> Start the fix again
          </Button>
          <span className="text-xs text-slate-500">A new start passes the rejected candidates to the Tester as feedback; identical candidates are never validated twice.</span>
        </div>
      )}
    </Card>
  );
}

function Count({ label, value, strong }: { label: string; value?: number; strong?: boolean }) {
  return (
    <div className="rounded-lg bg-[var(--surface-2)] px-2.5 py-1.5 ring-1 ring-inset ring-[var(--line)]">
      <dt className="text-slate-500">{label}</dt>
      <dd className={cn("tabular-nums", strong ? "text-base font-semibold text-slate-100" : "text-slate-300")}>{value ?? "–"}</dd>
    </div>
  );
}

function GroupRow({ g, busy, onDecide, onRetry }: {
  g: GroupRepair; busy: boolean; onDecide: (d: "code" | "tests") => void; onRetry: () => void;
}) {
  const [open, setOpen] = useState(g.status === "needs_decision");
  const s = GROUP_STATUS[g.status] ?? { label: g.status, tone: "slate" as const };
  return (
    <li className="rounded-lg bg-[var(--surface-2)] px-3 py-2 ring-1 ring-inset ring-[var(--line)]">
      <div className="flex flex-wrap items-center gap-2">
        {g.status === "working" ? <Loader2 className="size-3.5 animate-spin text-[var(--accent)]" aria-hidden />
          : g.status === "unresolved" ? <CircleSlash className="size-3.5 text-rose-400" aria-hidden /> : null}
        <span className="min-w-0 flex-1 text-sm text-slate-200">{g.title}</span>
        <span className="text-xs text-slate-500">{g.tests.length} test{g.tests.length === 1 ? "" : "s"}</span>
        <Badge tone={s.tone}>{s.label}</Badge>
        {g.attempts.length > 0 && (
          <button onClick={() => setOpen(!open)} aria-expanded={open}
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden />
            {g.attempts.length} attempt{g.attempts.length === 1 ? "" : "s"}
          </button>
        )}
      </div>
      {g.reason && g.status !== "needs_decision" && <p className="mt-1 text-xs text-slate-400">{g.reason}</p>}
      {g.status === "needs_decision" && (
        <div className="mt-2 rounded-md p-2 ring-1 ring-inset ring-amber-400/30" role="group" aria-label="Decision needed">
          <p className="text-xs text-slate-200">{g.question || g.reason}</p>
          <p className="mt-1 text-[11px] text-slate-500">The requirement is ambiguous. Wingman does not choose for you and does not weaken the test; your answer is binding for this group.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => onDecide("code")}>The test is right: fix the code</Button>
            <Button size="sm" disabled={busy} onClick={() => onDecide("tests")}>The application is right: correct the test</Button>
          </div>
        </div>
      )}
      {(g.status === "unresolved" || g.status === "rejected") && (
        <Button size="sm" variant="ghost" className="mt-1" disabled={busy} onClick={onRetry}>Fix this group again (narrower, with the rejected attempts as feedback)</Button>
      )}
      {open && g.attempts.length > 0 && (
        <ol className="mt-2 space-y-1 border-t border-[var(--line)] pt-2 text-xs">
          {g.attempts.map((a, i) => (
            <li key={i} className="text-slate-400">
              <span className="font-medium text-slate-300">{i + 1}. {a.strategy}</span> · {a.classification.replace(/_/g, " ")}
              {a.files.length > 0 && <> · <span className="font-mono">{a.files.join(", ")}</span></>}
              {" → "}<span className={a.outcome === "improvement" ? "tone-success" : a.outcome === "regression" || a.outcome === "collection_failed" ? "tone-danger" : "text-slate-300"}>{a.outcome.replace(/_/g, " ")}</span>
              {a.summary && <div className="text-slate-500">{a.summary}</div>}
              {a.regressed.length > 0 && <div className="tone-danger">Would have broken: {a.regressed.slice(0, 8).join(", ")}{a.regressed.length > 8 ? ` (+${a.regressed.length - 8})` : ""}</div>}
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}
