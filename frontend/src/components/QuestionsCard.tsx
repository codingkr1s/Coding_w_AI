import { Check } from "lucide-react";
import { useState } from "react";

import type { ClarifyingQuestion } from "../lib/types";
import { Button, cn } from "./ui";

export function QuestionsCard({
  questions,
  interactive,
  onSubmit,
  wide = false,
}: {
  questions: ClarifyingQuestion[];
  interactive: boolean;
  onSubmit: (answers: { question_id: string; answer: string }[]) => void;
  wide?: boolean;
}) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [sent, setSent] = useState(false);

  if (!interactive || sent) {
    return (
      <ol className="mt-3 space-y-1.5 text-xs text-slate-400">
        {questions.map((q) => (
          <li key={q.id} className="flex gap-2">
            <span className="font-mono text-slate-500">{q.id}</span>
            <span>{q.question}</span>
          </li>
        ))}
      </ol>
    );
  }

  const answered = questions.filter((q) => answers[q.id]?.trim()).length;
  const submit = (useDefaults: boolean) => {
    setSent(true);
    onSubmit(questions.map((q) => ({ question_id: q.id, answer: useDefaults ? "" : (answers[q.id] ?? "").trim() })));
  };

  return (
    <div className="mt-3">
      <div className={cn("gap-3", wide ? "grid lg:grid-cols-2" : "space-y-3")}>
      {questions.map((q) => {
        const value = answers[q.id] ?? "";
        const custom = value && !q.options.includes(value) ? value : "";
        return (
          <div key={q.id} className="rounded-xl bg-black/25 p-3 ring-1 ring-white/[0.07]">
            <div className="flex gap-2">
              <span className="mt-0.5 font-mono text-[11px] text-indigo-300">{q.id}</span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-100">{q.question}</p>
                <p className="mt-0.5 text-xs text-slate-500">{q.why}</p>
              </div>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {q.options.map((option) => {
                const selected = value === option;
                return (
                  <button
                    key={option}
                    onClick={() => setAnswers({ ...answers, [q.id]: selected ? "" : option })}
                    className={cn(
                      "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs ring-1 transition",
                      selected
                        ? "bg-indigo-500/20 text-indigo-100 ring-indigo-400/50"
                        : "bg-white/[0.03] text-slate-300 ring-white/10 hover:bg-white/[0.07]",
                    )}
                  >
                    {selected && <Check className="size-3" />}
                    {option}
                  </button>
                );
              })}
            </div>
            <input
              value={custom}
              onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
              placeholder={`Your own answer (default: ${q.default})`}
              className="mt-2 h-8 w-full rounded-lg bg-black/30 px-2.5 text-xs text-slate-100 ring-1 ring-inset ring-white/10 outline-none placeholder:text-slate-600 focus:ring-indigo-400/50"
            />
          </div>
        );
      })}
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <span className="text-xs text-slate-500">
          {answered}/{questions.length} answered · skipped questions use the default
        </span>
        <div className="flex gap-2">
          <Button variant="ghost" className="whitespace-nowrap" onClick={() => submit(true)}>
            Use all defaults
          </Button>
          <Button variant="primary" className="whitespace-nowrap" onClick={() => submit(false)}>
            Send answers
          </Button>
        </div>
      </div>
    </div>
  );
}
