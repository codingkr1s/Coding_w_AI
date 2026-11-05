import { diffRequirement } from "../../lib/reqdiff";
import type { Requirement, RequirementsDoc, Suggestion } from "../../lib/types";
import { cn } from "../ui";

const FIELD_LABEL = { title: "Title", statement: "Statement", type: "Type", priority: "Priority" } as const;

/** Before/after of one requirement: only what differs, deletions struck through, additions marked. */
export function RequirementChange({ before, after }: { before: Requirement; after: Requirement }) {
  const change = diffRequirement(before, after);
  if (change.same) return <p className="text-sm text-slate-500">No difference.</p>;
  return (
    <div className="space-y-3 text-sm">
      {change.fields.map((f) => (
        <div key={f.field}>
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{FIELD_LABEL[f.field]}</div>
          <p className="rounded-md bg-rose-500/[0.07] px-2.5 py-1.5 text-slate-400 line-through decoration-rose-400/60">{f.before}</p>
          <p className="mt-1 rounded-md bg-emerald-500/[0.08] px-2.5 py-1.5 text-slate-100">{f.after}</p>
        </div>
      ))}
      {(change.criteria.added.length > 0 || change.criteria.removed.length > 0) && (
        <div>
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Acceptance criteria</div>
          <ul className="space-y-1">
            {change.criteria.removed.map((c) => (
              <li key={`r${c}`} className="flex gap-2 rounded-md bg-rose-500/[0.07] px-2.5 py-1.5 text-slate-400 line-through decoration-rose-400/60">
                <span aria-hidden>−</span>
                <span className="sr-only">Removed: </span>
                {c}
              </li>
            ))}
            {change.criteria.added.map((c) => (
              <li key={`a${c}`} className="flex gap-2 rounded-md bg-emerald-500/[0.08] px-2.5 py-1.5 text-slate-100">
                <span aria-hidden>+</span>
                <span className="sr-only">Added: </span>
                {c}
              </li>
            ))}
          </ul>
          {change.criteria.kept.length > 0 && <p className="mt-1 text-xs text-slate-500">{change.criteria.kept.length} unchanged</p>}
        </div>
      )}
    </div>
  );
}

/** Everything a whole-document proposal would change, requirement by requirement. */
export function DocumentChange({ current, suggestion, max = 4 }: { current: RequirementsDoc; suggestion: Suggestion; max?: number }) {
  const before = new Map(current.requirements.map((r) => [r.id, r]));
  const after = new Map(suggestion.document.requirements.map((r) => [r.id, r]));
  const rows = [
    ...suggestion.diff.changed.map((id) => ({ id, kind: "changed" as const })),
    ...suggestion.diff.added.map((id) => ({ id, kind: "added" as const })),
    ...suggestion.diff.removed.map((id) => ({ id, kind: "removed" as const })),
  ];
  return (
    <div className="space-y-4">
      {rows.slice(0, max).map(({ id, kind }) => (
        <div key={id + kind}>
          <div className="mb-1.5 flex items-center gap-2 text-xs">
            <span className="font-mono text-slate-500">{id}</span>
            <span className={cn("rounded px-1.5 py-0.5 font-medium", kind === "added" ? "bg-emerald-500/10 text-emerald-300" : kind === "removed" ? "bg-rose-500/10 text-rose-300" : "bg-amber-500/10 text-amber-300")}>{kind}</span>
            <span className="truncate text-slate-300">{(after.get(id) ?? before.get(id))?.title}</span>
          </div>
          {kind === "changed" && <RequirementChange before={before.get(id)!} after={after.get(id)!} />}
          {kind === "added" && <p className="rounded-md bg-emerald-500/[0.08] px-2.5 py-1.5 text-sm text-slate-100">{after.get(id)!.statement}</p>}
          {kind === "removed" && <p className="rounded-md bg-rose-500/[0.07] px-2.5 py-1.5 text-sm text-slate-400 line-through decoration-rose-400/60">{before.get(id)!.statement}</p>}
        </div>
      ))}
      {rows.length > max && <p className="text-xs text-slate-500">+ {rows.length - max} more changed requirements</p>}
    </div>
  );
}
