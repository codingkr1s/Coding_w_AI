import { ArrowLeft, ArrowRight, Check, Pencil, SkipForward } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { ClarifyingQuestion } from "../lib/types";
import { Button, cn, FIELD, Kbd } from "./ui";

type Answers = Record<string, string>;

/**
 * One question at a time. An empty answer means "accept the Analyst's default assumption";
 * that choice is always visible, never silent. The last step lists every answer before anything is sent.
 */
export function QuestionsCard({
  questions,
  interactive,
  onSubmit,
}: {
  questions: ClarifyingQuestion[];
  interactive: boolean;
  onSubmit: (answers: { question_id: string; answer: string }[]) => void | Promise<boolean>;
  wide?: boolean;
}) {
  const [answers, setAnswers] = useState<Answers>({});
  const [step, setStep] = useState(0);
  const [custom, setCustom] = useState(false);
  const [sent, setSent] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);

  const total = questions.length;
  const onReview = step >= total;
  const q = questions[Math.min(step, total - 1)];

  useEffect(() => {
    if (custom) area.current?.focus();
  }, [custom, step]);

  useEffect(() => {
    if (!interactive || sent || onReview) return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "TEXTAREA" || tag === "INPUT") return;
      const n = Number(e.key);
      if (n >= 1 && n <= q.options.length) choose(q.options[n - 1]);
      if (e.key === "Enter") next();
      if (e.key === "ArrowLeft" && step > 0) setStep(step - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!interactive || sent) {
    return (
      <ol className="mt-3 space-y-1.5 text-xs text-slate-400">
        {questions.map((item) => (
          <li key={item.id} className="flex gap-2">
            <span className="font-mono text-slate-500">{item.id}</span>
            <span>{item.question}</span>
          </li>
        ))}
      </ol>
    );
  }

  function choose(option: string) {
    setCustom(false);
    setAnswers((a) => ({ ...a, [q.id]: option }));
  }
  function next() {
    setCustom(false);
    setStep((s) => Math.min(total, s + 1));
  }
  function skip() {
    setAnswers((a) => ({ ...a, [q.id]: "" }));
    next();
  }
  async function submit(useDefaults = false) {
    setSent(true);
    const ok = await onSubmit(questions.map((item) => ({ question_id: item.id, answer: useDefaults ? "" : (answers[item.id] ?? "").trim() })));
    if (ok === false) setSent(false);     // not sent: the answers stay editable and can be sent again
  }

  const answered = questions.filter((item) => (answers[item.id] ?? "").trim()).length;
  const current = answers[q.id] ?? "";
  const customValue = current && !q.options.includes(current) ? current : "";

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-5">
        <div className="mb-2 flex items-center justify-between text-xs text-slate-400">
          <span>{onReview ? "Review your answers" : `Question ${step + 1} of ${total}`}</span>
          <span>{answered} answered · {total - answered} will use the default</span>
        </div>
        <div className="flex gap-1.5" role="tablist" aria-label="Questions">
          {questions.map((item, i) => (
            <button
              key={item.id}
              role="tab"
              aria-selected={i === step}
              aria-label={`Question ${i + 1}${(answers[item.id] ?? "").trim() ? ", answered" : ""}`}
              onClick={() => { setCustom(false); setStep(i); }}
              className={cn("h-1.5 flex-1 rounded-full transition-colors", (answers[item.id] ?? "").trim() ? "bg-[var(--accent)]" : i < step ? "bg-slate-400" : "bg-[var(--line-strong)]", i === step && "ring-2 ring-[var(--accent)]/40")}
            />
          ))}
          <span className={cn("h-1.5 w-6 rounded-full", onReview ? "bg-emerald-500" : "bg-[var(--line-strong)]")} />
        </div>
      </div>

      {!onReview ? (
        <div className="rounded-xl bg-[var(--surface)] p-6 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]" key={q.id}>
          <div className="font-mono text-xs text-slate-500">{q.id}</div>
          <h2 className="mt-1 text-lg font-semibold leading-snug text-slate-100">{q.question}</h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-400">
            <span className="font-medium text-slate-300">Why it matters: </span>
            {q.why}
          </p>

          <div className="mt-5 space-y-2" role="radiogroup" aria-label="Answer options">
            {q.options.map((option, i) => {
              const on = current === option;
              return (
                <button
                  key={option}
                  role="radio"
                  aria-checked={on}
                  onClick={() => choose(option)}
                  className={cn("flex w-full items-start gap-3 rounded-lg px-3.5 py-3 text-left text-sm ring-1 ring-inset transition-colors", on ? "bg-[var(--accent-soft)] text-slate-100 ring-[var(--accent)]" : "text-slate-200 ring-[var(--line-strong)] hover:bg-[var(--surface-2)]")}
                >
                  <span className={cn("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full ring-1 ring-inset", on ? "bg-[var(--accent)] text-[var(--on-accent)] ring-[var(--accent)]" : "ring-[var(--line-strong)]")}>
                    {on && <Check className="size-3" />}
                  </span>
                  <span className="flex-1">{option}</span>
                  <Kbd>{i + 1}</Kbd>
                </button>
              );
            })}
            {custom || customValue ? (
              <textarea
                ref={area}
                value={customValue}
                onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))}
                rows={3}
                placeholder="Your own answer"
                aria-label="Your own answer"
                className={cn(FIELD, "resize-y ring-[var(--accent)]")}
              />
            ) : (
              <button onClick={() => setCustom(true)} className="flex w-full items-center gap-2 rounded-lg px-3.5 py-2.5 text-left text-sm text-slate-400 ring-1 ring-dashed ring-inset ring-[var(--line-strong)] hover:text-slate-200">
                <Pencil className="size-3.5" /> Write my own answer
              </button>
            )}
          </div>

          <div className="mt-4 rounded-md bg-[var(--surface-2)] px-3 py-2 text-xs text-slate-400">
            <span className="font-medium text-slate-300">If you skip: </span>
            the Analyst assumes “{q.default}”. It is recorded as an assumption in the requirements.
          </div>

          <div className="mt-5 flex items-center justify-between">
            <Button variant="ghost" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>
              <ArrowLeft className="size-4" /> Back
            </Button>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={skip}>
                <SkipForward className="size-4" /> Skip (use default)
              </Button>
              <Button variant="primary" onClick={next} disabled={!current.trim()}>
                {step === total - 1 ? "Review answers" : "Next"} <ArrowRight className="size-4" />
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl bg-[var(--surface)] p-6 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
          <h2 className="text-lg font-semibold text-slate-100">Ready to write the requirements</h2>
          <p className="mt-1 text-sm text-slate-400">Nothing has been sent yet. Change any answer, or continue.</p>
          <ul className="mt-4 divide-y divide-[var(--line)]">
            {questions.map((item, i) => {
              const a = (answers[item.id] ?? "").trim();
              return (
                <li key={item.id} className="flex items-start gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-slate-300">{item.question}</div>
                    <div className={cn("mt-0.5 text-sm", a ? "font-medium text-slate-100" : "text-slate-400")}>{a || `Default: ${item.default}`}</div>
                  </div>
                  <button onClick={() => setStep(i)} className="text-xs text-[var(--accent)] hover:underline">Change</button>
                </li>
              );
            })}
          </ul>
          <div className="mt-5 flex items-center justify-between">
            <Button variant="ghost" onClick={() => setStep(total - 1)}>
              <ArrowLeft className="size-4" /> Back
            </Button>
            <Button variant="primary" onClick={() => submit()}>
              Write the requirements <ArrowRight className="size-4" />
            </Button>
          </div>
        </div>
      )}

      {!onReview && (
        <div className="mt-3 text-center">
          <button onClick={() => submit(true)} className="text-xs text-slate-500 underline decoration-dotted underline-offset-4 hover:text-slate-300">
            Skip all questions and use every default
          </button>
        </div>
      )}
    </div>
  );
}
