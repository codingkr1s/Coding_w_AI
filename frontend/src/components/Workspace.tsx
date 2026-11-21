import { ArrowRight, ChevronRight, Cpu, Loader2, MessagesSquare, PanelRightClose, X } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";

import { attentionFor, PHASE_META } from "../lib/phase";
import type { AssistAction, Health } from "../lib/types";
import { useProject } from "../lib/useProject";
import { ActivityView } from "./ActivityView";
import { api } from "../lib/api";
import { useRemote } from "../lib/useRemote";
import { ChangeStudioView } from "./ChangeStudioView";
import { ChatPanel } from "./ChatPanel";
import { CodeView } from "./CodeView";
import { DeployView } from "./DeployView";
import { DesignView } from "./DesignView";
import { EvidenceView } from "./EvidenceView";
import { Logo } from "./Logo";
import { MaintenanceView } from "./MaintenanceView";
import { PhaseRail } from "./PhaseRail";
import { RequirementsView } from "./RequirementsView";
import { TestsView } from "./TestsView";
import { ThemeToggle } from "./ThemeToggle";
import { TraceDrawer } from "./TraceDrawer";
import { TraceView } from "./TraceView";
import { Button, cn, EmptyState, formatCost } from "./ui";
import { VerificationView } from "./VerificationView";

// React Flow is only needed for the blueprint: load it on demand to keep the first page small.
const BlueprintView = lazy(() => import("./BlueprintView").then((m) => ({ default: m.BlueprintView })));

/** Cross-phase views: they show their own status, so the phase "next step" banner is not repeated there. */
const CROSS_VIEWS = new Set(["changes", "blueprint", "verify", "evidence", "activity", "trace"]);

/** The person's own choice, if they ever made one. Null means "no preference": the app picks a sensible default. */
function storedAgentsPref(): boolean | null {
  try {
    const v = localStorage.getItem("wingman-agents-open");
    if (v !== null) return v === "1";
  } catch {
    /* ignore */
  }
  return null;
}

