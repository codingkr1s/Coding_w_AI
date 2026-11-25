import { ArrowRight, ChevronRight, Cpu, Loader2, Menu, MessagesSquare, Wifi, WifiOff, X } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";

import { api } from "../lib/api";
import { keepsRequirementFocus } from "../lib/assistant";
import { nextAction, phaseStatuses } from "../lib/presentation";
import { PresentationContext, type PresentationValue } from "../lib/presentationContext";
import type { AssistAction, Health } from "../lib/types";
import { useFocusTrap } from "../lib/useFocusTrap";
import { useMediaQuery } from "../lib/useMediaQuery";
import { useProject } from "../lib/useProject";
import { useRemote } from "../lib/useRemote";
import { RuntimeContext, useRuntime } from "../lib/useRuntime";
import { ActivityView } from "./ActivityView";
import { ChangeStudioView } from "./ChangeStudioView";
import { ChatPanel } from "./ChatPanel";
import { CodeView } from "./CodeView";
import { DeployView } from "./DeployView";
import { DesignView } from "./DesignView";
import { EvidenceView } from "./EvidenceView";
import { Logo } from "./Logo";
import { MaintenanceView } from "./MaintenanceView";
import { OverviewView } from "./OverviewView";
import { PhaseRail } from "./PhaseRail";
import { RequirementsView } from "./RequirementsView";
import { RunPreviewView } from "./RunPreviewView";
import { TestsView } from "./TestsView";
import { ThemeToggle } from "./ThemeToggle";
import { TraceDrawer } from "./TraceDrawer";
import { Button, cn, EmptyState, formatCost } from "./ui";
import { VerificationView } from "./VerificationView";

// React Flow is only needed for the blueprint: load it on demand to keep the first page small.
const BlueprintView = lazy(() => import("./BlueprintView").then((m) => ({ default: m.BlueprintView })));

/** Views that are not one of the seven phases: the "next step" hint is not repeated there. */
const CROSS_VIEWS = new Set(["overview", "changes", "blueprint", "verify", "evidence", "activity", "preview"]);

