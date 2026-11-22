import { X } from "lucide-react";
import { useId, useRef, type ReactNode } from "react";

import { useFocusTrap } from "../lib/useFocusTrap";
import { cn } from "./ui";

/** Side panel over the content (modal): focus trapped, Escape and the scrim close it, focus returns to the opener. */
export function Drawer({ title, description, onClose, children, footer, width = 520 }: {
  title: string;
  description?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  width?: number;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, true, onClose, () => document.querySelector<HTMLElement>("main h1"));
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} data-focus-trap role="dialog" aria-modal="true" aria-labelledby={id}
        className={cn("slide-in flex h-full w-full flex-col bg-[var(--surface)] shadow-[var(--shadow-overlay)] ring-1 ring-[var(--line-strong)]")}
        style={{ maxWidth: width }}>
        <div className="flex items-start gap-3 border-b border-[var(--line)] px-5 py-4">
          <div className="min-w-0 flex-1">
            <h2 id={id} className="text-base font-semibold text-slate-100">{title}</h2>
            {description && <div className="mt-0.5 text-sm text-slate-400">{description}</div>}
          </div>
          <button onClick={onClose} aria-label="Close" className="grid size-8 place-items-center rounded-md text-slate-500 hover:bg-[var(--surface-2)] hover:text-slate-200">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="border-t border-[var(--line)] px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}
