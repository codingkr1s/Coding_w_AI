import { AlertTriangle, Bot, Check, CircleCheckBig, Code, FileCode2, Hammer, ListChecks, Loader2, Pencil, Save, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { api } from "../lib/api";
import { useRemote } from "../lib/useRemote";
import { generationState, provenance, type GenerationState } from "../lib/presentation";
import type { Activity } from "../lib/useProject";
import type { CodeResponse, Deviation } from "../lib/types";
import { CodeBlock } from "./CodeBlock";
import { Drawer } from "./Drawer";
import { GateDialog } from "./GateDialog";
import { codeNextStep, codeUpdateText } from "../lib/alignment";
import { CodeUpdateBanner } from "./CodeUpdateBanner";
import { RegenerateDialog } from "./RegenerateDialog";
import { ViewHeader, Banner } from "./ViewHeader";
import { Button, Card, cn, EmptyState, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

export function CodeView({ state, actions, selected, onSelect, goto, setAssistFocus }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.code;
  const designApproved = state.meta!.phases.design.status === "approved";
  const codeVersion = state.meta!.versions.code ?? 0;
  // Reloaded when the code version changes, so a finished generation never shows the state from before it.
  const { data, error, reload } = useRemote(() => api.code(projectId), state.tick, codeVersion);
  const [path, setPath] = useState<string | null>(() => {
    try {
      const wanted = sessionStorage.getItem("wingman-open-file"); // set by links from Verification / Blueprint
      if (wanted) sessionStorage.removeItem("wingman-open-file");
      return wanted;
    } catch {
      return null;
    }
  });
  const [content, setContent] = useState("");
  const [draft, setDraft] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [gate, setGate] = useState(false);
  const [issuesOpen, setIssuesOpen] = useState(false);
  const simulated = useMemo(() => provenance(state.calls, "developer.") === "mock", [state.calls]);

  const files = data?.files ?? [];
  const current = files.find((f) => f.path === path) ?? null;
  // The open file is what "this file" means in the assistant (cleared when the page closes).
  useEffect(() => {
    setAssistFocus?.(current ? { file: current.path } : {});
    return () => setAssistFocus?.({});
  }, [current?.path]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    // Open the most substantial source file (most design elements), never an empty package marker.
    if (!path && files.length) {
      const sources = files.filter((f) => f.kind === "source" && !f.path.endsWith("__init__.py"));
      const best = [...sources].sort((a, b) => b.elements.length - a.elements.length)[0];
      setPath(best?.path ?? files[0].path);
    }
  }, [files, path]);

  // Switching files discards an open draft; background events (tick) must never do that.
  useEffect(() => {
    setDraft(null);
  }, [projectId, path]);

  useEffect(() => {
    if (!path || draft !== null) return;
    setFileError(null);
    api
      .codeFile(projectId, path)
      .then((r) => setContent(r.content))
      .catch((e: Error) => setFileError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, path, state.tick]);


  const manifest = data?.manifest;
  const blocking = manifest?.deviations.filter((d) => d.severity === "error") ?? [];
  const edited = files.filter((f) => f.edited);
  const generation = generationState({
    id: "code", phase, busy: state.busy, jobPhase: state.meta!.job?.phase, busyLabel: state.busyLabel || state.meta!.job?.label,
    jobLabel: /generating code/i, hasResult: !!manifest, prerequisiteMet: designApproved, noun: "application",
  });
  const jobOp = state.meta!.job?.op;
  const steps = jobOp ? state.trail.filter((a) => a.op === jobOp) : [];
  const [starting, setStarting] = useState(false);
  const [regen, setRegen] = useState(false);
  const nextStep = codeNextStep(state.alignment, { tests: state.meta!.phases.tests.status, deploy: state.meta!.phases.deploy.status });
  const generate = async (overwrite?: boolean, replaceRepaired = false) => {
    setStarting(true);
    try {
      await (overwrite === undefined ? api.generateCode(projectId) : api.generateCode(projectId, overwrite, undefined, replaceRepaired));
    } catch (e) {
      setFileError((e as Error).message);
    } finally {
      setStarting(false);
    }
  };

  // The project already has code of a version this screen has not loaded yet (first render, reload, a generation
  // that just finished): show loading rather than "Ready to generate".
  if (codeVersion > 0 && (data?.version ?? 0) !== codeVersion && !error && generation.stage !== "running") {
    // The page heading exists from the first render, so focus moves to it after navigation (and screen readers
    // announce the page) while the files load.
    return (
      <div className="mx-auto max-w-[1280px] px-6 py-6" aria-busy="true">
        <ViewHeader code="P4" title="Code" subtitle="Loading the generated files…" status={phase.status} />
        <div className="grid h-40 place-items-center">
          <Loader2 className="size-5 animate-spin text-slate-500" aria-label="Loading the code" />
        </div>
      </div>
    );
  }

  if (!manifest) {
    return (
      <div className="mx-auto max-w-[1280px] px-6 py-6">
        <ViewHeader code="P4" title="Code" subtitle="The Developer implements the approved design, layer by layer." status={phase.status} />
        {generation.stage === "running" ? (
          <GenerationProgress state={generation} steps={steps} current={state.activity} />
        ) : (
          <EmptyState
            icon={generation.stage === "failed" || generation.stage === "interrupted" ? <AlertTriangle className="size-5" /> : <Code className="size-5" />}
            title={generation.title}>
            {(generation.stage === "failed" || generation.stage === "interrupted") && state.meta!.last_failure?.phase === "code"
              ? state.meta!.last_failure.recovery
              : generation.stage === "blocked"
              ? "Code is generated from the approved design, never from the original idea."
              : generation.stage === "ready"
                ? "Classes, methods and signatures follow the class diagram exactly; every file records which design elements and requirements it implements."
                : generation.detail}
            {generation.stage !== "blocked" && (
              <div className="mt-4">
                <Button variant="primary" disabled={state.busy || starting} loading={starting} onClick={() => void generate()}>
                  <Hammer className="size-4" /> {generation.stage === "ready" ? "Generate code" : "Generate again"}
                </Button>
                {state.busy && <p className="mt-2 text-xs text-slate-500">Another step is running; you can start when it is done.</p>}
              </div>
            )}
          </EmptyState>
        )}
        {(error || fileError) && <p className="mt-3 text-sm text-rose-300">{error ?? fileError}</p>}
      </div>
    );
  }

  const save = async () => {
    if (draft === null || !path) return;
    try {
      await api.saveCodeFile(projectId, path, draft);
      setContent(draft);
      setDraft(null);
      await reload();
    } catch (e) {
      setFileError((e as Error).message);
    }
  };

  const sourceFiles = files.filter((f) => f.kind === "source");
  const otherFiles = files.filter((f) => f.kind !== "source");
  const warnings = manifest.deviations.filter((d) => d.severity === "warning");
  const notes = manifest.deviations.filter((d) => d.severity === "info");
  const issuesOf = (filePath: string) => manifest.deviations.filter((d) => d.severity !== "info" && fileForElement(d.element) === filePath);
  const fileForElement = (element: string) => {
    const cls = element.replace(/^class:/, "").split(".")[0];
    return manifest.module_map[cls] ?? "";
  };
  const reviewing = phase.status !== "approved";

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P4"
        title="Code"
        subtitle="Generated from the approved design, never from the original idea. Every file records which design elements it implements."
        status={phase.status}
        version={data?.version}
        actions={
          <>
            {blocking.length > 0 ? (
              <>
                <Button variant="ghost" disabled={state.busy} onClick={() => setRegen(true)}>
                  <Hammer className="size-4" aria-hidden /> Regenerate…
                </Button>
                {reviewing && (
                  <Button variant="ghost" disabled={state.busy || phase.status === "stale"} onClick={() => setGate(true)}>
                    Approve with override…
                  </Button>
                )}
                <Button variant="primary" onClick={() => setIssuesOpen(true)}>
                  <ListChecks className="size-4" aria-hidden /> Review {blocking.length} issue{blocking.length === 1 ? "" : "s"}
                </Button>
              </>
            ) : (
              <>
                <Button variant={reviewing && state.alignment?.code_state !== "update_pending" ? "secondary" : "ghost"} disabled={state.busy} onClick={() => setRegen(true)}>
                  <Hammer className="size-4" aria-hidden /> Regenerate…
                </Button>
                {reviewing && (
                  <Button variant="primary" disabled={state.busy || phase.status === "stale"} onClick={() => setGate(true)}>
                    <CircleCheckBig className="size-4" aria-hidden /> Approve code
                  </Button>
                )}
              </>
            )}
          </>
        }
      />

      {generation.stage === "running" && <GenerationProgress state={{ ...generation, title: "Regenerating the application" }} steps={steps} current={state.activity} compact />}
      {(generation.stage === "failed" || generation.stage === "interrupted") && (
        <Banner tone="rose" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />}>
          <b>{generation.title}.</b> {generation.detail} The files below are the last saved version.
        </Banner>
      )}
      {simulated && (
        <Banner tone="amber" icon={<Bot className="mt-0.5 size-4 shrink-0" aria-hidden />}>
          <b>Simulated code.</b> The mock provider answers with a predefined reference application. It may not implement this
          project's idea or architecture, so differences from the design are expected here and say nothing about a real model.
        </Banner>
      )}
      <CodeUpdateBanner alignment={state.alignment} projectId={projectId} busy={state.busy} goto={goto} />
      {!codeUpdateText(state.alignment) && nextStep && (
        <Banner tone="amber" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />}>
          <div className="font-medium">{nextStep.title}</div>
          <p className="mt-0.5 text-slate-300">{nextStep.detail}</p>
          <Button size="sm" variant="primary" className="mt-2" onClick={() => goto(nextStep.view)}>{nextStep.action}</Button>
        </Banner>
      )}
      {manifest.smoke && manifest.smoke.status !== "passed" && manifest.smoke.code_version === codeVersion && (
        <Banner tone={manifest.smoke.status === "failed" ? "rose" : "sky"} icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />}>
          <b>{manifest.smoke.status === "failed" ? "The application does not start." : "Start check not conclusive."}</b> {manifest.smoke.detail}
          {manifest.smoke.status === "failed" && " Approval is blocked until it starts; the Tester or a code change can fix it."}
        </Banner>
      )}
      {regen && (
        <RegenerateDialog projectId={projectId} goto={goto} onCancel={() => setRegen(false)}
          onConfirm={(replaceRepaired) => { setRegen(false); void generate(false, replaceRepaired); }} />
      )}
      {manifest.conflicts.length > 0 && (
        <Banner tone="amber" icon={<AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />}>
          Not overwritten because you edited them: <span className="font-mono">{manifest.conflicts.join(", ")}</span>.
        </Banner>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-lg bg-[var(--surface)] px-4 py-3 text-sm shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
        <span className="text-slate-300"><b className="text-slate-100">{sourceFiles.length}</b> source files · {files.filter((f) => f.kind === "test").length} test files · from design v{manifest.design_version}</span>
        <span className="flex min-w-0 items-center gap-2" role="status">
          {blocking.length > 0 ? (
            <>
              <AlertTriangle className="size-4 shrink-0 tone-danger" aria-hidden />
              <span className="text-slate-200"><b>{blocking.length} blocking</b>{warnings.length ? `, ${warnings.length} warning${warnings.length === 1 ? "" : "s"}` : ""}: the code does not match the approved design.</span>
            </>
          ) : warnings.length > 0 ? (
            <>
              <AlertTriangle className="size-4 shrink-0 tone-warning" aria-hidden />
              <span className="text-slate-300">{warnings.length} warning{warnings.length === 1 ? "" : "s"}, nothing blocking.</span>
            </>
          ) : (
            <>
              <CircleCheckBig className="size-4 shrink-0 tone-success" aria-hidden />
              <span className="text-slate-300">Matches the approved design (structure: classes, methods, signatures).</span>
            </>
          )}
          {(blocking.length > 0 || warnings.length > 0 || notes.length > 0) && (
            <button className="shrink-0 text-xs font-medium text-[var(--accent)] hover:underline" onClick={() => setIssuesOpen(true)}>
              {blocking.length ? "Details" : `Show all ${blocking.length + warnings.length + notes.length}`}
            </button>
          )}
        </span>
        {edited.length > 0 && <span className="text-xs tone-warning">{edited.length} file{edited.length === 1 ? "" : "s"} edited by hand</span>}
      </div>

      <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
        <Card className="max-h-[72vh] overflow-y-auto p-2">
          <nav aria-label="Files">
            <FileGroup title="Source" files={sourceFiles} path={path} onPick={setPath} issuesOf={issuesOf} open />
            <FileGroup title="Tests, configuration and deployment" files={otherFiles} path={path} onPick={setPath} issuesOf={issuesOf} />
          </nav>
        </Card>

        <div className="min-w-0">
          {current && (
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm text-slate-100">{current.path}</span>
              <span className="text-xs text-slate-500">{current.origin === "developer" ? "written by the Developer agent" : current.origin === "tester" ? "written by the Tester agent" : current.origin === "devops" ? "written by the DevOps agent" : current.origin === "maintainer" ? "updated by a change" : current.origin} · generation {current.generation}</span>
              {issuesOf(current.path).length > 0 && (
                <button className="text-xs font-medium tone-danger hover:underline" onClick={() => setIssuesOpen(true)}>
                  {issuesOf(current.path).length} issue{issuesOf(current.path).length === 1 ? "" : "s"} in this file
                </button>
              )}
              <div className="ml-auto flex gap-2">
                {draft === null ? (
                  <Button size="sm" variant="ghost" onClick={() => setDraft(content)} disabled={state.busy}>
                    <Pencil className="size-3.5" aria-hidden /> Edit
                  </Button>
                ) : (
                  <>
                    <Button size="sm" variant="primary" onClick={save}><Save className="size-3.5" aria-hidden /> Save</Button>
                    <Button size="sm" variant="ghost" onClick={() => setDraft(null)}><X className="size-3.5" aria-hidden /> Cancel</Button>
                  </>
                )}
              </div>
            </div>
          )}
          {current && current.elements.length > 0 && (
            <div className="mb-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
              <span>Implements</span>
              {current.elements.map((e) => <RefChip key={e} id={e} onSelect={onSelect} active={selected === e} />)}
            </div>
          )}
          {current?.edited && draft === null && (
            <p className="mb-2 text-xs tone-warning">Edited after generation. The difference to the design is tracked; reconcile it in Changes.</p>
          )}
          {fileError && <p className="mb-2 text-sm tone-danger">{fileError}</p>}
          {draft === null ? (
            <CodeBlock code={content} path={path ?? undefined} className="max-h-[66vh]" />
          ) : (
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              spellCheck={false}
              aria-label={`Edit ${path}`}
              className="h-[66vh] w-full resize-none rounded-xl bg-[var(--code-bg)] p-4 font-mono text-[12.5px] leading-[1.6] text-slate-200 ring-1 ring-[var(--accent)]/40 focus:outline-none"
            />
          )}
        </div>
      </div>

      {issuesOpen && (
        <IssueDrawer deviations={manifest.deviations} fileForElement={fileForElement} onClose={() => setIssuesOpen(false)} simulated={simulated}
          onOpenFile={(p) => { setPath(p); setIssuesOpen(false); }} onSelect={(ref) => { setIssuesOpen(false); onSelect(ref); }}
          onTrackedChange={async () => {
            const plan = await api.createChange(projectId, "code", "Resolve the differences between the code and the approved design.");
            try { sessionStorage.setItem("wingman-open-change", plan.id); } catch { /* ignore */ }
            goto("changes");
          }} busy={state.busy} />
      )}
      {gate && (
        <GateDialog
          info={{
            title: blocking.length ? `Approve code v${data?.version ?? ""} despite ${blocking.length} blocking issue${blocking.length === 1 ? "" : "s"}?` : `Approve code v${data?.version ?? ""}?`,
            action: "Approve code",
            happens: "The Tester then derives tests from the requirements and runs them against this code in the sandbox.",
            changes: [`${files.length} files from design v${manifest.design_version}`],
            verified: blocking.length ? [] : ["Structure matches the design (AST comparison)"],
            notVerified: ["Behaviour: no tests have run against this version yet", ...(edited.length ? [`${edited.length} file(s) edited by hand`] : [])],
            undo: "Approval can be revisited: editing the code or the design reopens it. Every version stays in the history.",
            blockers: blocking.map((d) => `${d.element}: ${d.message}`),
          }}
          onCancel={() => setGate(false)}
          onConfirm={(reason) => {
            setGate(false);
            void actions.approve("code", reason);
          }}
        />
      )}
    </div>
  );
}

