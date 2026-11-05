import { Feather } from "lucide-react";

export function Logo({ onClick }: { onClick?: () => void }) {
  return (
    <button onClick={onClick} className="flex items-center gap-2.5" disabled={!onClick} aria-label="Wingman home">
      <span className="grid size-7 place-items-center rounded-lg bg-[var(--accent)] text-[var(--on-accent)]">
        <Feather className="size-[15px]" />
      </span>
      <span className="text-[15px] font-semibold tracking-tight text-slate-100">Wingman</span>
    </button>
  );
}
