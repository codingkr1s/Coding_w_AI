import {
  ArrowRight,
  ArrowRightLeft,
  ChevronRight,
  CircleCheck,
  Info,
  Loader2,
  MoreHorizontal,
  PenLine,
  SendHorizontal,
  Sparkles,
  TriangleAlert,
  PanelRightClose,
  Pin,
  PinOff,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { agentMeta } from "../lib/agents";
import { isArchitectureView } from "../lib/architecture";
import { assistantSuggestions, conversation, elementLabel, PHASES } from "../lib/presentation";
import { usePresentation } from "../lib/presentationContext";
import { api } from "../lib/api";
import { chatContextOf, draftProblem, MAX_MESSAGE } from "../lib/assistant";
import { useRemote } from "../lib/useRemote";
import type { AssistAction, ChatMessage, DesignProposal, Finding, RequirementsResponse } from "../lib/types";
import { ASSIST_ITEMS } from "./requirements/AskAiMenu";
import { SuggestionCard } from "./requirements/SuggestionCard";
import { Badge, Button, cn, Markdown, RefChip } from "./ui";
import type { AssistFocus, ViewProps } from "./Workspace";

const VIEW_NAME: Record<string, string> = {
  overview: "Overview", requirements: "Requirements", design: "Design", review: "Design review", code: "Code", tests: "Tests",
  deploy: "Deployment", maintenance: "Maintenance", changes: "Changes", blueprint: "Living Blueprint", verify: "Verification",
  evidence: "Evidence", activity: "Activity", preview: "Run & Preview",
};

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const STATUS_KEY = "wingman-chat-status";
export function ChatPanel({ state, actions, onSelect, selected, goto, onCollapse, context, onContext, view, pinned, onPin, focus: open = {}, onFocus, onClearSelected }: ViewProps & {
  onCollapse?: () => void; context: string | null; onContext: (id: string | null) => void; view: string;
  pinned?: boolean; onPin?: (pinned: boolean) => void; focus?: AssistFocus; onFocus?: (focus: AssistFocus) => void;
  onClearSelected?: () => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  // One conversation in every view. Status lines (progress, approvals, change states) live in Activity and the Change
  // Studio; showing them here too is an option in the menu, remembered per browser.
  const [showStatus, setShowStatus] = useState(() => {
    try {
      return localStorage.getItem(STATUS_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [menu, setMenu] = useState(false);
  const toggleStatus = () => {
    const next = !showStatus;
    setShowStatus(next);
    setMenu(false);
    try {
      localStorage.setItem(STATUS_KEY, next ? "1" : "0");
    } catch {
      /* private mode: the choice lasts for this page only */
    }
  };
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const ctx = usePresentation();

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "end" });
  }, [state.chat.length, state.activity, state.busy, showStatus]);

  const lastQuestions = [...state.chat].reverse().find((m) => m.kind === "questions")?.id;
  const requirementsApproved = state.meta?.phases.requirements.status === "approved";
  const focus = context ? state.requirements?.document?.requirements.find((r) => r.id === context) : undefined;
  const { shown, hidden } = conversation(state.chat, showStatus);
  const suggestions = focus || !state.meta ? [] : assistantSuggestions(view, state.meta, ctx?.run ?? { busy: state.busy }, selected);
  const mock = state.calls.some((c) => c.model?.startsWith("mock:"));

  const proposals = useRemote(() => (state.meta ? api.designProposals(state.meta.id) : Promise.resolve([])), state.tick).data ?? [];

  async function send(message: string) {
    const body = message.trim();
    const problem = draftProblem(message, state.busy, sending);
    if (problem === "empty" || problem === "busy") return;    // no empty or duplicate sends
    if (problem) {
      setSendError(problem);
      return;
    }
    setSending(true);
    setSendError(null);
    const ok = await actions.sendMessage(body, chatContextOf(view, focus ? focus.id : null, selected, open));
    setSending(false);
    if (ok) setText("");                                      // the draft is cleared only once the server accepted it
    else {
      setText(message);
      setSendError("Not sent. Your text is kept; try again in a moment.");
    }
  }

  function applySuggestion(suggestion: string) {
    if (suggestion.endsWith("…")) {
      setText(suggestion.slice(0, -1));
      input.current?.focus();
    } else {
      send(suggestion);
    }
  }
  const phaseOfView = isArchitectureView(view) ? { code: "P2–P3", label: "Architecture" } : PHASES.find((p) => p.view === view);

  return (
    <aside className="flex h-full flex-col bg-[var(--surface)]" aria-label="Assistant">
      <div className="border-b border-[var(--line)] px-4 py-3">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold text-slate-100">Assistant</h2>
          <span className="min-w-0 truncate rounded-md bg-[var(--surface-2)] px-1.5 py-0.5 text-[11px] text-slate-400" title="What the assistant knows you are looking at">
            {phaseOfView ? `${phaseOfView.code} ${phaseOfView.label}` : VIEW_NAME[view] ?? view}
          </span>
          <div className="relative ml-auto">
            <button onClick={() => setMenu(!menu)} aria-label="Assistant options" aria-expanded={menu} aria-haspopup="true"
              className="grid size-8 place-items-center rounded-md text-slate-500 hover:bg-[var(--surface-2)] hover:text-slate-200">
              <MoreHorizontal className="size-4" aria-hidden />
            </button>
            {menu && (
              <div className="absolute right-0 top-9 z-20 w-64 rounded-lg bg-[var(--surface)] p-1 text-sm shadow-[var(--shadow-overlay)] ring-1 ring-[var(--line-strong)]">
                <label className="flex cursor-pointer items-start gap-2 rounded-md px-2.5 py-2 hover:bg-[var(--surface-2)]">
                  <input type="checkbox" className="mt-0.5" checked={showStatus} onChange={toggleStatus} />
                  <span>
                    <span className="block text-slate-200">Show status updates</span>
                    <span className="block text-xs text-slate-500">Approvals, progress and change states. They are always in Activity.</span>
                  </span>
                </label>
                <button className="w-full rounded-md px-2.5 py-2 text-left text-slate-300 hover:bg-[var(--surface-2)]" onClick={() => { setMenu(false); goto("activity"); }}>
                  Open Activity
                </button>
              </div>
            )}
          </div>
          {onCollapse && (
            <button onClick={onCollapse} aria-label="Close the assistant" className="grid size-8 place-items-center rounded-md text-slate-500 hover:bg-[var(--surface-2)] hover:text-slate-200">
              <PanelRightClose className="size-4" aria-hidden />
            </button>
          )}
        </div>
        <p role="status" className="mt-1 truncate text-xs text-slate-500">
          {state.busy && (
            <span className="text-[var(--accent)]">
              {state.activity ? `${agentMeta(state.activity.agent).short}: ${state.activity.text}` : `Working: ${state.busyLabel}`}
            </span>
          )}
        </p>
      </div>

      <ContextBar selected={focus ? null : selected} open={open} onClearSelected={onClearSelected}
        onClearOpen={onFocus ? (key) => onFocus({ ...open, [key]: undefined }) : undefined} />

      {focus && (
        <div className="border-b border-[var(--line)] bg-[var(--accent-soft)] px-4 py-3" role="region" aria-label="Requirement in focus">
          <div className="flex items-start gap-2">
            <Sparkles className="mt-0.5 size-3.5 shrink-0 text-[var(--accent)]" aria-hidden />
            <div className="min-w-0 flex-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--accent)]">Talking about</div>
              <div className="truncate text-sm font-medium text-slate-100">
                <span className="mr-1.5 font-mono text-xs text-slate-500">{focus.id}</span>
                {focus.title}
              </div>
            </div>
            {onPin && (
              <button onClick={() => onPin(!pinned)} aria-pressed={!!pinned}
                aria-label="Keep this requirement when you change pages"
                title={pinned ? "Kept while you navigate" : "Ends when you leave P1 unless you keep it"}
                className="rounded-md p-1 text-slate-500 hover:bg-[var(--surface)] hover:text-slate-200">
                {pinned ? <PinOff className="size-3.5" aria-hidden /> : <Pin className="size-3.5" aria-hidden />}
              </button>
            )}
            <button onClick={() => onContext(null)} aria-label="Stop talking about this requirement" className="rounded-md p-1 text-slate-500 hover:bg-[var(--surface)] hover:text-slate-200">
              <X className="size-3.5" />
            </button>
          </div>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {ASSIST_ITEMS.map((item) => (
              <button
                key={item.action}
                disabled={state.busy}
                title={item.outcome}
                onClick={() => actions.assist(item.action as AssistAction, focus.id)}
                className="rounded-full bg-[var(--surface)] px-2.5 py-1 text-[11px] font-medium text-slate-300 ring-1 ring-inset ring-[var(--line-strong)] transition hover:text-slate-100 disabled:opacity-50"
              >
                {item.label}
              </button>
            ))}
          </div>
          <p className="mt-2 text-[11px] leading-snug text-slate-500">The Analyst sees this requirement. Answers are explanations; a change is only ever a proposal you accept or reject.</p>
        </div>
      )}

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4" role="log" aria-live="polite" aria-label="Messages">
        {shown.length === 0 && (
          <p className="text-sm text-slate-500">
            Ask about anything in this project, or describe a change in your own words. Wingman suggests how to handle it; nothing is applied without your approval.
          </p>
        )}
        {!showStatus && hidden > 0 && (
          <p className="text-[11px] text-slate-500">
            {hidden} status update{hidden === 1 ? "" : "s"} not shown here.{" "}
            <button className="font-medium text-[var(--accent)] hover:underline" onClick={toggleStatus}>Show</button>
          </p>
        )}
        {condense(shown).map((item) =>
          item.type === "group" ? (
            <StatusGroup key={item.id} messages={item.messages} goto={goto} />
          ) : (
            <Message
              key={item.message.id}
              message={item.message}
              interactive={item.message.id === lastQuestions && state.pendingQuestions && !state.busy}
              onSelect={onSelect}
              goto={goto}
              requirements={state.requirements}
              busy={state.busy}
              resolve={actions.resolveSuggestion}
              approved={requirementsApproved}
              proposals={proposals}
              resolveProposal={actions.resolveDesignProposal}
            />
          ),
        )}
        {state.busy && <Typing agent={state.activity?.agent} text={state.activity?.text ?? state.busyLabel} />}
        <div ref={bottom} />
      </div>

      <div className="border-t border-[var(--line)] p-3">
        {suggestions.length > 0 && !text && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {suggestions.map((s) => (
              <button
                key={s.label}
                onClick={() => applySuggestion(s.text)}
                className="min-h-7 rounded-full bg-[var(--surface-2)] px-2.5 py-1 text-xs text-slate-300 ring-1 ring-inset ring-[var(--line)] transition hover:text-slate-100"
              >
                {s.label}
              </button>
            ))}
          </div>
        )}
        <div className="flex items-end gap-2 rounded-lg bg-[var(--surface)] p-1.5 ring-1 ring-inset ring-[var(--line-strong)] focus-within:ring-2 focus-within:ring-[var(--accent)]">
          <textarea
            ref={input}
            value={text}
            onChange={(e) => { setText(e.target.value); if (sendError) setSendError(null); }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send(text);
              }
            }}
            rows={Math.min(5, Math.max(1, text.split("\n").length))}
            aria-label="Message to the agents"
            placeholder={state.busy ? "The agents are working…" : focus ? `Ask about ${focus.id}…` : "Ask a question or describe a change…"}
            disabled={state.busy || sending}
            aria-invalid={text.trim().length > MAX_MESSAGE || undefined}
            aria-describedby="chat-hint"
            className="max-h-32 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-100 outline-none placeholder:text-slate-600 disabled:opacity-60"
          />
          <Button variant="primary" size="sm" className="h-8 w-8 px-0" onClick={() => void send(text)} disabled={!text.trim() || state.busy || sending} aria-label="Send">
            <SendHorizontal className="size-4" aria-hidden />
          </Button>
        </div>
        {sendError && <p role="alert" className="mt-1.5 text-xs tone-danger">{sendError}</p>}
        {text.length > MAX_MESSAGE * 0.8 && (
          <p className={cn("mt-1 text-right text-[11px]", text.trim().length > MAX_MESSAGE ? "tone-danger" : "text-slate-500")}>{text.trim().length} / {MAX_MESSAGE}</p>
        )}
        <p id="chat-hint" className="mt-1.5 text-[11px] leading-snug text-slate-500">
          {mock ? "Mock mode: replies are simulated, no AI budget is used." : "Sending asks an AI agent (uses the AI budget). Changes come back as proposals; nothing is applied without you."}
        </p>
      </div>
    </aside>
  );
}

