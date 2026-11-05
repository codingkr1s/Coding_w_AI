import {
  ArrowRight,
  ArrowRightLeft,
  CircleCheck,
  Info,
  Loader2,
  PenLine,
  SendHorizontal,
  TriangleAlert, PanelRightClose } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { AGENTS, agentMeta } from "../lib/agents";
import type { ChatMessage, Finding } from "../lib/types";
import { QuestionsCard } from "./QuestionsCard";
import { Badge, Button, cn, Markdown, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

const TEAM = ["coordinator", "analyst", "architect", "reviewer"];

export function ChatPanel({ state, actions, onSelect, goto, onCollapse }: ViewProps & { onCollapse?: () => void }) {
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [state.chat.length, state.activity, state.busy]);

  const lastQuestions = [...state.chat].reverse().find((m) => m.kind === "questions")?.id;
  const requirementsApproved = state.meta?.phases.requirements.status === "approved";
  const hasDesign = !!state.design?.model;
  const suggestions = state.busy
    ? []
    : hasDesign && requirementsApproved
      ? ["Why did you choose this architecture?", "Give me an alternative for persistence", "Rename …", "Approve the design"]
      : state.requirements?.document
        ? ["What is still ambiguous here?", "Add a requirement: …", "Looks good, approve"]
        : [];

  function send(message: string) {
    if (!message.trim() || state.busy) return;
    actions.sendMessage(message.trim());
    setText("");
  }

  function applySuggestion(suggestion: string) {
    if (suggestion.endsWith("…")) {
      setText(suggestion.slice(0, -1));
      input.current?.focus();
    } else {
      send(suggestion);
    }
  }

  return (
    <aside className="flex w-[380px] shrink-0 flex-col border-l border-[var(--line)] bg-[var(--surface)] max-lg:absolute max-lg:inset-y-14 max-lg:right-0 max-lg:z-30 max-lg:w-[min(380px,100vw)] max-lg:shadow-2xl" aria-label="Agent team">
      <div className="border-b border-white/[0.06] px-4 py-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">Agent team</h2>
          {onCollapse && (
            <button onClick={onCollapse} aria-label="Hide the agent panel" className="ml-auto mr-3 rounded-md p-1 text-slate-500 hover:bg-[var(--surface-2)] hover:text-slate-200">
              <PanelRightClose className="size-4" />
            </button>
          )}
          <div className="flex -space-x-1.5">
            {TEAM.map((agent) => {
              const meta = AGENTS[agent];
              const Icon = meta.icon;
              const working = state.activity?.agent === agent;
              return (
                <span
                  key={agent}
                  title={meta.name}
                  className={cn(
                    "grid size-7 place-items-center rounded-full ring-2 ring-[var(--surface)] transition",
                    meta.avatar,
                    working && "scale-110 ring-indigo-400/70",
                  )}
                >
                  <Icon className="size-3.5" />
                </span>
              );
            })}
          </div>
        </div>
        <p className="mt-1 truncate text-xs text-slate-500">
          {state.busy ? (
            <span className="text-indigo-300">
              {state.activity ? `${agentMeta(state.activity.agent).short}: ${state.activity.text}` : `Working: ${state.busyLabel}`}
            </span>
          ) : (
            "Waiting for you"
          )}
        </p>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {state.chat.map((message) => (
          <Message
            key={message.id}
            message={message}
            interactive={message.id === lastQuestions && state.pendingQuestions && !state.busy}
            onAnswers={actions.submitAnswers}
            onSelect={onSelect}
            goto={goto}
          />
        ))}
        {state.busy && <Typing agent={state.activity?.agent} text={state.activity?.text ?? state.busyLabel} />}
        <div ref={bottom} />
      </div>

      <div className="border-t border-white/[0.06] p-3">
        {suggestions.length > 0 && !text && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {suggestions.map((s) => (
              <button
                key={s}
                onClick={() => applySuggestion(s)}
                className="rounded-full bg-white/[0.04] px-2.5 py-1 text-[11px] text-slate-400 ring-1 ring-white/10 transition hover:bg-white/[0.08] hover:text-slate-200"
              >
                {s}
              </button>
            ))}
          </div>
        )}
        <div className="flex items-end gap-2 rounded-lg bg-[var(--surface)] p-1.5 ring-1 ring-inset ring-[var(--line-strong)] focus-within:ring-2 focus-within:ring-[var(--accent)]">
          <textarea
            ref={input}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(text);
              }
            }}
            rows={Math.min(5, Math.max(1, text.split("\n").length))}
            placeholder={state.busy ? "The agents are working…" : "Ask why, request a change, or approve…"}
            disabled={state.busy}
            className="max-h-32 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-100 outline-none placeholder:text-slate-600 disabled:opacity-60"
          />
          <Button variant="primary" size="sm" className="h-8 w-8 px-0" onClick={() => send(text)} disabled={!text.trim() || state.busy}>
            <SendHorizontal className="size-4" />
          </Button>
        </div>
      </div>
    </aside>
  );
}

