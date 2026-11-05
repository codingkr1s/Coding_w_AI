import { ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, Pencil, Trash2, Waypoints } from "lucide-react";
import { useState } from "react";

import type { AssistAction, Clarifications, HistoryEntry, Requirement, RequirementsDoc, Suggestion, TraceRow } from "../../lib/types";
import { Button, cn, RefChip, timeAgo } from "../ui";
import { AskAiMenu } from "./AskAiMenu";
import { PRIORITY } from "./GroupList";
import { SuggestionCard } from "./SuggestionCard";

const SOURCE_TEXT: Record<string, string> = {
  description: "Your project description",
  assumption: "An assumption the Analyst made",
  "developer edit": "Edited by you",
  "developer request": "Your request to the Analyst",
  "AI suggestion": "Accepted AI suggestion",
  "AI review": "Accepted AI review finding",
};

function Criterion({ text }: { text: string }) {
  const parts = text.split(/\b(Given|when|then|When|Then)\b/);
  return (
    <>
      {parts.map((p, i) => (/^(Given|when|then|When|Then)$/.test(p) ? <b key={i} className="font-semibold text-slate-100">{p}</b> : <span key={i}>{p}</span>))}
    </>
  );
}

/** Level 2 (what it says, how it is tested, what you can do) and Level 3 (technical details, on request). */
export function RequirementDetail({
  req,
  doc,
  groupLabel,
  position,
  version,
  clarifications,
  history,
  trace,
  hasDesign,
  suggestions,
  selected,
  busy,
  onSelect,
  onBack,
  onStep,
  onEdit,
  onDelete,
  onPriority,
  onAsk,
  onFree,
  onResolve,
  onBlueprint,
}: {
  req: Requirement;
  doc: RequirementsDoc;
  groupLabel: string | null;
  position: { index: number; total: number };
  version: number;
  clarifications: Clarifications | null;
  history: HistoryEntry[];
  trace?: TraceRow;
  hasDesign: boolean;
  suggestions: Suggestion[];
  selected: string | null;
  busy: boolean;
  onSelect: (id: string) => void;
  onBack: () => void;
  onStep: (delta: number) => void;
  onEdit: () => void;
  onDelete: () => void;
  onPriority: (p: Requirement["priority"]) => void;
  onAsk: (action: AssistAction) => void;
  onFree: () => void;
  onResolve: (id: string, decision: "accept" | "reject") => void;
  onBlueprint: () => void;
}) {
  const [tech, setTech] = useState(false);
  const links: [string, string[], (id: string) => string][] = trace
    ? [
        ["Use cases", trace.use_cases, (id) => id],
        ["Classes", trace.classes, (id) => `class:${id}`],
        ["Sequences", trace.sequences, (id) => id],
        ["Components", trace.components, (id) => `component:${id}`],
        ["Code files", trace.code, (id) => `file:${id}`],
        ["Tests", trace.tests, (id) => id],
      ]
    : [];
  const questions = new Map((clarifications?.rounds ?? []).flatMap((r) => r.questions.map((q) => [q.id, { q, a: r.answers.find((a) => a.question_id === q.id) }] as const)));
  const mine = history.filter((h) => h.artefact === "requirements" && h.summary.includes(req.id)).slice(-5).reverse();

  return (
    <article aria-label={req.title}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <button onClick={onBack} className="inline-flex items-center gap-1.5 rounded-md py-1 pr-2 text-sm text-slate-400 hover:text-slate-100">
          <ArrowLeft className="size-4" aria-hidden /> {groupLabel ? `All requirements · ${groupLabel}` : "All requirements"}
        </button>
        <div className="flex items-center gap-1 text-xs text-slate-500">
          <span aria-live="polite">{position.index + 1} of {position.total}</span>
          <button onClick={() => onStep(-1)} disabled={position.index === 0} aria-label="Previous requirement" className="rounded-md p-1.5 hover:bg-[var(--surface-2)] disabled:opacity-30"><ChevronLeft className="size-4" /></button>
          <button onClick={() => onStep(1)} disabled={position.index >= position.total - 1} aria-label="Next requirement" className="rounded-md p-1.5 hover:bg-[var(--surface-2)] disabled:opacity-30"><ChevronRight className="size-4" /></button>
        </div>
      </div>

      <div className="rounded-xl bg-[var(--surface)] p-6 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
        <h2 className="text-xl font-semibold leading-snug tracking-tight text-slate-100">{req.title}</h2>
        <p className="mt-3 text-base leading-relaxed text-slate-300">{req.statement}</p>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <div role="radiogroup" aria-label="Priority" className="inline-flex rounded-lg bg-[var(--surface-2)] p-0.5 ring-1 ring-inset ring-[var(--line)]">
            {(["must", "should", "could"] as const).map((p) => (
              <button
                key={p}
                role="radio"
                aria-checked={req.priority === p}
                title={PRIORITY[p].help}
                disabled={busy}
                onClick={() => req.priority !== p && onPriority(p)}
                className={cn("flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-60", req.priority === p ? "bg-[var(--surface)] text-slate-100 shadow-sm ring-1 ring-[var(--line-strong)]" : "text-slate-500 hover:text-slate-200")}
              >
                <span className={cn("size-1.5 rounded-full", PRIORITY[p].dot)} aria-hidden />
                {PRIORITY[p].label}
              </button>
            ))}
          </div>
          {req.type === "non-functional" && <span className="text-xs text-slate-500">Quality requirement (how well, not what)</span>}
        </div>

        <h3 className="mb-2 mt-7 text-xs font-semibold uppercase tracking-wider text-slate-500">How we will know it works</h3>
        {req.acceptance_criteria.length === 0 ? (
          <p className="rounded-md bg-amber-500/10 px-3 py-2 text-sm text-amber-700">There is no way to test this yet. Add a criterion by editing it, or ask the AI to check for missing details.</p>
        ) : (
          <ol className="space-y-2">
            {req.acceptance_criteria.map((c, i) => (
              <li key={i} className="flex gap-3 rounded-lg bg-[var(--surface-2)] px-3.5 py-2.5 text-sm leading-relaxed text-slate-300">
                <span className="font-mono text-xs leading-6 text-slate-500">{i + 1}</span>
                <span><Criterion text={c} /></span>
              </li>
            ))}
          </ol>
        )}

        <div className="mt-7 flex flex-wrap items-start gap-x-6 gap-y-3 border-t border-[var(--line)] pt-5">
          <div>
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Change it yourself</div>
            <div className="flex gap-2">
              <Button onClick={onEdit} disabled={busy} title="Edit the text directly. No AI, saved instantly.">
                <Pencil className="size-4" /> Edit manually
              </Button>
              <Button variant="ghost" onClick={onDelete} disabled={busy} aria-label={`Delete ${req.title}`} title="Delete this requirement">
                <Trash2 className="size-4" />
              </Button>
            </div>
          </div>
          <div>
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Or get help</div>
            <AskAiMenu disabled={busy} onPick={onAsk} onFree={onFree} />
          </div>
        </div>
      </div>

      {suggestions.length > 0 && (
        <div className="mt-4 space-y-3">
          {suggestions.map((s) => (
            <SuggestionCard key={s.id} suggestion={s} doc={doc} busy={busy} onResolve={(d) => onResolve(s.id, d)} />
          ))}
        </div>
      )}

      <div className="mt-4">
        <button onClick={() => setTech(!tech)} aria-expanded={tech} className="inline-flex items-center gap-1.5 rounded-md py-1 text-sm text-slate-400 hover:text-slate-100">
          <ChevronDown className={cn("size-4 transition-transform", !tech && "-rotate-90")} aria-hidden /> Technical details
        </button>
        {tech && (
          <dl className="mt-2 grid gap-x-8 gap-y-4 rounded-xl bg-[var(--surface-2)] p-5 text-sm sm:grid-cols-[8rem_1fr]">
            <dt className="text-slate-500">ID</dt>
            <dd className="font-mono text-slate-200">{req.id}</dd>
            <dt className="text-slate-500">Kind</dt>
            <dd className="text-slate-200">{req.type === "functional" ? "Functional" : "Non-functional"} · {PRIORITY[req.priority].label}</dd>
            <dt className="text-slate-500">Document version</dt>
            <dd className="text-slate-200">v{version}</dd>
            <dt className="text-slate-500">Where it came from</dt>
            <dd>
              {req.source.length === 0 ? (
                <span className="text-slate-500">Not recorded</span>
              ) : (
                <ul className="space-y-1.5">
                  {req.source.map((s) => {
                    const hit = questions.get(s);
                    return (
                      <li key={s} className="text-slate-300">
                        {hit ? (
                          <>
                            <span className="font-mono text-xs text-slate-500">{s}</span> {hit.q.question}
                            <span className="block text-xs text-slate-500">{hit.a ? (hit.a.used_default ? `Default used: ${hit.q.default}` : `Your answer: ${hit.a.answer}`) : "Not answered"}</span>
                          </>
                        ) : (
                          SOURCE_TEXT[s] ?? s
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </dd>
            <dt className="text-slate-500">Linked work</dt>
            <dd>
              {!hasDesign ? (
                <span className="text-slate-500">Nothing yet. Links appear once the design exists.</span>
              ) : links.every(([, ids]) => ids.length === 0) ? (
                <span className="text-rose-600">Not referenced by any design element yet.</span>
              ) : (
                <div className="space-y-1.5">
                  {links.filter(([, ids]) => ids.length).map(([label, ids, key]) => (
                    <div key={label} className="flex flex-wrap items-center gap-1.5">
                      <span className="w-24 shrink-0 text-xs text-slate-500">{label}</span>
                      {ids.map((id) => <RefChip key={id} id={key(id)} onSelect={onSelect} active={selected === id} />)}
                    </div>
                  ))}
                </div>
              )}
              <button onClick={onBlueprint} className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
                <Waypoints className="size-3" aria-hidden /> Open in Living Blueprint
              </button>
            </dd>
            {mine.length > 0 && (
              <>
                <dt className="text-slate-500">Recent changes</dt>
                <dd>
                  <ul className="space-y-1 text-slate-300">
                    {mine.map((h) => (
                      <li key={`${h.version}-${h.ts}`}>
                        <span className="font-mono text-xs text-slate-500">v{h.version}</span> {h.summary} <span className="text-xs text-slate-500">· {timeAgo(h.ts)}</span>
                      </li>
                    ))}
                  </ul>
                </dd>
              </>
            )}
          </dl>
        )}
      </div>
    </article>
  );
}