export function Workspace({
  projectId,
  view,
  health,
  navigate,
}: {
  projectId: string;
  view: string;
  health: Health | null;
  navigate: (projectId: string | null, view?: string) => void;
}) {
  const { state, actions } = useProject(projectId);
  const [selected, setSelected] = useState<string | null>(null);
  const [agentsPref, setAgentsPref] = useState<boolean | null>(storedAgentsPref);
  const [assistOpen, setAssistOpen] = useState(false); // opened by "Improve with AI"; does not overwrite the saved preference
  const [chatContext, setChatContext] = useState<string | null>(null);
  const goto = (target: string) => navigate(projectId, target);
  const changes = useRemote(() => api.changes(projectId), state.tick).data ?? [];
  const pendingChanges = changes.filter((c) => c.status === "awaiting_approval" || c.status === "awaiting_code_approval").length;

  const setAgents = (open: boolean) => {
    setAgentsPref(open);
    setAssistOpen(false);
    try {
      localStorage.setItem("wingman-agents-open", open ? "1" : "0");
    } catch {
      /* ignore */
    }
  };

  /** "Improve with AI" on one requirement: open the assistant on that requirement; optionally run one quick action. */
  const askAbout = (id: string | null, action?: AssistAction) => {
    setChatContext(id);
    if (id) setAssistOpen(true);
    if (id && action) void actions.assist(action, id);
  };

  useEffect(() => {
    if (!state.error) return;
    const timer = setTimeout(actions.dismissError, 7000);
    return () => clearTimeout(timer);
  }, [state.error, actions.dismissError]);

  if (state.notFound) {
    return (
      <div className="app-glow h-full">
        <EmptyState icon={<X className="size-5" />} title="Project not found">
          <Button className="mt-4" onClick={() => navigate(null)}>
            Back to projects
          </Button>
        </EmptyState>
      </div>
    );
  }
  if (!state.meta) {
    return (
      <div className="app-glow grid h-full place-items-center" aria-busy="true">
        <Loader2 className="size-6 animate-spin text-slate-500" />
      </div>
    );
  }

  // Default: the side panel stays closed while reviewing requirements (the page already shows everything), and is
  // open on wide screens elsewhere. A saved choice always wins; asking about a requirement opens it.
  const reviewingRequirements = view === "requirements";
  const autoOpen = !reviewingRequirements && window.innerWidth >= 1280;
  const agentsOpen = assistOpen || (agentsPref ?? autoOpen);
  const shared = { state, actions, selected, onSelect: setSelected, goto, askAbout };
  const attention = attentionFor(state.meta);

  return (
    <div className="app-glow flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-[var(--line)] px-4">
        <Logo onClick={() => navigate(null)} />
        <ChevronRight className="size-4 text-slate-500" />
        <span className="truncate text-sm font-medium text-slate-100">{state.meta.name}</span>
        <div className="ml-auto flex items-center gap-2">
          <ModelPill health={health} />
          <span className="hidden rounded-md px-2 py-1 text-xs text-slate-400 ring-1 ring-inset ring-[var(--line)] sm:inline" title="AI cost so far for this project (paid-tier price estimate)">
            {formatCost(state.meta.cost.usd)} · {state.meta.cost.calls} {state.meta.cost.calls === 1 ? "call" : "calls"}
          </span>
          <span title={state.connected ? "Live updates connected" : "Reconnecting…"} className={cn("size-2 rounded-full", state.connected ? "bg-emerald-500" : "bg-rose-500 pulse-dot")} />
          <ThemeToggle />
          <button
            onClick={() => setAgents(!agentsOpen)}
            aria-pressed={agentsOpen}
            aria-label={agentsOpen ? "Hide the agent panel" : "Show the agent panel"}
            className={cn("relative flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium ring-1 ring-inset transition-colors", agentsOpen ? "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/30" : "text-slate-300 ring-[var(--line-strong)] hover:bg-[var(--surface-2)]")}
          >
            {agentsOpen ? <PanelRightClose className="size-3.5" /> : <MessagesSquare className="size-3.5" />}
            Agents
            {state.busy && !agentsOpen && <span className="absolute -right-0.5 -top-0.5 size-2 rounded-full bg-sky-400 pulse-dot" />}
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <PhaseRail meta={state.meta} view={view} onNavigate={goto} pendingChanges={pendingChanges} />

        <main className="relative min-w-0 flex-1 overflow-hidden">
          <div className="h-full overflow-y-auto">
            {pendingChanges > 0 && view !== "changes" && (
              <div className="mx-4 mt-4 flex items-center gap-3 rounded-lg bg-amber-500/[0.08] px-4 py-2.5 text-sm ring-1 ring-inset ring-amber-400/30" role="status">
                <span className="min-w-0 flex-1 text-slate-100">
                  {pendingChanges === 1 ? "A change is ready for your review." : `${pendingChanges} changes are ready for your review.`}{" "}
                  <span className="text-slate-400">Nothing has been applied yet.</span>
                </span>
                <Button size="sm" variant="secondary" onClick={() => goto("changes")}>
                  Open Change Studio <ArrowRight className="size-3.5" />
                </Button>
              </div>
            )}
            {view !== "requirements" && !CROSS_VIEWS.has(view) && attention.kind !== "done" && !(attention.view === view && attention.kind === "working") && (
              <NextStep attention={attention} here={attention.view === view} busy={state.busy} label={state.busyLabel} onGo={() => goto(attention.view)} />
            )}
            {view === "requirements" && <RequirementsView {...shared} />}
            {(view === "design" || view === "review") && <DesignView {...shared} initialTab={view === "review" ? "review" : undefined} />}
            {view === "blueprint" && (
              <Suspense fallback={<div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" /></div>}>
                <BlueprintView {...shared} />
              </Suspense>
            )}
            {view === "trace" && <TraceView {...shared} />}
            {view === "activity" && <ActivityView {...shared} health={health} />}
            {view === "code" && <CodeView {...shared} />}
            {view === "tests" && <TestsView {...shared} />}
            {view === "deploy" && <DeployView {...shared} />}
            {view === "maintenance" && <MaintenanceView {...shared} />}
            {view === "changes" && <ChangeStudioView {...shared} />}
            {view === "verify" && <VerificationView {...shared} />}
            {view === "evidence" && <EvidenceView {...shared} />}
          </div>
          {selected && <TraceDrawer refId={selected} state={state} onSelect={setSelected} onClose={() => setSelected(null)} />}
        </main>

        {agentsOpen && <ChatPanel {...shared} context={chatContext} onContext={setChatContext} onCollapse={() => setAgents(false)} />}
      </div>

      {state.error && (
        <div role="alert" className="fade-up fixed bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-lg bg-rose-600 px-4 py-2.5 text-sm text-white shadow-xl">
          {state.error}
          <button onClick={actions.dismissError} aria-label="Dismiss" className="opacity-80 hover:opacity-100">
            <X className="size-4" />
          </button>
        </div>
      )}
    </div>
  );
}

function NextStep({ attention, here, busy, label, onGo }: { attention: ReturnType<typeof attentionFor>; here: boolean; busy: boolean; label: string; onGo: () => void }) {
  const phase = PHASE_META.find((p) => p.id === attention.phase)!;
  const tone = attention.kind === "fix" || attention.kind === "stale" ? "bg-rose-500/[0.07] ring-rose-400/25" : attention.needsYou ? "bg-amber-500/[0.08] ring-amber-400/30" : "bg-[var(--surface-2)] ring-[var(--line)]";
  return (
    <div className={cn("mx-4 mt-4 flex items-center gap-3 rounded-lg px-4 py-2.5 text-sm ring-1 ring-inset", tone)} role="status">
      <span className="font-mono text-xs text-slate-500">{phase.code}</span>
      <div className="min-w-0 flex-1">
        <span className="font-medium text-slate-100">{busy ? label || "Agents are working" : attention.title}</span>
        <span className="ml-2 hidden text-slate-400 md:inline">{busy ? "Results appear here as soon as they are ready." : attention.detail}</span>
      </div>
      {!here && !busy && (
        <Button size="sm" variant="secondary" onClick={onGo}>
          Open {phase.label} <ArrowRight className="size-3.5" />
        </Button>
      )}
      {busy && <Loader2 className="size-4 animate-spin text-slate-500" aria-hidden />}
    </div>
  );
}

function ModelPill({ health }: { health: Health | null }) {
  if (!health) return null;
  const chain = health.agents.architect ?? [];
  const active = chain.find((spec) => health.providers[spec.split(":")[0]]?.ok);
  const label = health.mock ? "mock mode" : active ? active.split(":").slice(1).join(":") : "no LLM configured";
  const tooltip = Object.entries(health.agents)
    .map(([agent, specs]) => `${agent}: ${specs.join(" → ")}`)
    .join("\n");
  return (
    <span title={tooltip} className={cn("hidden items-center gap-1.5 rounded-md px-2 py-1 text-xs ring-1 ring-inset md:inline-flex", active || health.mock ? "text-slate-300 ring-[var(--line)]" : "bg-rose-500/10 text-rose-300 ring-rose-400/25")}>
      <Cpu className="size-3.5 text-slate-500" />
      {label}
    </span>
  );
}

export interface ViewProps {
  state: ReturnType<typeof useProject>["state"];
  actions: ReturnType<typeof useProject>["actions"];
  selected: string | null;
  onSelect: (ref: string) => void;
  goto: (view: string) => void;
  /** Open the agent assistant about one requirement, optionally running a quick action (an explicit AI call). */
  askAbout: (requirementId: string | null, action?: AssistAction) => void;
}
