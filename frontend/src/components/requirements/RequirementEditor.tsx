import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { Requirement } from "../../lib/types";
import { Button, cn, FIELD } from "../ui";

/** "Edit manually": plain form, saved instantly, no AI. */
export function RequirementEditor({ initial, isNew, onCancel, onSave }: { initial: Requirement; isNew?: boolean; onCancel: () => void; onSave: (r: Requirement) => void }) {
  const [r, setR] = useState<Requirement>(initial);
  const valid = r.title.trim().length > 0 && r.statement.trim().length > 8;
  const set = <K extends keyof Requirement>(key: K, value: Requirement[K]) => setR((prev) => ({ ...prev, [key]: value }));
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) onSave({ ...r, title: r.title.trim(), statement: r.statement.trim(), acceptance_criteria: r.acceptance_criteria.map((c) => c.trim()).filter(Boolean), source: r.source.includes("developer edit") ? r.source : [...r.source, "developer edit"] });
      }}
      aria-label={isNew ? "New requirement" : `Edit ${r.title}`}
      className="rounded-xl bg-[var(--surface)] p-6 shadow-[var(--shadow)] ring-2 ring-[var(--accent)]/40"
    >
      <h2 className="text-base font-semibold text-slate-100">{isNew ? "New requirement" : "Edit manually"}</h2>
      <p className="mt-0.5 text-xs text-slate-500">You change the text yourself. It is saved as soon as you press Save, without any AI.</p>

      <label className="mt-5 block text-xs font-medium text-slate-400" htmlFor="rq-title">Title</label>
      <input id="rq-title" className={cn(FIELD, "mt-1")} value={r.title} onChange={(e) => set("title", e.target.value)} autoFocus />

      <label className="mt-4 block text-xs font-medium text-slate-400" htmlFor="rq-stmt">What the system must do</label>
      <textarea id="rq-stmt" className={cn(FIELD, "mt-1 resize-y")} rows={3} value={r.statement} onChange={(e) => set("statement", e.target.value)} />

      <div className="mt-4 grid grid-cols-2 gap-3">
        <div>
          <label className="text-xs font-medium text-slate-400" htmlFor="rq-type">Kind</label>
          <select id="rq-type" className={cn(FIELD, "mt-1")} value={r.type} onChange={(e) => set("type", e.target.value as Requirement["type"])}>
            <option value="functional">Functional (what it does)</option>
            <option value="non-functional">Non-functional (how well)</option>
          </select>
        </div>
        <div>
          <label className="text-xs font-medium text-slate-400" htmlFor="rq-prio">Priority</label>
          <select id="rq-prio" className={cn(FIELD, "mt-1")} value={r.priority} onChange={(e) => set("priority", e.target.value as Requirement["priority"])}>
            <option value="must">Must have</option>
            <option value="should">Should have</option>
            <option value="could">Nice to have</option>
          </select>
        </div>
      </div>

      <div className="mt-5 text-xs font-medium text-slate-400">How we will know it works (Given … when … then …)</div>
      <div className="mt-1 space-y-2">
        {r.acceptance_criteria.map((c, i) => (
          <div key={i} className="flex gap-2">
            <textarea aria-label={`Criterion ${i + 1}`} className={cn(FIELD, "resize-y")} rows={2} value={c} onChange={(e) => set("acceptance_criteria", r.acceptance_criteria.map((x, j) => (j === i ? e.target.value : x)))} />
            <button type="button" onClick={() => set("acceptance_criteria", r.acceptance_criteria.filter((_, j) => j !== i))} aria-label={`Remove criterion ${i + 1}`} className="self-start rounded-md p-2 text-slate-500 hover:bg-[var(--surface-2)] hover:text-rose-500">
              <Trash2 className="size-4" />
            </button>
          </div>
        ))}
        <Button type="button" size="sm" onClick={() => set("acceptance_criteria", [...r.acceptance_criteria, ""])}>
          <Plus className="size-3.5" /> Add criterion
        </Button>
      </div>

      <div className="mt-6 flex items-center justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" disabled={!valid}>Save</Button>
      </div>
    </form>
  );
}