export function Workspace({ projectId, view, health, navigate }: {
  projectId: string;
  view: string;
  health: Health | null;
  navigate: (projectId: string | null, view?: string) => void;
}) {
  const { state, actions } = useProject(projectId);
  // Run & Preview session status at workspace level: it survives moving between views (the backend owns the session).
  const runtime = useRuntime(projectId, state.runtimeTick);
  const [selected, setSelected] = useState<string | null>(null);
  const [assistant, setAssistant] = useState(false);          // closed by default: opened on demand
  const [menuOpen, setMenuOpen] = useState(false);
  const [chatContext, setChatContext] = useState<string | null>(null);
  // "Keep while navigating": otherwise a requirement in focus ends when the developer leaves P1, so the assistant never
  // answers a question on another page about a requirement that is no longer on screen.
  const [chatPinned, setChatPinned] = useState(false);
  // What the current page has open (a source file, a change request), reported by the page itself.
  const [assistFocus, setAssistFocus] = useState<AssistFocus>({});
  useEffect(() => {
    if (!keepsRequirementFocus(view, chatPinned)) setChatContext(null);
  }, [view]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggleRef = useRef<HTMLButtonElement>(null);
  const docked = useMediaQuery("(min-width: 1280px)");
  const goto = (target: string) => {
    setMenuOpen(false);
    navigate(projectId, target);
  };
  const changes = useRemote(() => api.changes(projectId), state.tick).data ?? [];
  const pendingChanges = changes.filter((c) => c.status === "awaiting_approval" || c.status === "awaiting_code_approval").length;
  const hasCode = (state.meta?.versions.code ?? 0) > 0;
  const code = useRemote(() => (hasCode ? api.code(projectId) : Promise.resolve(null)), state.tick, hasCode).data;
  const codeBlocking = code?.manifest?.deviations.filter((d) => d.severity === "error").length ?? 0;
  const quality = state.design?.quality;
  const designFindings = quality?.blocking ?? 0;
  const designCauses = quality?.blocking_groups ?? 0;

  /** "Improve with AI" on one requirement: open the assistant on that requirement; optionally run one quick action. */
  const askAbout = (id: string | null, action?: AssistAction) => {
    setChatContext(id);
    if (id) setAssistant(true);
    if (id && action) void actions.assist(action, id);
  };

  useEffect(() => {
    if (!state.error) return;
    const timer = setTimeout(actions.dismissError, 7000);
    return () => clearTimeout(timer);
  }, [state.error, actions.dismissError]);

  // Moving to another view puts focus on its heading (screen readers announce the new page).
  // Not on the first load (the skip link stays the first stop); views that load data render their heading a moment
  // later, so it is retried for up to about a second.
  const firstView = useRef(true);
  useEffect(() => {
    if (firstView.current) {
      firstView.current = false;
      return;
    }
    let frame = 0;
    let id = 0;
    const tryFocus = () => {
      const h1 = document.querySelector<HTMLElement>("main h1");
      if (h1) h1.focus({ preventScroll: true });
      else if (frame++ < 60) id = requestAnimationFrame(tryFocus);
    };
    id = requestAnimationFrame(tryFocus);
    return () => cancelAnimationFrame(id);
  }, [view]);

  const presentation: PresentationValue | null = useMemo(() => {
    if (!state.meta) return null;
    const run = { busy: state.busy, jobPhase: state.meta.job?.phase,
      deployVerified: state.alignment?.deployment ? state.alignment.deployment.verified : undefined };
    return { meta: state.meta, run, view, statuses: phaseStatuses(state.meta, run), next: nextAction({ meta: state.meta, ...run, busyLabel: state.busyLabel, pendingChanges, codeBlocking,
      designBlocking: { findings: designFindings, causes: designCauses } }) };
  }, [state.meta, state.busy, state.busyLabel, state.alignment, pendingChanges, codeBlocking, designFindings, designCauses, view]);

  if (state.notFound) {
    return (
      <div className="h-full bg-[var(--bg)]">
        <EmptyState icon={<X className="size-5" />} title="Project not found">
          <Button className="mt-4" onClick={() => navigate(null)}>Back to projects</Button>
        </EmptyState>
      </div>
    );
  }
  if (!state.meta || !presentation) {
    return (
      <div className="grid h-full place-items-center bg-[var(--bg)]" aria-busy="true">
        <Loader2 className="size-6 animate-spin text-slate-500" aria-label="Loading the project" />
      </div>
    );
  }

  const shared = { state, actions, selected, onSelect: setSelected, goto, askAbout, setAssistFocus };
  const chatProps = { view, context: chatContext, onContext: (id: string | null) => { setChatContext(id); if (!id) setChatPinned(false); },
    pinned: chatPinned, onPin: setChatPinned, focus: assistFocus, onFocus: setAssistFocus, onClearSelected: () => setSelected(null),
    onCollapse: () => closeAssistant() };
  const next = presentation.next;
  const showHint = !CROSS_VIEWS.has(view) && next.needsYou && next.view !== view;
  const closeAssistant = () => {
    setAssistant(false);
    requestAnimationFrame(() => toggleRef.current?.focus());
  };

  return (
    <PresentationContext.Provider value={presentation}>
    <RuntimeContext.Provider value={runtime}>
      <div className="shell bg-[var(--bg)]" data-assist={assistant && docked ? "docked" : undefined}>
        {/* the app routes by hash, so the link must not change it: move focus by hand */}
        <a href="#content" className="skip-link" onClick={(e) => { e.preventDefault(); document.getElementById("content")?.focus(); }}>Skip to content</a>
        <header className="shell-top flex items-center gap-3 border-b border-[var(--line)] bg-[var(--surface)] px-3 sm:px-4">
          <button className="grid size-9 place-items-center rounded-md text-slate-400 hover:bg-[var(--surface-2)] min-[900px]:hidden" onClick={() => setMenuOpen(true)} aria-label="Open navigation" aria-expanded={menuOpen}>
            <Menu className="size-5" aria-hidden />
          </button>
          <Logo onClick={() => navigate(null)} />
          <ChevronRight className="size-4 text-slate-500" aria-hidden />
          <span className="min-w-0 truncate text-sm font-medium text-slate-100">{state.meta.name}</span>
          <div className="ml-auto flex items-center gap-2">
            <ModelPill health={health} />
            <span className="hidden rounded-md px-2 py-1 text-xs text-slate-400 ring-1 ring-inset ring-[var(--line)] md:inline" title="AI usage of this project (cost as reported by the provider)">
              {formatCost(state.meta.cost.usd)} · {state.meta.cost.calls} AI {state.meta.cost.calls === 1 ? "call" : "calls"}
            </span>
            <span role="status" className="flex items-center gap-1 text-xs text-slate-500" title={state.connected ? "Live updates connected" : "Live updates disconnected; reconnecting"}>
              {state.connected ? <Wifi className="size-3.5 tone-success" aria-hidden /> : <WifiOff className="size-3.5 tone-danger" aria-hidden />}
              <span className="sr-only">{state.connected ? "Live updates connected" : "Reconnecting to live updates"}</span>
            </span>
            <ThemeToggle />
            <button ref={toggleRef} onClick={() => (assistant ? closeAssistant() : setAssistant(true))} aria-expanded={assistant} aria-controls="assistant"
              className={cn("relative flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-medium ring-1 ring-inset transition-colors",
                assistant ? "bg-[var(--accent-soft)] text-[var(--accent)] ring-[var(--accent)]/30" : "text-slate-300 ring-[var(--line-strong)] hover:bg-[var(--surface-2)]")}>
              <MessagesSquare className="size-4" aria-hidden />
              <span className="max-sm:sr-only">Assistant</span>
              {state.busy && <span className="sr-only"> (agents are working)</span>}
              {state.busy && !assistant && <Loader2 className="size-3.5 animate-spin text-[var(--accent)]" aria-hidden />}
            </button>
          </div>
        </header>

        <div className="shell-rail max-[899px]:hidden">
          <PhaseRail view={view} onNavigate={goto} statuses={presentation.statuses} pendingChanges={pendingChanges} current={next.phase} runtime={runtime.status} />
        </div>

        <main id="main" className="shell-main relative overflow-hidden">
          {/* focusable so keyboard users can scroll it; the skip link lands here */}
          <div id="content" tabIndex={0} className="h-full overflow-y-auto focus:outline-none">
            {showHint && (
              <div className="mx-auto mt-4 flex max-w-5xl items-center gap-3 px-6 text-sm text-slate-400" role="status">
                <ArrowRight className="size-4 shrink-0 text-[var(--accent)]" aria-hidden />
                <span className="min-w-0 flex-1 truncate">Next for you: <span className="text-slate-200">{next.title}</span></span>
                {next.cta && <Button size="sm" variant="ghost" onClick={() => goto(next.view)}>{next.cta}</Button>}
              </div>
            )}
            {view === "overview" && <OverviewView {...shared} />}
            {view === "requirements" && <RequirementsView {...shared} />}
            {(view === "design" || view === "review") && <DesignView {...shared} initialTab={view === "review" ? "review" : undefined} />}
            {view === "blueprint" && (
              <Suspense fallback={<div className="grid h-60 place-items-center"><Loader2 className="size-5 animate-spin text-slate-500" aria-label="Loading" /></div>}>
                <BlueprintView {...shared} />
              </Suspense>
            )}
            {view === "activity" && <ActivityView {...shared} health={health} />}
            {view === "code" && <CodeView {...shared} />}
            {view === "tests" && <TestsView {...shared} />}
            {view === "deploy" && <DeployView {...shared} />}
            {view === "preview" && <RunPreviewView {...shared} />}
            {view === "maintenance" && <MaintenanceView {...shared} />}
            {view === "changes" && <ChangeStudioView {...shared} />}
            {view === "verify" && <VerificationView {...shared} />}
            {view === "evidence" && <EvidenceView {...shared} />}
          </div>
          {selected && <TraceDrawer refId={selected} state={state} onSelect={setSelected} onClose={() => setSelected(null)} />}
        </main>

        {assistant && docked && (
          <div className="shell-assist border-l border-[var(--line)]" id="assistant">
            <ChatPanel {...shared} {...chatProps} />
          </div>
        )}
        {assistant && !docked && <AssistantOverlay onClose={closeAssistant}><ChatPanel {...shared} {...chatProps} /></AssistantOverlay>}
        {menuOpen && <NavSheet onClose={() => setMenuOpen(false)}><PhaseRail view={view} onNavigate={goto} statuses={presentation.statuses} pendingChanges={pendingChanges} current={next.phase} runtime={runtime.status} /></NavSheet>}

        {state.error && (
          <div role="alert" className="fade-up fixed bottom-5 left-1/2 z-50 flex max-w-[90vw] -translate-x-1/2 items-center gap-3 rounded-lg bg-rose-600 px-4 py-2.5 text-sm text-white shadow-xl">
            <span className="min-w-0">{friendlyError(state.error)}</span>
            <button onClick={actions.dismissError} aria-label="Dismiss" className="opacity-80 hover:opacity-100">
              <X className="size-4" aria-hidden />
            </button>
          </div>
        )}
      </div>
    </RuntimeContext.Provider>
    </PresentationContext.Provider>
  );
}

/** API errors in words a developer can act on, without router internals. */
function friendlyError(message: string): string {
  if (/still working/i.test(message)) return "The agents are still busy with the previous step. Try again when they are done.";
  if (/budget/i.test(message)) return message.replace(/\s*Raise the limit.*$/, " You can raise the limit under Activity & budget.");
  if (/failed to fetch|networkerror/i.test(message)) return "Wingman's server cannot be reached. Check that it is still running.";
  return message;
}

function AssistantOverlay({ onClose, children }: { onClose: () => void; children: React.ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, true, onClose);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} data-focus-trap role="dialog" aria-modal="true" aria-label="Assistant" id="assistant" className="slide-in h-full w-full max-w-[420px] bg-[var(--surface)] shadow-[var(--shadow-overlay)]">
        {children}
      </div>
    </div>
  );
}

