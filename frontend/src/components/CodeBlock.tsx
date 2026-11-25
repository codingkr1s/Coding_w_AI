import type { ReactNode } from "react";

import { cn } from "./ui";

const KEYWORDS =
  "def|class|return|if|elif|else|for|while|in|not|and|or|is|import|from|as|with|try|except|finally|raise|pass|None|True|False|lambda|async|await|yield|self|assert|global|nonlocal|del|continue|break";
const TOKEN = new RegExp(
  `("""[\\s\\S]*?"""|'''[\\s\\S]*?'''|"(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'|#[^\\n]*|@[\\w.]+|\\b(?:${KEYWORDS})\\b|\\b\\d+(?:\\.\\d+)?\\b)`,
  "g",
);

function tokenClass(token: string): string {
  if (token.startsWith("#")) return "text-slate-500 italic";
  if (token.startsWith('"') || token.startsWith("'")) return "text-emerald-300";
  if (token.startsWith("@")) return "text-amber-300";
  if (/^\d/.test(token)) return "text-orange-300";
  return "text-violet-300";
}

/** Python highlighting without a dependency; trace tags like [wingman: class:Task REQ-1] are emphasised. */
function highlight(source: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const match of source.matchAll(TOKEN)) {
    const index = match.index ?? 0;
    if (index > last) out.push(source.slice(last, index));
    const token = match[0];
    const parts = token.split(/(\[wingman:[^\]]*\])/);
    out.push(
      <span key={key++} className={tokenClass(token)}>
        {parts.map((part, i) =>
          part.startsWith("[wingman:") ? (
            <span key={i} className="rounded bg-sky-500/15 px-0.5 text-sky-300 not-italic">
              {part}
            </span>
          ) : (
            part
          ),
        )}
      </span>,
    );
    last = index + token.length;
  }
  if (last < source.length) out.push(source.slice(last));
  return out;
}

export function CodeBlock({ code, path, className }: { code: string; path?: string; className?: string }) {
  const lines = code.split("\n").length;
  const isPython = !path || path.endsWith(".py");
  return (
    <div className={cn("flex overflow-auto rounded-xl bg-[var(--code-bg)] font-mono text-[12.5px] leading-[1.6] ring-1 ring-white/[0.07]", className)}>
      <pre aria-hidden className="select-none border-r border-white/[0.06] px-3 py-3 text-right text-slate-500">
        {Array.from({ length: lines }, (_, i) => i + 1).join("\n")}
      </pre>
      <pre className="min-w-0 flex-1 px-4 py-3 text-slate-300" tabIndex={0} role="region" aria-label={path ? `Source of ${path}` : "Source code"}>
        <code>{isPython ? highlight(code) : code}</code>
      </pre>
    </div>
  );
}

/** Unified diff, colour coded. */
export function DiffView({ diff }: { diff: string }) {
  if (!diff.trim()) return <p className="text-xs text-slate-500">No changes against the file on disk.</p>;
  return (
    <pre tabIndex={0} aria-label="Diff" className="max-h-80 overflow-auto rounded-lg bg-[var(--code-bg)] p-3 font-mono text-[12px] leading-5 ring-1 ring-white/[0.07]">
      {diff.split("\n").map((line, i) => (
        <div
          key={i}
          className={cn(
            line.startsWith("+") && !line.startsWith("+++") && "bg-emerald-500/10 text-emerald-300",
            line.startsWith("-") && !line.startsWith("---") && "bg-rose-500/10 text-rose-300",
            line.startsWith("@@") && "text-sky-300",
            (line.startsWith("+++") || line.startsWith("---")) && "text-slate-500",
          )}
        >
          {line || " "}
        </div>
      ))}
    </pre>
  );
}
