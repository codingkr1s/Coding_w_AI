import { ArrowRight, Boxes, CircleAlert, CircleCheck, FolderOpen, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import type { Health, PhaseId, ProjectMeta } from "../lib/types";
import { Logo } from "./Logo";
import { PHASES } from "./PhaseRail";
import { Badge, Button, Card, cn, formatCost, STATUS_DOT, timeAgo } from "./ui";

const EXAMPLES = [
  {
    label: "To-do app",
    name: "TaskFlow",
    description: "A simple to-do app where I can add tasks, mark them as done and see what is still open.",
  },
  {
    label: "Library system",
    name: "Library",
    description:
      "A small library management system. Members borrow and return books, librarians manage the catalogue, " +
      "and overdue loans are flagged. Web interface with a database.",
  },
  {
    label: "VeloCity e-bikes",
    name: "VeloCity",
    description:
      "VeloCity rents e-bikes on monthly subscriptions in three Swiss cities. Customers subscribe, pause or " +
      "cancel, and report damage with photos. An external AI service assesses the damage: minor damage with " +
      "high confidence is approved automatically, otherwise a fleet specialist reviews it, and suspected misuse " +
      "goes to customer service. An approved swap is delivered by courier if a replacement bike is in stock; " +
      "otherwise the customer joins a waiting list. Payments run through an external payment provider.",
  },
];

export function Home({ health, navigate }: { health: Health | null; navigate: (id: string | null) => void }) {
  const [projects, setProjects] = useState<ProjectMeta[] | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.projects().then(setProjects).catch(() => setProjects([]));
  }, []);

  async function create() {
    setCreating(true);
    setError(null);
    try {
      const meta = await api.createProject(name.trim() || "Untitled project", description.trim());
      navigate(meta.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setCreating(false);
    }
  }

  const canCreate = description.trim().length >= 10 && !creating;

  return (
    <div className="app-glow min-h-full">
      <header className="mx-auto flex h-16 max-w-6xl items-center px-6">
        <Logo />
      </header>

      <main className="mx-auto max-w-6xl px-6 pb-16">
        <section className="pb-10 pt-8">
          <Badge tone="indigo" className="mb-4">
            <Sparkles className="size-3" /> Multi-agent software engineering
          </Badge>
          <h1 className="max-w-3xl text-4xl font-semibold tracking-tight text-white">
            Code generation is the body of the bird. <span className="text-indigo-300">Wingman builds the wings.</span>
          </h1>
          <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-slate-400">
            Describe an app in a few sentences. A team of AI agents asks the right questions, writes testable
            requirements, designs it in UML and keeps every artefact traceable and in sync, with you approving each
            step.
          </p>
        </section>

        <div className="grid gap-5 lg:grid-cols-5">
          <Card className="p-5 lg:col-span-3">
            <h2 className="text-sm font-semibold text-slate-100">Start a new project</h2>
            <p className="mt-1 text-sm text-slate-400">A vague idea is fine: the Requirements Analyst will ask about it.</p>

            <div className="mt-4 flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <button
                  key={example.label}
                  onClick={() => {
                    setName(example.name);
                    setDescription(example.description);
                  }}
                  className="rounded-full bg-white/[0.04] px-3 py-1 text-xs text-slate-300 ring-1 ring-white/10 transition hover:bg-white/[0.08] hover:text-white"
                >
                  {example.label}
                </button>
              ))}
            </div>

            <label className="mt-4 block text-xs font-medium text-slate-400">Project name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. TaskFlow"
              className="mt-1.5 h-10 w-full rounded-lg bg-black/30 px-3 text-sm text-slate-100 ring-1 ring-inset ring-white/10 outline-none placeholder:text-slate-600 focus:ring-indigo-400/60"
            />
            <label className="mt-3 block text-xs font-medium text-slate-400">What should it do?</label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={5}
              placeholder="Describe the app in your own words…"
              className="mt-1.5 w-full resize-none rounded-lg bg-black/30 px-3 py-2.5 text-sm leading-relaxed text-slate-100 ring-1 ring-inset ring-white/10 outline-none placeholder:text-slate-600 focus:ring-indigo-400/60"
            />
            {error && <p className="mt-2 text-sm text-rose-300">{error}</p>}
            <div className="mt-4 flex items-center justify-between">
              <span className="text-xs text-slate-500">{description.trim().length < 10 && "At least a sentence, please."}</span>
              <Button variant="primary" onClick={create} disabled={!canCreate} loading={creating}>
                Start with the Analyst <ArrowRight className="size-4" />
              </Button>
            </div>
          </Card>

          <SystemStatus health={health} />
        </div>

        <section className="mt-12">
          <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-100">
            <FolderOpen className="size-4 text-slate-500" /> Projects
          </h2>
          {projects === null ? (
            <p className="text-sm text-slate-500">Loading…</p>
          ) : projects.length === 0 ? (
            <p className="text-sm text-slate-500">No projects yet. Start one above.</p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {projects.map((project) => (
                <ProjectCard key={project.id} project={project} onOpen={() => navigate(project.id)} />
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

function ProjectCard({ project, onOpen }: { project: ProjectMeta; onOpen: () => void }) {
  return (
    <button onClick={onOpen} className="group text-left">
      <Card className="h-full p-4 transition group-hover:bg-white/[0.045] group-hover:ring-white/15">
        <div className="flex items-start justify-between gap-3">
          <h3 className="font-semibold text-slate-100">{project.name}</h3>
          <span className="shrink-0 text-xs text-slate-500">{timeAgo(project.created_at)}</span>
        </div>
        <p className="mt-1.5 line-clamp-2 text-sm text-slate-400">{project.description}</p>
        <div className="mt-4 flex items-center gap-1">
          {PHASES.map((phase) => (
            <span
              key={phase.id}
              title={`${phase.label}: ${project.phases[phase.id as PhaseId].status}`}
              className={cn("h-1.5 flex-1 rounded-full", STATUS_DOT[project.phases[phase.id as PhaseId].status].replace("pulse-dot", ""))}
            />
          ))}
        </div>
        <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
          <span>{project.cost.calls} LLM calls</span>
          <span>{formatCost(project.cost.usd)}</span>
        </div>
      </Card>
    </button>
  );
}

const PROVIDER_LABELS: Record<string, string> = {
  gemini: "Gemini (Google)",
  anthropic: "Claude (Anthropic)",
  openrouter: "OpenRouter",
  ollama: "Ollama (local)",
};

/** Providers come from the backend, so the panel always matches config/models.toml and the installed adapters. */
function SystemStatus({ health }: { health: Health | null }) {
  const providers = health?.providers ?? {};
  const agentChains = Object.values(health?.agents ?? {});
  const usedBy = (name: string) => agentChains.filter((chain) => chain.some((spec) => spec.split(":")[0] === name)).length;
  const names = Object.keys(providers)
    .filter((name) => name !== "mock")
    .sort((a, b) => usedBy(b) - usedBy(a) || a.localeCompare(b));
  const usedProviders = names.filter((name) => usedBy(name) > 0);
  const anyUsedReady = usedProviders.some((name) => providers[name]?.ok);

  return (
    <Card className="p-5 lg:col-span-2">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
        <Boxes className="size-4 text-slate-500" /> System status
      </h2>
      {!health ? (
        <p className="mt-3 text-sm text-rose-300">Backend not reachable. Start it with .\start.ps1 (Windows) or ./start.sh</p>
      ) : (
        <ul className="mt-3 space-y-2.5 text-sm">
          {health.mock && (
            <li className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-200 ring-1 ring-amber-400/20">
              Mock mode: agents answer with canned demo data (WINGMAN_LLM=mock).
            </li>
          )}
          {names.map((name) => {
            const n = usedBy(name);
            const use = n ? `used by ${n} of ${agentChains.length} agents` : "configured but not used by any agent";
            return (
              <StatusRow
                key={name}
                ok={!!providers[name]?.ok}
                label={PROVIDER_LABELS[name] ?? name}
                detail={`${providers[name]?.detail ?? ""} · ${use}`}
              />
            );
          })}
          <StatusRow
            ok={health.plantuml.local}
            label="PlantUML renderer"
            detail={
              health.plantuml.local
                ? "local server running"
                : health.plantuml.public_fallback
                  ? "local server down; using plantuml.com"
                  : "local server down"
            }
          />
          {!anyUsedReady && !health.mock && (
            <li className="pt-1 text-xs leading-relaxed text-slate-400">
              No provider used by the agents is ready. Add its key to{" "}
              <code className="font-mono text-slate-300">.env</code> in the project root (for Gemini:{" "}
              <code className="font-mono text-slate-300">GEMINI_API_KEY</code>) and restart, or run with{" "}
              <code className="font-mono text-slate-300">WINGMAN_LLM=mock</code> to try the workflow.
            </li>
          )}
        </ul>
      )}
    </Card>
  );
}

function StatusRow({ ok, label, detail }: { ok: boolean; label: string; detail: string }) {
  return (
    <li className="flex items-start gap-2.5">
      {ok ? (
        <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-400" />
      ) : (
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-slate-600" />
      )}
      <div className="min-w-0">
        <div className={ok ? "text-slate-200" : "text-slate-400"}>{label}</div>
        <div className="truncate text-xs text-slate-500">{detail}</div>
      </div>
    </li>
  );
}