type Item = { type: "message"; message: ChatMessage } | { type: "group"; id: string; messages: ChatMessage[] };
const QUIET = new Set(["notice", "approval", "handoff", "info"]);

/** Runs of routine system notices become one expandable line. Nothing is dropped; the full history stays reachable. */
function condense(messages: ChatMessage[]): Item[] {
  const out: Item[] = [];
  let run: ChatMessage[] = [];
  const flush = () => {
    if (run.length >= 2) out.push({ type: "group", id: run[0].id, messages: run });
    else run.forEach((message) => out.push({ type: "message", message }));
    run = [];
  };
  for (const message of messages) {
    if (message.role === "system" && QUIET.has(message.kind)) run.push(message);
    else {
      flush();
      out.push({ type: "message", message });
    }
  }
  flush();
  return out;
}

function StatusGroup({ messages, goto }: { messages: ChatMessage[]; goto: (view: string) => void }) {
  return (
    <details className="group rounded-lg bg-[var(--surface-2)] px-3 py-2 text-xs text-slate-400">
      <summary className="flex cursor-pointer list-none items-center gap-2">
        <ChevronRight className="size-3.5 shrink-0 transition-transform group-open:rotate-90" aria-hidden />
        <span className="truncate">
          {messages.length} status updates · latest: <span className="text-slate-300">{messages.at(-1)!.text.replace(/[*_`]/g, "").slice(0, 60)}</span>
        </span>
      </summary>
      <ul className="mt-2 space-y-1.5 border-t border-[var(--line)] pt-2">
        {messages.map((m) => (
          <li key={m.id}>
            <Markdown text={m.text} />
            {typeof m.payload.change_id === "string" && (
              <button className="mt-1 text-xs font-medium text-[var(--accent)] hover:underline" onClick={() => {
                try { sessionStorage.setItem("wingman-open-change", m.payload.change_id); } catch { /* ignore */ }
                goto("changes");
              }}>
                Open {m.payload.change_id}
              </button>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Where an artefact named in a chat message is shown. */
const ARTEFACT_VIEW: Record<string, string> = { requirements: "requirements", design: "design", code: "code", tests: "tests", testrun: "tests", deploy: "deploy", mutation: "verify", drift: "maintenance" };

function Message({
  message,
  interactive,
  onSelect,
  goto,
  requirements,
  busy,
  resolve,
  approved,
  proposals,
  resolveProposal,
}: {
  approved: boolean;
  proposals: DesignProposal[];
  resolveProposal: (id: string, decision: "accept" | "reject") => void;
  message: ChatMessage;
  interactive: boolean;
  onSelect: (ref: string) => void;
  goto: (view: string) => void;
  requirements: RequirementsResponse | null;
  busy: boolean;
  resolve: (id: string, decision: "accept" | "reject") => void;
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
          <div className="mt-1 text-right text-[10px] text-slate-400">{time}</div>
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
          <ModeBadge message={message} />
          {message.kind === "handoff" && (
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
              <ArrowRight className="size-3" /> {agentMeta(message.payload.to).short}
            </span>
          )}
          <span className="text-[10px] text-slate-500">{time}</span>
        </div>
        <div className="rounded-2xl rounded-tl-md bg-white/[0.035] px-3.5 py-2.5 text-sm text-slate-200 ring-1 ring-white/[0.07]">
          <Markdown text={message.text} />
          {message.kind === "questions" && (
            <>
              <p className="mt-1.5 text-xs text-slate-500">{message.payload.questions?.length ?? 0} questions, answered in the Requirements view.</p>
              {interactive && (
                <Button size="sm" variant="primary" className="mt-3" onClick={() => goto("requirements")}>
                  Answer them <ArrowRight className="size-3.5" />
                </Button>
              )}
            </>
          )}
          <Sources message={message} />
          {message.payload.action?.view && (
            <Button size="sm" className="mt-3" onClick={() => goto(message.payload.action.view)}>
              {message.payload.action.label ?? "Open"} <ArrowRight className="size-3.5" />
            </Button>
          )}
          {message.kind === "design_proposal" && (
            <DesignProposalCard message={message} proposal={proposals.find((p) => p.id === message.payload.proposal_id)} busy={busy}
              onResolve={(d) => resolveProposal(message.payload.proposal_id, d)} onSelect={onSelect} goto={goto} />
          )}
          {message.kind === "suggestion" && <SuggestionInChat id={message.payload.suggestion_id} requirements={requirements} busy={busy} resolve={resolve} goto={goto} approved={approved} />}
          {message.kind === "changes" && <DiffChips diff={message.payload.diff} onSelect={onSelect} />}
          {message.kind === "review" && (
            <ReviewSummary payload={message.payload as ReviewPayload} onSelect={onSelect} />
          )}
          {message.kind === "artefact" && (
            <Button size="sm" className="mt-3" onClick={() => goto(ARTEFACT_VIEW[message.payload.artefact as string] ?? "requirements")}>
              Open {message.payload.artefact} <ArrowRight className="size-3.5" />
            </Button>
          )}
          {typeof message.payload.change_id === "string" && (
            <Button size="sm" className="mt-3" onClick={() => {
              try { sessionStorage.setItem("wingman-open-change", message.payload.change_id); } catch { /* ignore */ }
              goto("changes");
            }}>
              Open {message.payload.change_id} in the Change Studio <ArrowRight className="size-3.5" />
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

/** Which project data the assistant actually had: shown after the bar, and what it could not get. */
function ContextBar({ selected, open, onClearSelected, onClearOpen }: {
  selected: string | null; open: AssistFocus; onClearSelected?: () => void; onClearOpen?: (key: keyof AssistFocus) => void;
}) {
  const items: { key: string; label: string; clear?: () => void }[] = [];
  if (selected) items.push({ key: "selected", label: elementLabel(selected), clear: onClearSelected });
  if (open.file) items.push({ key: "file", label: open.file, clear: onClearOpen ? () => onClearOpen("file") : undefined });
  if (open.change_id) items.push({ key: "change", label: open.change_id, clear: onClearOpen ? () => onClearOpen("change_id") : undefined });
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 border-b border-[var(--line)] px-4 py-2" role="region" aria-label="In context">
      <span className="text-[11px] text-slate-500">In context:</span>
      {items.map((i) => (
        <span key={i.key} className="inline-flex max-w-full items-center gap-1 rounded-full bg-[var(--surface-2)] px-2 py-0.5 text-[11px] text-slate-300 ring-1 ring-inset ring-[var(--line)]">
          <span className="min-w-0 truncate font-mono" title={i.label}>{i.label}</span>
          {i.clear && (
            <button onClick={i.clear} aria-label={`Remove ${i.label} from the assistant's context`} className="rounded-full p-0.5 text-slate-500 hover:text-slate-200">
              <X className="size-3" aria-hidden />
            </button>
          )}
        </span>
      ))}
    </div>
  );
}

