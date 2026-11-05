import { ChevronRight, Cpu, Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";

import type { Health } from "../lib/types";
import { useProject } from "../lib/useProject";
import { ActivityView } from "./ActivityView";
import { ChatPanel } from "./ChatPanel";
import { DesignView } from "./DesignView";
import { Logo } from "./Logo";
import { PhaseRail } from "./PhaseRail";
import { CodeView } from "./CodeView";
import { DeployView } from "./DeployView";
import { MaintenanceView } from "./MaintenanceView";
import { TestsView } from "./TestsView";
import { RequirementsView } from "./RequirementsView";
import { TraceDrawer } from "./TraceDrawer";
import { TraceView } from "./TraceView";
import { Button, cn, EmptyState, formatCost } from "./ui";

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
  const goto = (target: string) => navigate(projectId, target);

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
      <div className="app-glow grid h-full place-items-center">
        <Loader2 className="size-6 animate-spin text-slate-500" />
      </div>
    );
  }

  const shared = { state, actions, selected, onSelect: setSelected, goto };

  return (
    <div className="app-glow flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-white/[0.06] px-4">
        <Logo onClick={() => navigate(null)} />
        <ChevronRight className="size-4 text-slate-600" />
        <span className="truncate text-sm font-medium text-slate-200">{state.meta.name}</span>
        <div className="ml-auto flex items-center gap-2">
          <ModelPill health={health} />
          <span className="rounded-lg bg-white/[0.04] px-2.5 py-1 text-xs text-slate-300 ring-1 ring-inset ring-white/10">
            {formatCost(state.meta.cost.usd)} · {state.meta.cost.calls} {state.meta.cost.calls === 1 ? "call" : "calls"}
          </span>
          <span
            title={state.connected ? "Live updates connected" : "Reconnecting…"}
            className={cn("size-2 rounded-full", state.connected ? "bg-emerald-400" : "bg-rose-400 pulse-dot")}
          />
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <PhaseRail meta={state.meta} view={view} onNavigate={goto} />

        <main className="relative min-w-0 flex-1 overflow-hidden">
          <div className="h-full overflow-y-auto">
            {view === "requirements" && <RequirementsView {...shared} />}
            {(view === "design" || view === "review") && (
              <DesignView {...shared} initialTab={view === "review" ? "review" : undefined} />
            )}
            {view === "trace" && <TraceView {...shared} />}
            {view === "activity" && <ActivityView {...shared} health={health} />}
            {view === "code" && <CodeView {...shared} />}
            {view === "tests" && <TestsView {...shared} />}
            {view === "deploy" && <DeployView {...shared} />}
            {view === "maintenance" && <MaintenanceView {...shared} />}
          </div>
          {selected && (
            <TraceDrawer
              refId={selected}
              state={state}
              onSelect={setSelected}
              onClose={() => setSelected(null)}
            />
          )}
        </main>

        <ChatPanel {...shared} />
      </div>

      {state.error && (
        <div className="fade-up fixed bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-xl bg-rose-950/90 px-4 py-2.5 text-sm text-rose-100 shadow-2xl ring-1 ring-rose-400/30 backdrop-blur">
          {state.error}
          <button onClick={actions.dismissError} className="text-rose-300 hover:text-white">
            <X className="size-4" />
          </button>
        </div>
      )}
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
    <span
      title={tooltip}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs ring-1 ring-inset",
        active || health.mock ? "bg-white/[0.04] text-slate-300 ring-white/10" : "bg-rose-500/10 text-rose-300 ring-rose-400/25",
      )}
    >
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
}
