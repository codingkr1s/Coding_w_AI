import { useId, useRef, type ReactNode } from "react";

import { useFocusTrap } from "../lib/useFocusTrap";
import { cn } from "./ui";

/** Accessible dialog: focus moves in and is trapped, Escape and backdrop close it, focus returns to the opener. */
export function Modal({
  title,
  onClose,
  children,
  footer,
  wide,
  alert,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  alert?: boolean;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, true, onClose, () => document.querySelector<HTMLElement>("main h1"));

  return (
    <div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-black/40 p-4" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={box}
        data-focus-trap
        role={alert ? "alertdialog" : "dialog"}
        aria-modal="true"
        aria-labelledby={id}
        className={cn("fade-up w-full rounded-xl bg-[var(--surface)] shadow-[var(--shadow-overlay)] ring-1 ring-[var(--line-strong)]", wide ? "max-w-lg" : "max-w-sm")}
      >
        <div className="px-5 pb-1 pt-5">
          <h2 id={id} className="text-base font-semibold text-slate-100">
            {title}
          </h2>
        </div>
        <div className="max-h-[65vh] overflow-y-auto px-5 py-2 text-sm text-slate-400">{children}</div>
        {footer && <div className="flex justify-end gap-2 px-5 pb-5 pt-3">{footer}</div>}
      </div>
    </div>
  );
}
