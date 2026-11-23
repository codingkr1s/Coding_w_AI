import { AlertTriangle, ArrowRight, CheckCircle2, CircleDashed, Undo2 } from "lucide-react";
import { useState } from "react";

import { Modal } from "./Modal";
import { Button, FIELD } from "./ui";

export interface GateInfo {
  title: string;
  /** specific verb phrase for the button, e.g. "Approve design v3" */
  action: string;
  /** what happens when the developer confirms */
  happens: string;
  changes?: string[];
  verified?: string[];
  notVerified?: string[];
  undo: string;
  /** blocking findings (or their root causes): confirming then needs a reason, recorded in the change history */
  blockers?: string[];
  /** number of blocking findings when `blockers` lists root causes */
  blockerCount?: number;
  /** what an override risks, shown above the reason field */
  risk?: string;
}

/**
 * The approval dialog for every consequential gate. It answers: what will happen, what changes, what is verified and
 * what is not, whether it can be undone. With blockers it asks for a reason instead of silently allowing the override.
 */
export function GateDialog({ info, onCancel, onConfirm }: { info: GateInfo; onCancel: () => void; onConfirm: (reason?: string) => void }) {
  const [reason, setReason] = useState("");
  const blocked = (info.blockers?.length ?? 0) > 0;
  return (
    <Modal
      wide
      alert={blocked}
      title={info.title}
      onClose={onCancel}
      footer={
        <>
          <Button variant="ghost" onClick={onCancel} data-autofocus={!blocked || undefined}>
            Cancel
          </Button>
          <Button variant={blocked ? "danger" : "primary"} disabled={blocked && reason.trim().length < 5} onClick={() => onConfirm(blocked ? reason.trim() : undefined)}>
            {blocked ? "Override and approve" : info.action} <ArrowRight className="size-4" />
          </Button>
        </>
      }
    >
      <p className="text-slate-300">{info.happens}</p>
      {!!info.changes?.length && <Section title="What changes" items={info.changes} />}
      {!!info.verified?.length && <Section title="Verified" items={info.verified} icon={<CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-500" aria-hidden />} />}
      {!!info.notVerified?.length && <Section title="Not verified" items={info.notVerified} icon={<CircleDashed className="mt-0.5 size-3.5 shrink-0 text-slate-500" aria-hidden />} />}
      {blocked && (
        <div className="mt-4 rounded-lg bg-rose-500/[0.07] p-3 ring-1 ring-inset ring-rose-400/25">
          <div className="flex items-center gap-1.5 text-sm font-medium text-rose-200">
            <AlertTriangle className="size-4" aria-hidden /> {info.blockerCount ?? info.blockers!.length} blocking issue{(info.blockerCount ?? info.blockers!.length) === 1 ? "" : "s"}
            {info.blockerCount != null && info.blockerCount !== info.blockers!.length && (
              <span className="font-normal text-rose-200/80">from {info.blockers!.length} root cause{info.blockers!.length === 1 ? "" : "s"}</span>
            )}
          </div>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-300">
            {info.blockers!.slice(0, 6).map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
          {info.blockers!.length > 6 && <p className="mt-1 text-xs text-slate-400">… and {info.blockers!.length - 6} more</p>}
          {info.risk && <p className="mt-2 text-sm text-slate-300">{info.risk}</p>}
          <label className="mt-3 block text-xs font-medium text-slate-300">
            Why approve anyway? (recorded in the change history)
            <textarea data-autofocus className={`${FIELD} mt-1 min-h-16`} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
        </div>
      )}
      <p className="mt-4 flex items-start gap-1.5 text-xs text-slate-500">
        <Undo2 className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {info.undo}
      </p>
    </Modal>
  );
}

function Section({ title, items, icon }: { title: string; items: string[]; icon?: React.ReactNode }) {
  return (
    <div className="mt-4">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
      <ul className="mt-1.5 space-y-1 text-slate-300">
        {items.map((item, i) => (
          <li key={i} className="flex items-start gap-1.5">
            {icon ?? <span className="mt-2 size-1 shrink-0 rounded-full bg-slate-500" aria-hidden />}
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
