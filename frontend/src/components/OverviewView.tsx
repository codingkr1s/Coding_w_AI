import { AlertTriangle, ArrowRight, Bot, Box, ClipboardList, Code, FlaskConical, GitCompareArrows, Loader2, Rocket, Shapes, ShieldCheck, Waypoints } from "lucide-react";
import { useMemo, useState } from "react";

import { api } from "../lib/api";
import { DISPLAY, PHASES, provenance, type NextAction } from "../lib/presentation";
import { usePresentation } from "../lib/presentationContext";
import { headline } from "../lib/verdict";
import { useRemote } from "../lib/useRemote";
import { StatusBadge, StatusMark } from "./StatusBadge";
import { Button, Card, cn } from "./ui";
import type { ViewProps } from "./Workspace";

/** The project's landing page: what it is, how far it got, the one thing to do next, and where everything lives. */
export function OverviewView({ state, goto }: ViewProps) {
  const ctx = usePresentation()!;
  const meta = state.meta!;
  const [expanded, setExpanded] = useState(false);
  const hasCode = (meta.versions.code ?? 0) > 0;
  const code = useRemote(() => (hasCode ? api.code(meta.id) : Promise.resolve(null)), state.tick, hasCode).data;
  const verification = useRemote(() => (hasCode ? api.verification(meta.id) : Promise.resolve(null)), state.tick, hasCode).data;
  const origin = useMemo(() => provenance(state.calls, ["analyst.", "architect.", "developer.", "tester."]), [state.calls]);
  const blocking = code?.manifest?.deviations.filter((d) => d.severity === "error").length ?? 0;
  const reqs = state.requirements?.document?.requirements ?? [];
  const model = state.design?.model;

  const attention = [
    ...PHASES.filter((p) => ["failed", "blocked", "out_of_date"].includes(ctx.statuses[p.id])).map((p) => ({
      key: p.id, text: `${p.label}: ${DISPLAY[ctx.statuses[p.id]].label.toLowerCase()}`, detail: meta.phases[p.id].note, view: p.view, tone: "danger" as const,
    })),
    ...(blocking ? [{ key: "blocking", text: `${blocking} blocking issue${blocking === 1 ? "" : "s"} in the generated code`, detail: "The code does not match the approved architecture.", view: "code", tone: "warning" as const }] : []),
    ...(verification?.risks ?? []).slice(0, 2).map((r, i) => ({ key: `risk${i}`, text: r, detail: "", view: "verify", tone: "warning" as const })),
  ];

  return (
    <div className="mx-auto max-w-5xl px-6 py-7">
      <header className="mb-6">
        <h1 tabIndex={-1} className="text-2xl font-semibold tracking-tight text-white outline-none">{meta.name}</h1>
        <p className={cn("mt-1.5 max-w-3xl text-[15px] leading-relaxed text-slate-400", !expanded && "line-clamp-2")}>{meta.description}</p>
        {meta.description.length > 180 && (
          <button className="mt-1 text-xs text-slate-500 underline-offset-2 hover:underline" onClick={() => setExpanded(!expanded)} aria-expanded={expanded}>
            {expanded ? "Show less" : "Show the full idea"}
          </button>
        )}
        <OriginNote origin={origin} />
      </header>

      <NextActionCard next={ctx.next} onGo={() => goto(ctx.next.view)} />

      <section aria-labelledby="progress" className="mt-6">
        <h2 id="progress" className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">Development progress</h2>
        <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
          {PHASES.map((p) => (
            <li key={p.id}>
              <button onClick={() => goto(p.view)} aria-label={`${p.code} ${p.label}: ${DISPLAY[ctx.statuses[p.id]].label}`}
                className={cn("flex h-full w-full flex-col gap-1.5 rounded-lg p-2.5 text-left ring-1 ring-inset transition-colors hover:bg-[var(--surface-2)]",
                  ctx.next.phase === p.id ? "ring-[var(--accent)]/40 bg-[var(--accent-soft)]" : "ring-[var(--line)]")}>
                <span className="flex items-center gap-1.5">
                  <StatusMark status={ctx.statuses[p.id]} />
                  <span className="font-mono text-[10px] text-slate-500">{p.code}</span>
                </span>
                <span className="text-sm font-medium text-slate-200">{p.label}</span>
                <span className="text-[11px] leading-tight text-slate-500">{DISPLAY[ctx.statuses[p.id]].label}</span>
              </button>
            </li>
          ))}
        </ol>
      </section>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">Needs attention</h2>
          {attention.length === 0 ? (
            <p className="text-sm text-slate-400">Nothing is failing, out of date or blocking right now.</p>
          ) : (
            <ul className="space-y-2">
              {attention.map((a) => (
                <li key={a.key}>
                  <button onClick={() => goto(a.view)} className="flex w-full items-start gap-2 rounded-md p-1.5 text-left text-sm hover:bg-[var(--surface-2)]">
                    <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", a.tone === "danger" ? "tone-danger" : "tone-warning")} aria-hidden />
                    <span className="min-w-0">
                      <span className="text-slate-200">{a.text}</span>
                      {a.detail && <span className="block truncate text-xs text-slate-500">{a.detail}</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card className="p-5">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">Verification</h2>
          {verification ? (
            <>
              <p className="text-sm leading-relaxed text-slate-200">{headline(verification)}</p>
              <Button size="sm" variant="ghost" className="mt-3 -ml-2" onClick={() => goto("verify")}>
                <ShieldCheck className="size-3.5" aria-hidden /> Open verification
              </Button>
            </>
          ) : (
            <p className="text-sm text-slate-400">Nothing to verify yet: verification starts once code and tests exist.</p>
          )}
        </Card>
      </div>

      <section aria-labelledby="artefacts" className="mt-6">
        <h2 id="artefacts" className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">Artefacts</h2>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          <Artefact icon={ClipboardList} title="Requirements" value={reqs.length ? `${reqs.length} requirements` : "not drafted"} sub={meta.versions.requirements ? `version ${meta.versions.requirements}` : ""} status={ctx.statuses.requirements} onOpen={() => goto("requirements")} />
          <Artefact icon={Shapes} title="Architecture" value={model ? `${model.classes.length} classes · ${state.design?.views.length ?? 0} diagrams` : "not designed"} sub={meta.versions.design ? `version ${meta.versions.design}` : ""} status={ctx.statuses.design} onOpen={() => goto("design")} />
          <Artefact icon={Code} title="Code" value={code?.manifest ? `${code.files.filter((f) => f.kind === "source").length} source files` : "not generated"} sub={blocking ? `${blocking} blocking issue${blocking === 1 ? "" : "s"}` : ""} status={ctx.statuses.code} onOpen={() => goto("code")} />
          <Artefact icon={FlaskConical} title="Tests" value={verification?.tests ? `${verification.tests.counts.passed ?? 0} passed` : "not run"} sub={verification?.tests ? `${(verification.tests.counts.failed ?? 0) + (verification.tests.counts.error ?? 0)} failing` : ""} status={ctx.statuses.tests} onOpen={() => goto("tests")} />
          <Artefact icon={Rocket} title="Deployment" value={verification?.deploy ? (verification.deploy.current ? "validated" : "not validated for this code") : "not prepared"} sub="" status={ctx.statuses.deploy} onOpen={() => goto("deploy")} />
        </div>
      </section>

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        <Shortcut icon={Waypoints} title="Living Blueprint" text="Follow one requirement through the design into code and tests." onOpen={() => goto("blueprint")} />
        <Shortcut icon={GitCompareArrows} title="Changes" text="Describe a change or a bug. Wingman shows its impact before anything is applied." onOpen={() => goto("changes")} />
      </div>
    </div>
  );
}

export function NextActionCard({ next, onGo }: { next: NextAction; onGo: () => void }) {
  return (
    <section aria-label="Next step" className={cn("flex flex-wrap items-center gap-4 rounded-xl p-5 ring-1 ring-inset",
      next.needsYou ? "bg-[var(--accent-soft)] ring-[var(--accent)]/30" : "bg-[var(--surface)] ring-[var(--line)] shadow-[var(--shadow)]")}>
      <span className={cn("grid size-10 shrink-0 place-items-center rounded-lg", next.needsYou ? "bg-[var(--accent)] text-[var(--on-accent)]" : "bg-[var(--surface-2)] text-slate-400")} aria-hidden>
        {next.kind === "working" ? <Loader2 className="size-5 animate-spin" /> : next.kind === "done" ? <Box className="size-5" /> : <ArrowRight className="size-5" />}
      </span>
      <div className="min-w-0 flex-1" role="status">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{next.needsYou ? "Your next step" : next.kind === "working" ? "In progress" : "Status"}</div>
        <div className="text-base font-semibold text-slate-100">{next.title}</div>
        <div className="text-sm text-slate-400">{next.detail}</div>
      </div>
      {next.cta && (
        <Button variant={next.needsYou ? "primary" : "secondary"} onClick={onGo}>
          {next.cta} <ArrowRight className="size-4" aria-hidden />
        </Button>
      )}
    </section>
  );
}

function OriginNote({ origin }: { origin: ReturnType<typeof provenance> }) {
  if (origin === "none") return null;
  const text = origin === "real" ? "Artefacts were produced by a real AI model." : origin === "mock"
    ? "Simulated run: the mock provider answers with predefined artefacts that may not match this idea."
    : "Mixed run: some artefacts come from the mock provider, others from a real model.";
  return (
    <p className={cn("mt-3 inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs", origin === "real" ? "bg-tone-neutral text-slate-400" : "bg-tone-warning tone-warning")}>
      <Bot className="size-3.5" aria-hidden /> {text}
    </p>
  );
}

function Artefact({ icon: Icon, title, value, sub, status, onOpen }: { icon: typeof Code; title: string; value: string; sub: string; status: Parameters<typeof StatusBadge>[0]["status"]; onOpen: () => void }) {
  return (
    <button onClick={onOpen} className="flex flex-col gap-1.5 rounded-lg bg-[var(--surface)] p-3 text-left shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)] transition-colors hover:bg-[var(--surface-2)]">
      <span className="flex items-center gap-1.5 text-xs text-slate-500"><Icon className="size-3.5" aria-hidden /> {title}</span>
      <span className="text-sm font-medium text-slate-100">{value}</span>
      {sub && <span className="text-[11px] text-slate-500">{sub}</span>}
      <StatusBadge status={status} className="mt-auto self-start" />
    </button>
  );
}

function Shortcut({ icon: Icon, title, text, onOpen }: { icon: typeof Code; title: string; text: string; onOpen: () => void }) {
  return (
    <button onClick={onOpen} className="flex items-start gap-3 rounded-lg p-4 text-left ring-1 ring-inset ring-[var(--line)] transition-colors hover:bg-[var(--surface-2)]">
      <Icon className="mt-0.5 size-5 shrink-0 text-[var(--accent)]" aria-hidden />
      <span>
        <span className="block text-sm font-medium text-slate-100">{title}</span>
        <span className="block text-sm text-slate-400">{text}</span>
      </span>
    </button>
  );
}
