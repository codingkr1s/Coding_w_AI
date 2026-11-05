import { Check, Sparkles, X } from "lucide-react";

import { timeAgo } from "../ui";
import type { RequirementsDoc, Suggestion } from "../../lib/types";
import { Button, cn } from "../ui";
import { DocumentChange, RequirementChange } from "./ChangeView";

const SOURCE = { assist: "Improve with AI", chat: "Your request in the agent panel", review: "AI review" } as const;

/**
 * An AI proposal. It is only a proposal: the requirements stay as they are until "Accept change" is pressed,
 * and the card says so.
 */
export function SuggestionCard({
  suggestion,
  doc,
  busy,
  onResolve,
  compact,
  reopens,
}: {
  reopens?: boolean;
  suggestion: Suggestion;
  doc: RequirementsDoc;
  busy: boolean;
  onResolve: (decision: "accept" | "reject") => void;
  compact?: boolean;
}) {
  const pending = suggestion.status === "pending";
  const single = suggestion.requirement_id ? doc.requirements.find((r) => r.id === suggestion.requirement_id) : undefined;
  const proposed = suggestion.requirement_id ? suggestion.document.requirements.find((r) => r.id === suggestion.requirement_id) : undefined;

  return (
    <section aria-label={`AI suggestion: ${suggestion.title}`} className={cn("rounded-lg ring-1 ring-inset", pending ? "bg-[var(--accent-soft)] ring-[var(--accent)]/30" : "bg-[var(--surface-2)] ring-[var(--line)]")}>
      <div className="flex items-start gap-2.5 px-4 pt-3.5">
        <Sparkles className="mt-0.5 size-4 shrink-0 text-[var(--accent)]" aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <h3 className="text-sm font-semibold text-slate-100">{suggestion.title}</h3>
            <span className="text-xs text-slate-500">
              {SOURCE[suggestion.source]} · {timeAgo(suggestion.ts)}
            </span>
          </div>
          <p className="mt-1 text-sm leading-relaxed text-slate-300">{suggestion.rationale}</p>
        </div>
      </div>
      {!compact && (
        <div className="px-4 pb-1 pt-3">
          {single && proposed ? <RequirementChange before={single} after={proposed} /> : <DocumentChange current={doc} suggestion={suggestion} />}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 px-4 pb-3.5 pt-3">
        {pending ? (
          <>
            <Button variant="primary" size="sm" disabled={busy} onClick={() => onResolve("accept")}>
              <Check className="size-3.5" /> Accept change
            </Button>
            <Button size="sm" disabled={busy} onClick={() => onResolve("reject")}>
              <X className="size-3.5" /> Reject
            </Button>
            <span className="text-xs text-slate-500">{reopens ? "Accepting reopens the approval and marks the design out of date." : "Nothing changes until you accept."}</span>
          </>
        ) : (
          <span className="text-xs font-medium text-slate-500">
            {suggestion.status === "accepted" && "Accepted and applied"}
            {suggestion.status === "rejected" && "Rejected, nothing was changed"}
            {suggestion.status === "outdated" && "Outdated: the requirements changed after this was proposed. Ask again for a current one."}
          </span>
        )}
      </div>
    </section>
  );
}
