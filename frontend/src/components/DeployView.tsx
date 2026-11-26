import { AlertTriangle, ArrowRight, Check, CircleCheckBig, Container, Copy, FileCode2, Hammer, Pencil, Play, Rocket, Stethoscope, Wrench, X } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../lib/api";
import { deployHeadline, lineDiff } from "../lib/deploy";
import { deployPreviewLink, runView } from "../lib/runtime";
import { useRuntimeContext } from "../lib/useRuntime";
import type { DeployDiagnosis, DeployRepair } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { CodeBlock, DiffView } from "./CodeBlock";
import { GateDialog } from "./GateDialog";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, EmptyState, SectionTitle, cn } from "./ui";
import type { ViewProps } from "./Workspace";

const CHECK_TONE = { passed: "emerald", failed: "rose", unavailable: "amber", skipped: "slate" } as const;
const CONFIDENCE_TONE = { confirmed: "emerald", likely: "sky", possible: "amber", unclear: "slate" } as const;

export function DeployView({ state, actions, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.deploy;
  const testsApproved = state.meta!.phases.tests.status === "approved";
  const { data } = useRemote(() => api.deploy(projectId), state.tick);
  const report = data?.report ?? null;
  const [gate, setGate] = useState(false);
  const [repairGate, setRepairGate] = useState<DeployRepair | null>(null);
  const [file, setFile] = useState<string | null>(null);
  const running = state.busy && phase.status === "active";
  const head = deployHeadline(data, running);

  useEffect(() => {
    if (report && file === null && report.files.includes("Dockerfile")) setFile("Dockerfile");
  }, [report, file]);

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P6"
        title="Deployment"
        subtitle="Dockerfile, Compose file and start scripts generated from the design and the code, then checked for real."
        status={phase.status}
        actions={
          <>
            <Button disabled={!testsApproved || state.busy} onClick={() => void actions.call(() => api.generateDeploy(projectId))}>
              <Rocket className="size-4" /> {report ? "Regenerate files" : "Generate deployment files"}
            </Button>
            {report && (
              <Button variant="primary" disabled={state.busy} loading={running} onClick={() => void actions.call(() => api.validateDeploy(projectId))}>
                <Hammer className="size-4" /> {report.validated ? "Build and verify again" : "Build and start container"}
              </Button>
            )}
            {report && phase.status !== "approved" && (
              <Button onClick={() => setGate(true)} disabled={state.busy}>
                <CircleCheckBig className="size-4" /> Approve
              </Button>
            )}
          </>
        }
      />

      {!report && (
        <EmptyState icon={<Container className="size-5" />} title={testsApproved ? "No deployment files yet" : "Approve the tests first"}>
          Deployment files are only generated for tested code.
        </EmptyState>
      )}

      {report && (
        <>
          <Banner tone={head.tone} icon={head.tone === "sky" && head.stage === "verified" ? <Check className="size-4" /> : head.tone === "rose" ? <X className="size-4" /> : <AlertTriangle className="size-4" />}>
            <b data-testid="deploy-outcome">{head.title}</b>
            {head.detail && <span className="text-slate-400"> {head.detail}</span>}
            {head.stage === "verified" && <span className="text-slate-400"> Evidence from a real container run.</span>}
          </Banner>

          {!running && <PreviewLink stage={head.stage} onOpen={() => goto("preview")} />}

          {report.diagnosis && !running && (
            <DiagnosisCard diagnosis={report.diagnosis} busy={state.busy} onRepair={(r) => setRepairGate(r)} />
          )}

          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
            <div className="space-y-5">
              <Card className="p-4">
                <SectionTitle>Checks</SectionTitle>
                <ul className="space-y-2 text-sm">
                  {report.checks.map((c) => (
                    <li key={c.name} className="flex gap-2">
                      <Badge tone={CHECK_TONE[c.status]}>
                        {c.status === "passed" ? <Check className="size-3" /> : c.status === "failed" ? <X className="size-3" /> : null}
                        {c.status}
                      </Badge>
                      <div className="min-w-0">
                        <div className="text-slate-200">{c.name}</div>
                        {c.detail && (
                          <div className={cn("whitespace-pre-wrap break-words font-mono text-[11.5px] text-slate-500", c.status === "failed" && "max-h-40 overflow-auto")} tabIndex={c.status === "failed" ? 0 : undefined}>
                            {c.detail}
                          </div>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
                {report.spec?.kind === "cli" && (
                  <p className="mt-3 text-xs text-slate-500">
                    Command-line application: verified by running <span className="font-mono">{report.spec.smoke_command || "its smoke command"}</span> in fresh
                    containers (no HTTP health endpoint is required).
                  </p>
                )}
              </Card>
              {report.spec && (
                <Card className="p-4">
                  <SectionTitle>Start-up plan</SectionTitle>
                  <dl className="grid grid-cols-[110px_1fr] gap-y-1 text-sm">
                    <dt className="text-slate-500">Type</dt>
                    <dd className="text-slate-200">{report.spec.kind === "cli" ? "Command-line tool" : "Web service"}</dd>
                    <dt className="text-slate-500">Entry point</dt>
                    <dd className="font-mono text-slate-200">{report.spec.entrypoint}</dd>
                    {report.spec.kind !== "cli" && (
                      <>
                        <dt className="text-slate-500">Port / health</dt>
                        <dd className="font-mono text-slate-200">
                          {report.spec.port || "–"} {report.spec.health_path}
                        </dd>
                      </>
                    )}
                    <dt className="text-slate-500">Environment</dt>
                    <dd className="font-mono text-slate-200">{report.spec.env_vars.join(", ") || "none"}</dd>
                    <dt className="text-slate-500">Data volume</dt>
                    <dd className="font-mono text-slate-200">{report.spec.data_dir || "none"}</dd>
                  </dl>
                </Card>
              )}
              <Card className="p-4">
                <SectionTitle>How to run it (outside Wingman)</SectionTitle>
                <p className="mb-2 text-xs text-slate-500">Open the project folder, then its app/ subfolder:</p>
                <pre tabIndex={0} role="region" aria-label="Commands to run the application outside Wingman" className="overflow-auto rounded-lg bg-[var(--surface-2)] p-3 font-mono text-xs text-slate-300">{report.commands.join("\n")}</pre>
              </Card>
              {!!report.repair_history?.length && (
                <Card className="p-4">
                  <SectionTitle>Applied repairs</SectionTitle>
                  <ul className="space-y-1 text-sm text-slate-300">
                    {report.repair_history.map((h) => (
                      <li key={h.ts}>
                        {h.title} <span className="text-xs text-slate-500">({h.files.join(", ")} · {new Date(h.ts * 1000).toLocaleString()})</span>
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </div>
            <DeployFiles projectId={projectId} files={report.files} selected={file} onSelect={setFile} busy={state.busy} />
          </div>
        </>
      )}
      {repairGate && (
        <GateDialog
          info={{
            title: "Apply the deployment repair?",
            action: "Apply repair and verify",
            happens: `${repairGate.title}. Wingman writes the change, rebuilds the image and runs the checks again.`,
            changes: Object.keys(repairGate.files).map((p) => `${p} (deployment file)`),
            verified: [],
            notVerified: [
              repairGate.ai_needed ? "Proposed with AI help" : "No AI call: a deterministic repair of a recognised problem",
              repairGate.tests_rerun ? "The tests must be re-run" : "Only deployment files change: test evidence stays valid",
            ],
            undo: "The previous file content is kept in the repair history and the version history; regenerating the files also replaces it.",
          }}
          onCancel={() => setRepairGate(null)}
          onConfirm={() => {
            const r = repairGate;
            setRepairGate(null);
            void actions.call(() => api.applyDeployRepair(projectId, r.id));
          }}
        />
      )}
      {gate && report && (
        <GateDialog
          info={{
            title: "Approve the deployment?",
            action: "Approve deployment",
            happens: "Maintenance becomes active: changes, bug reports and drift go through the Change Studio from here on.",
            changes: [`${report.files.length} deployment file(s)`],
            verified: report.verified && data?.status?.current !== false ? ["The image was built, the container started and answered"] : [],
            notVerified: report.verified && data?.status?.current !== false ? [] : [head.title],
            undo: "A later code change marks the deployment out of date; validate it again then.",
          }}
          onCancel={() => setGate(false)}
          onConfirm={() => {
            setGate(false);
            void actions.approve("deploy");
          }}
        />
      )}
    </div>
  );
}

function DiagnosisCard({ diagnosis, busy, onRepair }: { diagnosis: DeployDiagnosis; busy: boolean; onRepair: (r: DeployRepair) => void }) {
  const [showEvidence, setShowEvidence] = useState(false);
  const repair = diagnosis.repair;
  return (
    <Card className="mb-5 p-4" >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <Stethoscope className="size-3.5" /> Diagnosis
            <Badge tone={CONFIDENCE_TONE[diagnosis.confidence]}>{diagnosis.confidence}</Badge>
            <span className="font-normal normal-case tracking-normal">no AI call · from the check output and a runtime probe</span>
          </div>
          <h3 className="text-[15px] font-semibold text-slate-100" data-testid="deploy-cause">{diagnosis.title}</h3>
          <p className="mt-1 max-w-3xl text-sm text-slate-300">{diagnosis.explanation}</p>
        </div>
      </div>
      {diagnosis.probe && (
        <dl className="mt-3 grid max-w-3xl grid-cols-[150px_1fr] gap-y-1 text-[13px]">
          <dt className="text-slate-500">Runtime user</dt>
          <dd className="font-mono text-slate-200">{diagnosis.probe.user || "?"}</dd>
          <dt className="text-slate-500">Working directory</dt>
          <dd className="font-mono text-slate-200">{diagnosis.probe.cwd || "?"}</dd>
          {Object.entries(diagnosis.probe.dirs).map(([dir, s]) => (
            <div key={dir} className="contents">
              <dt className="truncate text-slate-500">{dir}</dt>
              <dd className="font-mono text-slate-200">
                {s.writable === "missing" ? "does not exist" : `owner ${s.owner}, `}
                {s.writable !== "missing" && <span className={s.writable === "yes" ? "text-emerald-300" : "text-rose-300"}>{s.writable === "yes" ? "writable" : "not writable"}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <button type="button" className="mt-3 text-xs text-violet-300 hover:underline" onClick={() => setShowEvidence((v) => !v)} aria-expanded={showEvidence}>
        {showEvidence ? "Hide evidence" : "Show evidence (traceback)"}
      </button>
      {showEvidence && (
        <pre className="mt-2 max-h-56 overflow-auto rounded-lg bg-[var(--code-bg)] p-3 font-mono text-[11.5px] text-slate-400 ring-1 ring-white/[0.07]" tabIndex={0}>
          {diagnosis.evidence.join("\n\n")}
        </pre>
      )}
      {repair ? (
        <div className="mt-4 rounded-lg bg-[var(--surface-2)] p-3 ring-1 ring-inset ring-[var(--line)]">
          <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-100">
            <Wrench className="size-4 text-violet-300" /> Proposed repair: {repair.title}
          </div>
          <p className="mb-2 max-w-3xl text-[13px] text-slate-300">{repair.why}</p>
          <ul className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-400">
            <li>Files: {Object.keys(repair.files).join(", ")}</li>
            <li>AI needed: {repair.ai_needed ? "yes" : "no"}</li>
            <li>Tests re-run: {repair.tests_rerun ? "yes" : "no (only deployment files change)"}</li>
            <li>Then: {repair.verification.join(", ")}</li>
          </ul>
          {Object.entries(repair.diffs).map(([p, d]) => (
            <DiffView key={p} diff={d} />
          ))}
          <div className="mt-3">
            <Button variant="primary" disabled={busy} onClick={() => onRepair(repair)}>
              <Wrench className="size-4" /> Review and apply repair
            </Button>
            <span className="ml-3 text-xs text-slate-500">Nothing changes until you confirm.</span>
          </div>
        </div>
      ) : (
        diagnosis.next_step && <p className="mt-3 text-sm text-slate-300"><b className="text-slate-200">Next:</b> {diagnosis.next_step}</p>
      )}
    </Card>
  );
}

function DeployFiles({ projectId, files, selected, onSelect, busy }: { projectId: string; files: string[]; selected: string | null; onSelect: (f: string) => void; busy: boolean }) {
  const [content, setContent] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [review, setReview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!selected) return;
    let alive = true;
    setContent(null);
    setDraft(null);
    setReview(false);
    setError(null);
    api
      .codeFile(projectId, selected)
      .then((r) => alive && setContent(r.content))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [projectId, selected]);

  const save = async () => {
    if (draft === null || !selected) return;
    try {
      await api.saveCodeFile(projectId, selected, draft);
      setContent(draft);
      setDraft(null);
      setReview(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <Card className="min-w-0 p-4">
      <SectionTitle>Deployment files</SectionTitle>
      <div className="mb-3 flex flex-wrap gap-1.5" role="tablist" aria-label="Deployment files">
        {files.map((f) => (
          <button
            key={f}
            type="button"
            role="tab"
            aria-selected={selected === f}
            onClick={() => onSelect(f)}
            className={cn(
              "inline-flex min-h-7 items-center gap-1 rounded-md px-2 font-mono text-xs ring-1 ring-inset transition-colors",
              selected === f ? "bg-violet-500/15 text-violet-200 ring-violet-400/40" : "text-slate-300 ring-[var(--line)] hover:bg-[var(--surface-2)]",
            )}
          >
            <FileCode2 className="size-3.5" /> {f}
          </button>
        ))}
      </div>
      {selected && (
        <>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-xs text-slate-500">app/{selected}</span>
            <div className="flex gap-2">
              {content !== null && draft === null && (
                <>
                  <Button
                    size="sm"
                    onClick={() => {
                      void navigator.clipboard?.writeText(content).then(() => {
                        setCopied(true);
                        setTimeout(() => setCopied(false), 1500);
                      });
                    }}
                  >
                    <Copy className="size-3.5" /> {copied ? "Copied" : "Copy"}
                  </Button>
                  <Button size="sm" disabled={busy} onClick={() => setDraft(content)}>
                    <Pencil className="size-3.5" /> Edit
                  </Button>
                </>
              )}
              {draft !== null && (
                <>
                  <Button size="sm" onClick={() => { setDraft(null); setReview(false); }}>Cancel</Button>
                  {!review ? (
                    <Button size="sm" variant="primary" disabled={draft === content} onClick={() => setReview(true)}>Review change</Button>
                  ) : (
                    <Button size="sm" variant="primary" disabled={busy} onClick={() => void save()}>Save file</Button>
                  )}
                </>
              )}
            </div>
          </div>
          {error && <p className="mb-2 text-sm text-rose-300">{error}</p>}
          {content === null && !error && <p className="text-sm text-slate-500">Loading…</p>}
          {content !== null && draft === null && <CodeBlock code={content} path={selected} className="max-h-[56vh]" />}
          {draft !== null && !review && (
            <textarea
              aria-label={`Edit ${selected}`}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              spellCheck={false}
              className="h-[48vh] w-full rounded-xl bg-[var(--code-bg)] p-3 font-mono text-[12.5px] text-slate-200 ring-1 ring-white/[0.07] focus:outline-none focus:ring-violet-400/50"
            />
          )}
          {draft !== null && review && content !== null && (
            <>
              <p className="mb-2 text-xs text-slate-400">Saving changes only this deployment file. The deployment becomes out of date until it is validated again; test evidence is not affected.</p>
              <DiffView diff={lineDiff(content, draft, selected)} />
            </>
          )}
        </>
      )}
    </Card>
  );
}

/**
 * The way from P6 to Run & Preview. P6 answers "can Wingman build and start this application?"; Run & Preview lets the
 * developer use it. The link is prominent once the deployment is verified; otherwise it explains what to fix first.
 */
function PreviewLink({ stage, onOpen }: { stage: string; onOpen: () => void }) {
  const { status } = useRuntimeContext();
  const link = deployPreviewLink(stage, status);
  const live = runView(status);
  const session = live.view === "running" || live.view === "outdated" || live.view === "launching" ? live.label : null;
  return (
    <Card className="mb-5 flex flex-wrap items-center gap-3 p-4" >
      <Play className={cn("size-4 shrink-0", link.primary ? "text-[var(--accent)]" : "text-slate-500")} aria-hidden />
      <div className="min-w-0 flex-1">
        <h2 className="text-sm font-semibold text-slate-100">Run &amp; Preview</h2>
        <p className={cn("text-sm", link.tone === "rose" ? "text-rose-200" : "text-slate-400")} data-testid="preview-link-text">
          {link.text}
          {session && <span className="text-slate-300"> Preview session: {session}.</span>}
        </p>
      </div>
      <Button variant={link.primary ? "primary" : "secondary"} onClick={onOpen}>
        Open Run &amp; Preview <ArrowRight className="size-4" aria-hidden />
      </Button>
    </Card>
  );
}
