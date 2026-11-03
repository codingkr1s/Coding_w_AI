import { Feather } from "lucide-react";

export function Logo({ onClick }: { onClick?: () => void }) {
  return (
    <button onClick={onClick} className="flex items-center gap-2.5" disabled={!onClick}>
      <span className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-950/50 ring-1 ring-white/20">
        <Feather className="size-4 text-white" />
      </span>
      <span className="text-[15px] font-semibold tracking-tight text-white">Wingman</span>
    </button>
  );
}
