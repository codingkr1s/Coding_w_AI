// Confirmation before a FULL regeneration of the code: its scope and consequences, from a deterministic preview
// (GET /code/regenerate-preview). No AI call happens before the developer confirms. When a focused code update is
// open, it is recommended first: a regeneration can change code outside the requested modification.
import { AlertTriangle, ArrowRight, GitPullRequestArrow, Hammer, Loader2, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import type { RegenerationPreview } from "../lib/types-v2";
import { openChange } from "./CodeUpdateBanner";
import { Modal } from "./Modal";
import { Button } from "./ui";

export function RegenerateDialog({ projectId, goto, onCancel, onConfirm }: {
  projectId: string;
  goto: (view: string) => void;
  onCancel: () => void;
  onConfirm: (replaceRepaired: boolean) => void;
}) {
  const [preview, setPreview] = useState<RegenerationPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [replaceRepaired, setReplaceRepaired] = useState(false);
  useEffect(() => {
    api.regeneratePreview(projectId).then(setPreview).catch((e: Error) => setError(e.message));
  }, [projectId]);

  const p = preview;
  const regenerated = p?.files.filter((f) => f.fate === "regenerated") ?? [];
  return (
    <Modal
      wide
      title="Regenerate the whole application?"
      onClose={onCancel}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel} data-autofocus>
            Cancel
          </Button>
          <Button variant={p?.pending_change ? "secondary" : "primary"} disabled={!p?.available} onClick={() => onConfirm(replaceRepaired)}>
            <Hammer className="size-4" aria-hidden /> Regenerate all layers
          </Button>
        </>
      }
    >
      {!p && !error && (
        <p className="flex items-center gap-2 text-slate-400"><Loader2 className="size-4 animate-spin" aria-hidden /> Checking what a regeneration would touch…</p>
      )}
      {error && <p role="alert" className="text-rose-300">{error}</p>}
      {p && !p.available && <p className="text-slate-300">{p.reason}</p>}
      {p?.available && (
        <>
          {p.pending_change && (
            <div className="mb-4 rounded-lg bg-[var(--accent-soft)] p-3 ring-1 ring-inset ring-[var(--accent)]/30">
              <div className="flex items-center gap-1.5 font-medium text-slate-100">
                <GitPullRequestArrow className="size-4" aria-hidden /> Recommended: update only the affected code
              </div>
              <p className="mt-1 text-sm text-slate-300">
                {p.pending_change.id} carries the code from design v{p.pending_change.design_from || p.code_design_version} to v{p.pending_change.design_to || p.approved_design_version} with a focused diff
                {p.pending_change.files.length ? ` for ${p.pending_change.files.join(", ")}` : ""}. Nothing is written before you approve it.
              </p>
              <Button size="sm" variant="primary" className="mt-2" onClick={() => openChange(p.pending_change!.id, goto)}>
                Update affected code <ArrowRight className="size-3.5" aria-hidden />
              </Button>
            </div>
          )}
          <p className="text-slate-300">
            The Developer writes every layer again from design v{p.design_version} ({p.layers.length} layer{p.layers.length === 1 ? "" : "s"} plus the entry point).
            This can change code outside the modification you have in mind; files are compared and replaced as a whole.
            The code is currently built from design v{p.code_design_version}.
          </p>
          <Section title={`May be rewritten (${regenerated.length})`} items={regenerated.map((f) => f.path)} />
          {p.repaired.length > 0 && (
            <div className="mt-4 rounded-lg bg-amber-500/[0.07] p-3 ring-1 ring-inset ring-amber-400/25">
              <div className="flex items-center gap-1.5 text-sm font-medium text-amber-100">
                <AlertTriangle className="size-4" aria-hidden /> Accepted repairs at risk
              </div>
              <p className="mt-1 text-sm text-slate-300">
                {p.repaired.join(", ")} hold{p.repaired.length === 1 ? "s" : ""} a repair you approved earlier (it is not in the design). By default
                {p.repaired.length === 1 ? " it is" : " they are"} kept as is, and the calls into the new code are checked against them.
              </p>
              <label className="mt-2 flex items-center gap-2 text-sm text-slate-300">
                <input type="checkbox" checked={replaceRepaired} onChange={(e) => setReplaceRepaired(e.target.checked)} />
                Replace the repaired file{p.repaired.length === 1 ? "" : "s"} too
              </label>
            </div>
          )}
          {p.hand_edited.length > 0 && (
            <Section title="Edited by hand: not overwritten (reported as conflicts)" items={p.hand_edited} />
          )}
          <Section
            mono={false}
            title="Afterwards"
            items={[
              `${p.model_calls.min}–${p.model_calls.max} AI calls (one per layer and one for the entry point; repairs only if the result does not match the design or does not fit together)`,
              `${p.tests.length} test file${p.tests.length === 1 ? "" : "s"} stay as they are, but their last result no longer applies: run them again`,
              ...(p.deploy ? ["The deployment must be validated again for the new code"] : []),
              "A start check runs in the sandbox; a crashing start blocks approval",
            ]}
          />
          <p className="mt-4 flex items-start gap-1.5 text-xs text-slate-500">
            <Undo2 className="mt-0.5 size-3.5 shrink-0" aria-hidden /> Every earlier code version stays in the history (file hashes and provenance); requirements, design, tests and change history are not touched.
          </p>
        </>
      )}
    </Modal>
  );
}

function Section({ title, items, mono = true }: { title: string; items: string[]; mono?: boolean }) {
  if (!items.length) return null;
  return (
    <div className="mt-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{title}</div>
      <ul className={`mt-1.5 max-h-40 list-disc space-y-0.5 overflow-auto pl-5 text-slate-300 ${mono ? "font-mono text-[12.5px]" : "text-sm"}`}>
        {items.map((i) => <li key={i}>{i}</li>)}
      </ul>
    </div>
  );
}