const MODES: Record<string, { label: string; tone: "slate" | "amber" | "sky" | "rose" }> = {
  explanation: { label: "Explanation", tone: "slate" },
  proposal: { label: "Proposal · needs your decision", tone: "amber" },
  guidance: { label: "Your action", tone: "sky" },
  clarification: { label: "Question to you", tone: "sky" },
  scope: { label: "Out of scope", tone: "slate" },
};

function ModeBadge({ message }: { message: ChatMessage }) {
  const mode = message.kind === "suggestion" || message.kind === "design_proposal" ? "proposal" : message.payload?.mode;
  const m = mode ? MODES[mode] : undefined;
  return m ? <Badge tone={m.tone}>{m.label}</Badge> : null;
}

function Sources({ message }: { message: ChatMessage }) {
  const used: string[] = message.payload?.sources ?? [];
  const missing: string[] = message.payload?.missing ?? [];
  if (!used.length && !missing.length) return null;
  return (
    <div className="mt-2.5 space-y-1 border-t border-white/[0.06] pt-2 text-[11px] text-slate-500">
      {used.length > 0 && <p><span className="font-medium text-slate-400">Read from the project:</span> {used.join(" · ")}</p>}
      {missing.length > 0 && <p><span className="font-medium tone-warning">Not available:</span> {missing.join(" · ")}</p>}
    </div>
  );
}

