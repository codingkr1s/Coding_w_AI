import { ArrowRight, Trash2 } from "lucide-react";

import { hintsFor } from "../../lib/hints";
import { reviewView } from "../../lib/reqdiff";
import type { AiReview, PhaseStatus, RequirementsDoc } from "../../lib/types";
import { Modal } from "../Modal";
import { Button } from "../ui";

export function ApproveDialog({ doc, review, version, designExists, onCancel, onApprove }: { doc: RequirementsDoc; review: AiReview | null; version: number; designExists: boolean; onCancel: () => void; onApprove: () => void }) {
  const hints = hintsFor(doc);
  const view = reviewView(review, version);
  const count = (p: string) => doc.requirements.filter((r) => r.priority === p).length;
  const aiLine =
    view.kind === "not_reviewed" ? "AI review: not run. You can still run it before approving."
    : view.kind === "in_progress" ? "AI review: still running."
    : view.kind === "failed" ? "AI review: failed, so nothing is known."
    : view.kind === "issues" ? `AI review: ${view.open} finding${view.open === 1 ? " is" : "s are"} still open.`
    : `AI review: ${view.resolved ? "all findings resolved" : "no issues found"}${view.outdated ? " (before your latest changes)" : ""}.`;
  return (
    <Modal
      wide
      title={`Approve ${doc.requirements.length} requirements?`}
      onClose={onCancel}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel}>Keep reviewing</Button>
          <Button variant="primary" onClick={onApprove} data-autofocus>
            Approve and continue <ArrowRight className="size-4" />
          </Button>
        </>
      }
    >
      <ul className="space-y-1.5 text-slate-300">
        <li>
          {doc.requirements.length} requirements: {count("must")} must, {count("should")} should, {count("could")} could.
        </li>
        <li>{hints.length ? `${hints.length} quick-check hint${hints.length === 1 ? "" : "s"} not addressed (see the review panel).` : "Quick checks: nothing to point out."}</li>
        <li>{aiLine}</li>
      </ul>
      {doc.assumptions.length > 0 && (
        <div className="mt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Assumptions you accept with this</h3>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-300">
            {doc.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-4 rounded-lg bg-[var(--surface-2)] p-3 text-slate-300">
        <span className="font-medium text-slate-100">What happens next: </span>
        {designExists
          ? "The Architect updates the existing design so it matches these requirements."
          : "The Architect starts the UML design from this version. You review that design before anything is built."}{" "}
        You can still change requirements later; the design is then marked out of date until you approve again.
      </div>
    </Modal>
  );
}

/** Shown once before changing approved requirements, with the real consequences for this project. */
export function ReopenDialog({ designStatus, onCancel, onConfirm }: { designStatus: PhaseStatus; onCancel: () => void; onConfirm: () => void }) {
  const built = designStatus === "review" || designStatus === "approved";
  return (
    <Modal
      wide
      alert
      title="Change approved requirements?"
      onClose={onCancel}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel} data-autofocus>Cancel</Button>
          <Button variant="primary" onClick={onConfirm}>Edit anyway</Button>
        </>
      }
    >
      <p className="text-slate-300">These requirements are approved. A change reopens the approval, and you approve them again when you are done.</p>
      <p className="mt-2">
        {built
          ? "The design that was built from them will be marked out of date, and so will anything built on that design. Nothing is deleted."
          : designStatus === "stale"
            ? "The design is already out of date; this adds to it."
            : "No design exists yet, so nothing else is affected."}
      </p>
    </Modal>
  );
}

export function DeleteDialog({ id, title, onCancel, onConfirm }: { id: string; title: string; onCancel: () => void; onConfirm: () => void }) {
  return (
    <Modal
      alert
      title={`Delete ${id}?`}
      onClose={onCancel}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel} data-autofocus>Cancel</Button>
          <Button variant="danger" onClick={onConfirm}>
            <Trash2 className="size-4" /> Delete
          </Button>
        </>
      }
    >
      <p className="font-medium text-slate-200">{title}</p>
      <p className="mt-1.5">It is removed from the document. Its id is never reused and the version history keeps the earlier text. Design, code and tests that reference it are marked out of date.</p>
    </Modal>
  );
}