function FileGroup({ title, files, path, onPick, issuesOf, open }: {
  title: string; files: CodeResponse["files"]; path: string | null; onPick: (p: string) => void; issuesOf: (p: string) => unknown[]; open?: boolean;
}) {
  if (!files.length) return null;
  return (
    <details open={open || files.some((f) => f.path === path)} className="mb-1">
      <summary className="cursor-pointer list-none rounded-md px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500 hover:text-slate-300">
        {title} <span className="font-normal">({files.length})</span>
      </summary>
      <ul>
        {files.map((f) => {
          const count = issuesOf(f.path).length;
          return (
            <li key={f.path}>
              <button onClick={() => onPick(f.path)} aria-current={path === f.path ? "true" : undefined}
                className={cn("flex min-h-8 w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px]",
                  path === f.path ? "bg-[var(--accent-soft)] text-slate-100" : "text-slate-300 hover:bg-[var(--surface-2)]")}>
                <FileCode2 className="size-3.5 shrink-0 text-slate-500" aria-hidden />
                <span className="min-w-0 flex-1 truncate" title={f.path}>{f.path.includes("/") ? f.path.split("/").slice(-2).join("/") : f.path}</span>
                {f.edited && <span className="text-[10px] tone-warning">edited</span>}
                {count > 0 && <span className="rounded bg-tone-danger px-1 text-[10px] font-medium tone-danger">{count}<span className="sr-only"> issues</span></span>}
              </button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

const SEVERITY: Record<string, { title: string; tone: string; explain: string }> = {
  error: { title: "Blocking", tone: "danger", explain: "The approved design says something the code does not do. Approval needs a fix or an explicit override." },
  warning: { title: "Warnings", tone: "warning", explain: "Differences that do not block approval, such as extra methods the design does not list." },
  info: { title: "Notes from the Developer", tone: "neutral", explain: "Decisions the Developer agent reported while implementing the design." },
};

function IssueDrawer({ deviations, fileForElement, onClose, onOpenFile, onSelect, onTrackedChange, busy, simulated }: {
  deviations: Deviation[];
  fileForElement: (e: string) => string; onClose: () => void; onOpenFile: (p: string) => void; onSelect: (ref: string) => void;
  onTrackedChange: () => void; busy: boolean; simulated: boolean;
}) {
  const groups = (["error", "warning", "info"] as const).map((s) => ({ s, items: deviations.filter((d) => d.severity === s) })).filter((g) => g.items.length);
  return (
    <Drawer title="Code issues" description="Differences between the generated code and the approved design, grouped by how much they matter." onClose={onClose}
      footer={deviations.some((d) => d.severity !== "info") ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" disabled={busy} onClick={onTrackedChange}>Resolve as a tracked change</Button>
          <span className="text-xs text-slate-500">Choose which side wins (code or design), review the diff, and the tests verify the result.</span>
        </div>
      ) : undefined}>
      {simulated && <p className="mb-4 rounded-md bg-tone-warning p-2.5 text-xs tone-warning">Simulated code: these differences come from the mock provider's fixed reference code, not from a real model.</p>}
      {groups.map(({ s, items }) => (
        <section key={s} className="mb-5">
          <h3 className={cn("text-sm font-semibold", `tone-${SEVERITY[s].tone}`)}>{SEVERITY[s].title} ({items.length})</h3>
          <p className="mb-2 text-xs text-slate-500">{SEVERITY[s].explain}</p>
          <ul className="space-y-2">
            {items.map((d, i) => {
              const file = fileForElement(d.element);
              const cls = d.element.startsWith("class:") ? d.element : `class:${d.element.split(".")[0]}`;
              return (
                <li key={i} className="rounded-lg bg-[var(--surface-2)] p-3 text-sm">
                  <div className="font-mono text-xs text-slate-400">{d.element}</div>
                  <p className="mt-1 text-slate-200">{d.message}</p>
                  <div className="mt-2 flex flex-wrap gap-3 text-xs">
                    {file && <button className="font-medium text-[var(--accent)] hover:underline" onClick={() => onOpenFile(file)}>Open {file.split("/").pop()}</button>}
                    {!["files", "dependencies"].includes(d.element) && <button className="font-medium text-[var(--accent)] hover:underline" onClick={() => onSelect(cls)}>Show in the design trace</button>}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </Drawer>
  );
}

/**
 * What the Developer is doing right now, from the activity events of the running job (also after a reload: they are
 * stored). Only facts: the current step, the steps already reported, what comes next. No invented percentages.
 */
function GenerationProgress({ state, steps, current, compact = false }: { state: GenerationState; steps: Activity[]; current: Activity | null; compact?: boolean }) {
  const done = steps.filter((s) => /^wrote /i.test(s.text));
  const now = current?.text ?? steps.at(-1)?.text ?? "Preparing the layers from the design";
  return (
    <section aria-labelledby="generation-title" className={cn("rounded-xl bg-[var(--surface)] shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]", compact ? "mb-4 p-4" : "mx-auto mt-6 max-w-2xl p-6")}>
      <div className="flex items-center gap-3">
        <Loader2 className="size-5 shrink-0 animate-spin text-[var(--accent)]" aria-hidden />
        <div className="min-w-0">
          <h2 id="generation-title" className="text-base font-semibold text-slate-100">{state.title}</h2>
          <p role="status" className="truncate text-sm text-slate-400"><span className="text-slate-300">Developer:</span> {now}</p>
        </div>
      </div>
      {done.length > 0 && (
        <ul className="mt-4 space-y-1 text-sm" aria-label="Completed steps">
          {done.map((s, i) => (
            <li key={i} className="flex items-center gap-2 text-slate-400"><Check className="size-3.5 shrink-0 tone-success" aria-hidden /> <span className="truncate font-mono text-xs">{s.text.replace(/^Wrote /, "")}</span></li>
          ))}
        </ul>
      )}
      {!compact && (
        <p className="mt-4 border-t border-[var(--line)] pt-3 text-xs leading-relaxed text-slate-500">
          Next: when every layer is written, Wingman compares the code with the design (no AI) and the files appear here for your review. {state.detail}
        </p>
      )}
    </section>
  );
}
