import { ArrowRight, CircleAlert, CircleCheck, Plus, Server, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { api } from "../lib/api";
import { useFocusTrap } from "../lib/useFocusTrap";
import { approvedCount, PHASE_META } from "../lib/phase";
import { nextAction } from "../lib/presentation";
import type { Health, ProjectMeta } from "../lib/types";
import { Logo } from "./Logo";
import { ProgressSteps } from "./ProgressSteps";
import { ThemeToggle } from "./ThemeToggle";
import { Badge, Button, cn, FIELD, formatCost, timeAgo } from "./ui";

const EXAMPLES = [
  { label: "Task manager", name: "TaskFlow", description: "A command-line task manager for one person. I can add tasks with an optional due date, list open tasks, mark tasks as done and delete them. Empty titles must be rejected." },
  { label: "Library system", name: "Library", description: "A small library system. Members borrow and return books, librarians manage the catalogue, and overdue loans are flagged. Web interface with a database." },
  { label: "E-bike subscriptions", name: "VeloCity", description: "VeloCity rents e-bikes on monthly subscriptions in three Swiss cities. Customers subscribe, pause or cancel, and report damage with photos. An external AI service assesses the damage and a fleet specialist reviews unclear cases. Payments run through an external provider." },
];

const PROVIDER_LABELS: Record<string, string> = { gemini: "Gemini (Google)", anthropic: "Claude (Anthropic)", openrouter: "OpenRouter", ollama: "Ollama (local)" };

export function Home({ health, navigate }: { health: Health | null; navigate: (id: string | null, view?: string) => void }) {
  const [projects, setProjects] = useState<ProjectMeta[] | null>(null);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    api.projects().then(setProjects).catch(() => setProjects([]));
  }, []);

  const withAttention = (projects ?? []).map((meta) => ({ meta, attention: nextAction({ meta, busy: !!meta.job, jobPhase: meta.job?.phase }) }));
  const waiting = withAttention.filter((p) => p.attention.needsYou);

  return (
    <div className="min-h-full bg-[var(--bg)]">
      <header className="sticky top-0 z-30 border-b border-[var(--line)] bg-[var(--bg)]/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-5">
          <Logo />
          <div className="ml-auto flex items-center gap-1.5">
            <SystemStatus health={health} />
            <ThemeToggle />
            <Button variant="primary" size="sm" onClick={() => setCreating(true)}>
              <Plus className="size-3.5" /> New project
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 py-8">
        {projects === null ? (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3" aria-busy="true" aria-label="Loading projects">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-44 animate-pulse rounded-lg bg-[var(--surface-2)]" />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <Onboarding onStart={() => setCreating(true)} />
        ) : (
          <>
            <div className="mb-6 flex items-end justify-between">
              <div>
                <h1 className="text-xl font-semibold tracking-tight text-slate-100">Projects</h1>
                <p className="mt-0.5 text-sm text-slate-400">
                  {projects.length} project{projects.length === 1 ? "" : "s"}
                  {waiting.length > 0 ? ` · ${waiting.length} waiting for you` : " · nothing waiting for you"}
                </p>
              </div>
            </div>

            {waiting.length > 0 && (
              <section aria-labelledby="attention" className="mb-8">
                <h2 id="attention" className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Needs your attention
                </h2>
                <ul className="divide-y divide-[var(--line)] overflow-hidden rounded-lg bg-[var(--surface)] ring-1 ring-inset ring-[var(--line)]">
                  {waiting.map(({ meta, attention }) => (
                    <li key={meta.id}>
                      <button onClick={() => navigate(meta.id, attention.view)} className="group flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-[var(--surface-2)]">
                        <span className={cn("size-2 shrink-0 rounded-full", attention.kind === "fix" ? "bg-rose-500" : attention.kind === "stale" ? "bg-rose-400" : "bg-amber-400")} />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-medium text-slate-100">{meta.name}</span>
                          <span className="block truncate text-xs text-slate-400">{attention.title}</span>
                        </span>
                        <span className="hidden text-xs text-slate-500 sm:block">{PHASE_META.find((p) => p.id === attention.phase)?.label}</span>
                        <ArrowRight className="size-4 text-slate-500 transition-transform group-hover:translate-x-0.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section aria-labelledby="all">
              <h2 id="all" className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                All projects
              </h2>
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {withAttention.map(({ meta, attention }) => (
                  <ProjectCard key={meta.id} meta={meta} next={attention.title} needsYou={attention.needsYou} onOpen={() => navigate(meta.id, "overview")} />
                ))}
              </div>
            </section>
          </>
        )}
      </main>

      {creating && <NewProjectDialog onClose={() => setCreating(false)} onCreated={(id) => navigate(id)} />}
    </div>
  );
}

function ProjectCard({ meta, next, needsYou, onOpen }: { meta: ProjectMeta; next: string; needsYou: boolean; onOpen: () => void }) {
  const done = approvedCount(meta);
  const artefacts = [
    meta.versions.requirements && `Requirements v${meta.versions.requirements}`,
    meta.versions.design && `Design v${meta.versions.design}`,
    meta.versions.code && `Code v${meta.versions.code}`,
    meta.versions.testrun && "Test run",
    meta.versions.deploy && "Deployment",
  ].filter(Boolean) as string[];
  return (
    <button onClick={onOpen} className="group flex flex-col rounded-lg bg-[var(--surface)] p-4 text-left shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)] transition-colors hover:ring-[var(--line-strong)]">
      <div className="flex items-start justify-between gap-3">
        <h3 className="truncate text-[15px] font-semibold text-slate-100">{meta.name}</h3>
        <span className="shrink-0 text-xs text-slate-500">{timeAgo(meta.created_at)}</span>
      </div>
      <p className="mt-1 line-clamp-2 text-sm leading-snug text-slate-400">{meta.description}</p>
      <ProgressSteps meta={meta} className="mt-4" />
      <div className="mt-1.5 flex items-center justify-between text-xs text-slate-500">
        <span>{done} of 7 phases approved</span>
        <span>{meta.cost.calls > 0 ? `${formatCost(meta.cost.usd)} · ${meta.cost.calls} AI calls` : "no AI calls yet"}</span>
      </div>
      <div className={cn("mt-3 flex items-center gap-2 rounded-md px-2.5 py-1.5 text-xs", needsYou ? "bg-amber-500/10 text-amber-200" : "bg-[var(--surface-2)] text-slate-400")}>
        <span className={cn("size-1.5 shrink-0 rounded-full", needsYou ? "bg-amber-500" : "bg-slate-400")} />
        <span className="truncate">{next}</span>
      </div>
      {artefacts.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {artefacts.map((a) => (
            <Badge key={a}>{a}</Badge>
          ))}
        </div>
      )}
    </button>
  );
}

function Onboarding({ onStart }: { onStart: () => void }) {
  return (
    <div className="mx-auto max-w-3xl py-10">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-100">From a rough idea to deployed, traceable software.</h1>
      <p className="mt-3 max-w-2xl text-base leading-relaxed text-slate-400">
        Describe what you want to build. Wingman&apos;s agents ask questions, write requirements, design it in UML, generate code and tests and
        keep every artefact connected. You approve each step.
      </p>
      <Button variant="primary" className="mt-6" onClick={onStart}>
        <Plus className="size-4" /> Start your first project
      </Button>
      <ol className="mt-10 grid gap-3 sm:grid-cols-2">
        {PHASE_META.filter((p) => p.id !== "refinement").map((p) => (
          <li key={p.id} className="flex gap-3 rounded-lg bg-[var(--surface)] p-3.5 ring-1 ring-inset ring-[var(--line)]">
            <span className="font-mono text-xs text-slate-500">{p.code}</span>
            <div>
              <div className="text-sm font-medium text-slate-100">{p.label}</div>
              <div className="text-sm text-slate-400">{p.purpose}</div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function NewProjectDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  // Focus moves into the dialog (the name field), Tab stays inside, Escape closes, focus returns to "New project".
  useFocusTrap(box, true, () => !busy && onClose());

  const long = description.trim().length;
  const ready = long >= 10 && !busy;

  async function create() {
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const meta = await api.createProject(name.trim() || "Untitled project", description.trim());
      onCreated(meta.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-black/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div ref={box} data-focus-trap role="dialog" aria-modal="true" aria-labelledby="np-title" aria-describedby="np-intro"
        className="fade-up w-full max-w-xl rounded-2xl bg-[var(--surface)] shadow-2xl ring-1 ring-[var(--line-strong)]">
        <form onSubmit={(e) => { e.preventDefault(); void create(); }}>
          <div className="flex items-start justify-between gap-4 px-6 pt-6">
            <div>
              <h2 id="np-title" className="text-lg font-semibold text-slate-100">Create a new project</h2>
              <p id="np-intro" className="mt-1 text-sm leading-relaxed text-slate-400">
                Describe your idea in your own words; a rough idea is enough. Wingman's AI analyst reads it first and asks you
                questions where something is unclear, before any requirement is written.
              </p>
            </div>
            <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="-mr-1 rounded-md p-1 text-slate-500 hover:bg-[var(--surface-2)] hover:text-slate-200">
              <X className="size-4" aria-hidden />
            </button>
          </div>

          <div className="space-y-4 px-6 pt-5">
            <div>
              <label className="block text-sm font-medium text-slate-200" htmlFor="np-name">Project name <span className="font-normal text-slate-500">(optional)</span></label>
              <input id="np-name" data-autofocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Library" className={cn(FIELD, "mt-1.5")} maxLength={80} />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-200" htmlFor="np-desc">What should it do?</label>
              <textarea id="np-desc" value={description} onChange={(e) => setDescription(e.target.value)} rows={6} aria-describedby="np-desc-hint"
                placeholder="Who uses it, what can they do, and anything that must (or must not) happen." className={cn(FIELD, "mt-1.5 resize-y")} maxLength={8000} />
              <div id="np-desc-hint" className="mt-1 flex justify-between gap-3 text-xs text-slate-500">
                <span>{long < 10 ? "Write at least one sentence." : "Good. You can refine everything later."}</span>
                <span className="tabular-nums">{long} / 8000</span>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-slate-500">Or start from an example:</span>
              {EXAMPLES.map((e) => (
                <button type="button" key={e.name} onClick={() => { setName(e.name); setDescription(e.description); }} className="rounded-full bg-[var(--surface-2)] px-2.5 py-1 text-xs text-slate-300 ring-1 ring-inset ring-[var(--line)] hover:ring-[var(--line-strong)]">
                  {e.label}
                </button>
              ))}
            </div>
          </div>

          {error && <p role="alert" className="mx-6 mt-4 text-sm tone-danger">{error}</p>}
          <div className="mt-6 flex flex-col-reverse gap-3 rounded-b-2xl border-t border-[var(--line)] bg-[var(--surface-2)]/50 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs leading-snug text-slate-500">Uses the configured AI model. Nothing is approved without you.</p>
            <div className="flex shrink-0 gap-2 max-sm:flex-col-reverse">
              <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
              <Button type="submit" variant="primary" disabled={!ready} loading={busy} className="whitespace-nowrap">
                Create project <ArrowRight className="size-4" aria-hidden />
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

/** One quiet line in the header; details (which provider, which agents) open on click. */
function SystemStatus({ health }: { health: Health | null }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, []);

  const providers = health?.providers ?? {};
  const chains = Object.values(health?.agents ?? {});
  const usedBy = (name: string) => chains.filter((c) => c.some((s) => s.split(":")[0] === name)).length;
  const names = Object.keys(providers).filter((n) => n !== "mock").sort((a, b) => usedBy(b) - usedBy(a) || a.localeCompare(b));
  const used = names.filter((n) => usedBy(n) > 0);
  const ready = !!health && (health.mock || used.some((n) => providers[n]?.ok));
  const label = !health ? "Backend offline" : health.mock ? "Mock mode" : used.length ? `${PROVIDER_LABELS[used[0]] ?? used[0]} ${ready ? "ready" : "not ready"}` : "No provider";

  return (
    <div className="relative" ref={box}>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex h-8 items-center gap-2 rounded-lg px-2.5 text-xs text-slate-300 hover:bg-white/[0.05]">
        <span className={cn("size-1.5 rounded-full", ready ? "bg-emerald-500" : "bg-rose-500")} />
        {label}
      </button>
      {open && (
        <div className="fade-up absolute right-0 top-10 z-40 w-80 rounded-lg bg-[var(--surface)] p-3 text-sm shadow-xl ring-1 ring-[var(--line-strong)]">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <Server className="size-3.5" /> System
          </div>
          {!health ? (
            <p className="text-rose-300">Backend not reachable. Start it with .\start.ps1 (Windows) or ./start.sh</p>
          ) : (
            <ul className="space-y-2">
              {health.mock && <li className="rounded-md bg-amber-500/10 px-2 py-1.5 text-xs text-amber-200">Mock mode: canned demo answers (WINGMAN_LLM=mock).</li>}
              {names.map((n) => (
                <Row key={n} ok={!!providers[n]?.ok} label={PROVIDER_LABELS[n] ?? n} detail={`${providers[n]?.detail ?? ""} · ${usedBy(n) ? `used by ${usedBy(n)} of ${chains.length} agents` : "not used by any agent"}`} />
              ))}
              <Row ok={health.plantuml.local} label="PlantUML renderer" detail={health.plantuml.local ? "local server running" : health.plantuml.public_fallback ? "local server down; using plantuml.com" : "local server down: diagrams cannot render"} />
              {!ready && !health.mock && <li className="pt-1 text-xs text-slate-400">Add the key of a provider used by the agents to <code className="font-mono">.env</code> in the project root (Gemini: <code className="font-mono">GEMINI_API_KEY</code>) and restart.</li>}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function Row({ ok, label, detail }: { ok: boolean; label: string; detail: string }) {
  return (
    <li className="flex items-start gap-2">
      {ok ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-500" /> : <CircleAlert className="mt-0.5 size-4 shrink-0 text-slate-500" />}
      <div className="min-w-0">
        <div className={ok ? "text-slate-100" : "text-slate-400"}>{label}</div>
        <div className="break-words text-xs text-slate-500">{detail}</div>
      </div>
    </li>
  );
}