function DesignProposalCard({ message, proposal, busy, onResolve, onSelect, goto }: {
  message: ChatMessage; proposal?: DesignProposal; busy: boolean; onResolve: (d: "accept" | "reject") => void;
  onSelect: (ref: string) => void; goto: (view: string) => void;
}) {
  const status = proposal?.status ?? "pending";
  const unrequested = [...(message.payload.unrequested?.removed ?? []), ...(message.payload.unrequested?.changed ?? [])];
  const findings: string[] = message.payload.findings ?? [];
  return (
    <div className="mt-3 rounded-lg bg-[var(--surface)] p-3 ring-1 ring-[var(--line)]" role="group" aria-label={`Design proposal ${message.payload.proposal_id}`}>
      <p className="text-xs text-slate-400">Proposed change to design v{message.payload.base_version}. The design is unchanged until you accept it.</p>
      <DiffChips diff={message.payload.diff} onSelect={onSelect} />
      {unrequested.length > 0 && (
        <p className="mt-2 text-xs tone-warning">Also touches elements your request did not name: {unrequested.join(", ")}.</p>
      )}
      {findings.length > 0 && (
        <p className="mt-2 text-xs tone-warning">{findings.length} blocking design rule finding{findings.length === 1 ? "" : "s"} in the proposal: {findings.slice(0, 2).join("; ")}</p>
      )}
      {status === "pending" ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="primary" disabled={busy} onClick={() => onResolve("accept")}>Accept and apply</Button>
          <Button size="sm" disabled={busy} onClick={() => onResolve("reject")}>Reject</Button>
          <button className="text-xs font-medium text-[var(--accent)] hover:underline" onClick={() => goto("design")}>Open Architecture</button>
        </div>
      ) : (
        <p className="mt-2 text-xs text-slate-400">
          {status === "accepted" ? "Accepted: written as a new design version." : status === "rejected" ? "Rejected: nothing was changed."
            : "Outdated: the design changed since (or was approved). Ask again for a current proposal."}
        </p>
      )}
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
  /** root causes (current messages); older messages carried the first findings instead */
  groups?: { key: string; title: string; severity: "error" | "warning" | "info"; count: number }[];
  findings?: Finding[];
}

