import { useEffect, useId, useRef, type ReactNode } from "react";

import { cn } from "./ui";

/** Accessible dialog: Escape and backdrop close it, focus moves in and returns to the opener. */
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

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const target = box.current?.querySelector<HTMLElement>("[data-autofocus]") ?? box.current?.querySelector<HTMLElement>("button, [href], input, textarea, select");
    target?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
      if (e.key === "Tab" && box.current) {
        const items = [...box.current.querySelectorAll<HTMLElement>("button:not(:disabled), [href], input, textarea, select")];
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-black/40 p-4" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={box}
        role={alert ? "alertdialog" : "dialog"}
        aria-modal="true"
        aria-labelledby={id}
        className={cn("fade-up w-full rounded-xl bg-[var(--surface)] shadow-2xl ring-1 ring-[var(--line-strong)]", wide ? "max-w-lg" : "max-w-sm")}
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
