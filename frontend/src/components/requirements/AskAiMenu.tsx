import { MessageSquarePlus, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { AssistAction } from "../../lib/types";
import { cn } from "../ui";

export const ASSIST_ITEMS: { action: AssistAction; label: string; outcome: string; proposes: boolean }[] = [
  { action: "explain", label: "Explain this requirement", outcome: "You get an explanation. Nothing changes.", proposes: false },
  { action: "check", label: "Check for missing details", outcome: "You get a list of gaps. Nothing changes.", proposes: false },
  { action: "suggest", label: "Suggest a clearer version", outcome: "You get a proposal to accept or reject.", proposes: true },
  { action: "impact", label: "What would change if I modify this?", outcome: "You get an assessment. Nothing changes.", proposes: false },
];

/** "Improve with AI": every entry says what you get back, so it is never a surprise. */
export function AskAiMenu({ disabled, onPick, onFree }: { disabled?: boolean; onPick: (action: AssistAction) => void; onFree: () => void }) {
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    first.current?.focus();
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const items = [...(root.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];
        const at = items.indexOf(document.activeElement as HTMLElement);
        items[(at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
        e.preventDefault();
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  return (
    <div className="relative" ref={root}>
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => {
          // open upwards when there is not enough room below the button
          const rect = root.current?.getBoundingClientRect();
          setUp(!!rect && window.innerHeight - rect.bottom < 380 && rect.top > 380);
          setOpen(!open);
        }}
        title="Ask the Requirements Analyst about this requirement. It never changes anything without your approval."
        className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[var(--accent-soft)] px-3.5 text-sm font-medium text-[var(--accent)] ring-1 ring-inset ring-[var(--accent)]/30 transition-colors hover:ring-[var(--accent)]/60 disabled:cursor-not-allowed disabled:opacity-45"
      >
        <Sparkles className="size-4" aria-hidden /> Improve with AI
      </button>
      {open && (
        <div role="menu" aria-label="Improve with AI" className={cn("fade-up absolute left-0 z-20 w-80 rounded-xl bg-[var(--surface)] p-1.5 shadow-2xl ring-1 ring-[var(--line-strong)]", up ? "bottom-11" : "top-11")}>
          {ASSIST_ITEMS.map((item, i) => (
            <button
              key={item.action}
              ref={i === 0 ? first : undefined}
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onPick(item.action);
              }}
              className="block w-full rounded-lg px-3 py-2 text-left hover:bg-[var(--surface-2)] focus:bg-[var(--surface-2)] focus:outline-none"
            >
              <span className="block text-sm font-medium text-slate-100">{item.label}</span>
              <span className={cn("block text-xs", item.proposes ? "text-[var(--accent)]" : "text-slate-500")}>{item.outcome}</span>
            </button>
          ))}
          <div className="my-1 h-px bg-[var(--line)]" />
          <button
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onFree();
            }}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-slate-300 hover:bg-[var(--surface-2)] focus:bg-[var(--surface-2)] focus:outline-none"
          >
            <MessageSquarePlus className="size-4 text-slate-500" aria-hidden /> Ask something else…
          </button>
          <p className="px-3 pb-1.5 pt-1 text-[11px] leading-snug text-slate-500">Each choice sends one request to the Analyst. Only “Suggest” can propose a change, and you decide.</p>
        </div>
      )}
    </div>
  );
}