/** A compact summary only: the findings themselves live in the Review tab, which is the one place to work on them. */
function ReviewSummary({ payload, onSelect }: { payload: ReviewPayload; onSelect: (ref: string) => void }) {
  const top = payload.groups?.filter((g) => g.severity !== "info").slice(0, 2);
  return (
    <div className="mt-3 space-y-2">
      <div className="flex gap-1.5">
        <Badge tone={payload.counts.error ? "rose" : "slate"}>{payload.counts.error} errors</Badge>
        <Badge tone={payload.counts.warning ? "amber" : "slate"}>{payload.counts.warning} warnings</Badge>
        <Badge tone="slate">{payload.counts.info} notes</Badge>
      </div>
      {top
        ? top.map((g) => (
            <div key={g.key} className="flex gap-2 text-xs text-slate-300">
              <TriangleAlert className={cn("mt-0.5 size-3.5 shrink-0", g.severity === "error" ? "text-rose-400" : "text-amber-400")} aria-hidden />
              <span className="min-w-0">{g.title}{g.count > 1 ? ` (${g.count} findings)` : ""}</span>
            </div>
          ))
        : (payload.findings ?? [])
            .filter((f) => f.severity !== "info")
            .slice(0, 2)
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


function SuggestionInChat({ id, requirements, busy, resolve, goto, approved }: { approved: boolean; id: string; requirements: RequirementsResponse | null; busy: boolean; resolve: (id: string, d: "accept" | "reject") => void; goto: (view: string) => void }) {
  const suggestion = requirements?.suggestions.find((s) => s.id === id);
  const doc = requirements?.document;
  if (!suggestion || !doc) return null;
  return (
    <div className="mt-3">
      <SuggestionCard suggestion={suggestion} doc={doc} busy={busy} compact={suggestion.status !== "pending"} reopens={requirements?.document ? approved : false} onResolve={(d) => resolve(id, d)} />
      <button onClick={() => goto("requirements")} className="mt-2 text-xs font-medium text-[var(--accent)] hover:underline">
        See the exact changes in Requirements
      </button>
    </div>
  );
}