function NavSheet({ onClose, children }: { onClose: () => void; children: React.ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, true, onClose);
  return (
    <div className="fixed inset-0 z-40 bg-black/30" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} data-focus-trap role="dialog" aria-modal="true" aria-label="Navigation" className="h-full w-[260px] bg-[var(--surface)] shadow-[var(--shadow-overlay)]">
        {children}
      </div>
    </div>
  );
}

function ModelPill({ health }: { health: Health | null }) {
  if (!health) return null;
  const chain = health.agents.architect ?? [];
  const active = chain.find((spec) => health.providers[spec.split(":")[0]]?.ok);
  const label = health.mock ? "Simulated AI (mock)" : active ? active.split(":").slice(1).join(":").split("/").pop() : "No AI model configured";
  const tooltip = health.mock
    ? "This server answers with predefined mock artefacts. They do not implement your idea."
    : Object.entries(health.agents).map(([agent, specs]) => `${agent}: ${specs.join(" → ")}`).join("\n");
  return (
    <span title={tooltip} className={cn("hidden items-center gap-1.5 rounded-md px-2 py-1 text-xs ring-1 ring-inset lg:inline-flex",
      health.mock ? "bg-tone-warning tone-warning ring-amber-400/25" : active ? "text-slate-300 ring-[var(--line)]" : "bg-tone-danger tone-danger ring-rose-400/25")}>
      <Cpu className="size-3.5" aria-hidden />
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
  /** Tell the assistant what this page has open (only what the page really shows). */
  setAssistFocus?: (focus: AssistFocus) => void;
}

export interface AssistFocus {
  file?: string;
  change_id?: string;
}