function Message({
  message,
  interactive,
  onAnswers,
  onSelect,
  goto,
}: {
  message: ChatMessage;
  interactive: boolean;
  onAnswers: (answers: { question_id: string; answer: string }[]) => void;
  onSelect: (ref: string) => void;
  goto: (view: string) => void;
}) {
  const time = new Date(message.ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  if (message.role === "developer") {
    if (message.kind === "edit") {
      return (
        <div className="fade-up flex items-start gap-2 rounded-lg bg-emerald-500/[0.06] px-3 py-2 text-xs text-emerald-200/90 ring-1 ring-emerald-400/15">
          <PenLine className="mt-0.5 size-3.5 shrink-0" />
          <div className="min-w-0">
            {message.text}
            <DiffChips diff={message.payload.diff} onSelect={onSelect} />
          </div>
        </div>
      );
    }
    return (
      <div className="fade-up flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-emerald-500/[0.12] px-3.5 py-2.5 text-sm text-emerald-50 ring-1 ring-emerald-400/20">
          <Markdown text={message.text} />
          <div className="mt-1 text-right text-[10px] text-emerald-300/50">{time}</div>
        </div>
      </div>
    );
  }

  if (message.role === "system") {
    const style = {
      approval: { icon: CircleCheck, cls: "bg-emerald-500/[0.07] text-emerald-200 ring-emerald-400/20" },
      error: { icon: TriangleAlert, cls: "bg-rose-500/[0.08] text-rose-200 ring-rose-400/25" },
      handoff: { icon: ArrowRightLeft, cls: "bg-indigo-500/[0.08] text-indigo-100 ring-indigo-400/20" },
    }[message.kind] ?? { icon: Info, cls: "bg-white/[0.03] text-slate-300 ring-white/10" };
    const Icon = style.icon;
    return (
      <div className={cn("fade-up flex items-start gap-2.5 rounded-lg px-3 py-2.5 text-xs ring-1", style.cls)}>
        <Icon className="mt-0.5 size-3.5 shrink-0" />
        <div className="min-w-0 flex-1">
          <Markdown text={message.text} />
          <DiffChips diff={message.payload.diff} onSelect={onSelect} />
        </div>
      </div>
    );
  }

  const meta = agentMeta(message.agent);
  const Icon = meta.icon;
  return (
    <div className="fade-up flex gap-2.5">
      <span className={cn("mt-0.5 grid size-7 shrink-0 place-items-center rounded-full ring-1", meta.avatar)}>
        <Icon className="size-3.5" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="mb-1 flex items-baseline gap-2">
          <span className={cn("text-xs font-semibold", meta.label)}>{meta.name}</span>
          {message.kind === "handoff" && (
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
              <ArrowRight className="size-3" /> {agentMeta(message.payload.to).short}
            </span>
          )}
          <span className="text-[10px] text-slate-600">{time}</span>
        </div>
        <div className="rounded-2xl rounded-tl-md bg-white/[0.035] px-3.5 py-2.5 text-sm text-slate-200 ring-1 ring-white/[0.07]">
          <Markdown text={message.text} />
          {message.kind === "questions" && (
            <>
              <QuestionsCard questions={message.payload.questions} interactive={false} onSubmit={onAnswers} />
              {interactive && (
                <Button size="sm" variant="primary" className="mt-3" onClick={() => goto("requirements")}>
                  Answer in the Requirements panel <ArrowRight className="size-3.5" />
                </Button>
              )}
            </>
          )}
          {message.kind === "changes" && <DiffChips diff={message.payload.diff} onSelect={onSelect} />}
          {message.kind === "review" && (
            <ReviewSummary payload={message.payload as ReviewPayload} onSelect={onSelect} />
          )}
          {message.kind === "artefact" && (
            <Button size="sm" className="mt-3" onClick={() => goto(message.payload.artefact === "design" ? "design" : "requirements")}>
              Open {message.payload.artefact} <ArrowRight className="size-3.5" />
            </Button>
          )}
          {message.kind === "review" && (
            <Button size="sm" className="mt-3" onClick={() => goto("review")}>
              Open review <ArrowRight className="size-3.5" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function DiffChips({ diff, onSelect }: { diff?: Record<string, string[]>; onSelect: (ref: string) => void }) {
  if (!diff) return null;
  const groups: [string, string, string][] = [
    ["added", "+", "text-emerald-400"],
    ["changed", "~", "text-amber-400"],
    ["removed", "−", "text-rose-400"],
  ];
  const any = groups.some(([key]) => diff[key]?.length);
  if (!any) return null;
  return (
    <div className="mt-2.5 space-y-1.5">
      {groups.map(([key, sign, color]) =>
        diff[key]?.length ? (
          <div key={key} className="flex flex-wrap items-center gap-1">
            <span className={cn("w-3 font-mono text-xs font-bold", color)}>{sign}</span>
            {diff[key].map((ref) => (
              <RefChip key={ref} id={ref} onSelect={key === "removed" ? undefined : onSelect} />
            ))}
          </div>
        ) : null,
      )}
    </div>
  );
}

interface ReviewPayload {
  counts: Record<string, number>;
  findings: Finding[];
}

function ReviewSummary({ payload, onSelect }: { payload: ReviewPayload; onSelect: (ref: string) => void }) {
  return (
    <div className="mt-3 space-y-2">
      <div className="flex gap-1.5">
        <Badge tone={payload.counts.error ? "rose" : "slate"}>{payload.counts.error} errors</Badge>
        <Badge tone={payload.counts.warning ? "amber" : "slate"}>{payload.counts.warning} warnings</Badge>
        <Badge tone="slate">{payload.counts.info} notes</Badge>
      </div>
      {payload.findings
        .filter((f) => f.severity !== "info")
        .slice(0, 3)
        .map((f) => (
          <div key={f.id} className="flex gap-2 text-xs text-slate-300">
            <TriangleAlert className={cn("mt-0.5 size-3.5 shrink-0", f.severity === "error" ? "text-rose-400" : "text-amber-400")} />
            <span className="min-w-0">
              {f.message}{" "}
              {f.elements.slice(0, 2).map((ref) => (
                <RefChip key={ref} id={ref} onSelect={onSelect} />
              ))}
            </span>
          </div>
        ))}
    </div>
  );
}

function Typing({ agent, text }: { agent?: string; text: string }) {
  const meta = agentMeta(agent);
  const Icon = meta.icon;
  return (
    <div className="fade-up flex items-center gap-2.5">
      <span className={cn("grid size-7 shrink-0 place-items-center rounded-full ring-1", meta.avatar)}>
        <Icon className="size-3.5" />
      </span>
      <div className="flex items-center gap-2 rounded-2xl rounded-tl-md bg-white/[0.03] px-3 py-2 text-xs text-slate-400 ring-1 ring-white/[0.06]">
        <Loader2 className="size-3.5 animate-spin text-indigo-300" />
        {text || "Working…"}
      </div>
    </div>
  );
}
