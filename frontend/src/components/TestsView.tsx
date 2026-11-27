import { AlertTriangle, ChevronDown, CircleCheckBig, FlaskConical, History, Info, Loader2, PackageCheck, PenLine, Play, ShieldAlert, Sparkles } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import { CATEGORY, CERTAINTY, diagnosableGroups, sessionActive, groupSummary, lead, locationActions, recoveryFor, SECTION_ORDER, semanticTests, SHARING, STAGE, testingStage, testTemplate, wholeRunAnswered, type Recovery } from "../lib/testing";
import { testingApi } from "../lib/testingApi";
import type { FailureCategory, FailureGroup, PreflightReport, SandboxStatus, TestCase } from "../lib/types";
import { useRemote } from "../lib/useRemote";
import { GateDialog, type GateInfo } from "./GateDialog";
import { CoverageGrid } from "./testing/CoverageGrid";
import { NoFixCard, RepairCard, RepairHistory } from "./testing/RepairCard";
import { RepairSessionPanel } from "./testing/RepairSessionPanel";
import { ResultsBrowser, TestRow } from "./testing/ResultsBrowser";
import { TestDraftDrawer, type Draft } from "./testing/TestDraftDrawer";
import { TestFiles } from "./testing/TestFiles";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip } from "./ui";
import type { ViewProps } from "./Workspace";

type Tab = "results" | "coverage" | "files";
type PendingGate = "approve" | "regenerate" | { recovery: Recovery } | { targeted: string[] };
const GROUPS_SHOWN = 5;

/**
 * P5. What tests exist, what ran, what passed, what failed, what is not verified, and what to do next. The run is read
 * through its failure groups (a missing dependency that breaks 55 tests is one finding, not 55 red rows); every recovery
 * says whether it uses AI, changes files and needs approval. All results are browsable directly; coverage is shown per
 * acceptance criterion; tests can be added by hand or requested from the Tester for selected criteria.
 */
export function TestsView({ state, actions, selected, onSelect, goto }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.tests;
  const codeApproved = state.meta!.phases.code.status === "approved";
  const { data } = useRemote(() => api.tests(projectId), state.tick);
  const inventory = useRemote(() => testingApi.inventory(projectId), state.tick).data;
  const sandbox = useRemote<SandboxStatus>(() => api.sandbox(), state.tick).data;
  const [tab, setTab] = useState<Tab | null>(null);
  const verification = useRemote(() => (tab === "coverage" ? api.verification(projectId) : Promise.resolve(null)), state.tick, tab).data;
  const [gate, setGate] = useState<PendingGate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [applied, setApplied] = useState<string | null>(null);
  const [allGroups, setAllGroups] = useState(false);
  const [category, setCategory] = useState<FailureCategory | "all">("all");

  const report = data?.report ?? null;
  const analysis = data?.analysis ?? null;
  const preflight = data?.preflight ?? null;
  const currency = analysis?.currency ?? null;
  const proposal = data?.proposal && !data.proposal.applied && data.proposal.kind === "test_fix"
    && data.proposal.status !== "rejected" && data.proposal.status !== "superseded" ? data.proposal : null;
  const hasTests = (inventory?.files.length ?? 0) > 0;
  const blocking = preflight?.issues.filter((i) => i.severity === "blocking") ?? [];
  const notRun = blocking.length > 0 && (!report || preflight!.checked_at > (report.started_at ?? 0) + report.duration + 1);
  const stage = testingStage({
    phase: phase.status, busyLabel: state.busy ? state.busyLabel : "", hasTests, report,
    currency, proposalPending: !!proposal && Object.keys(proposal.diffs).length > 0,
  });
  const working = ["generating", "preflight", "running", "diagnosing", "applying", "fixing"].includes(stage);
  const historical = !!report && (stage === "running" || stage === "applying");
  const top = historical ? null : lead(analysis, preflight, !notRun);
  const toDiagnose = analysis ? semanticTests(analysis) : 0;
  const activeTab: Tab = tab ?? (report ? "results" : "files");
  const outcomes = Object.fromEntries((report?.cases ?? []).map((c) => [c.id, c.outcome]));

  const perform = async (r: Recovery) => {
    setError(null);
    try {
      if (r.id === "prepare_environment") await api.prepareEnvironment(projectId);
      else if (r.id === "declare_dependency") await api.declareDependency(projectId, r.distribution!, data!.code_version);
      else if (r.id === "diagnose") await api.diagnose(projectId);
      else if (r.id === "preflight") await api.preflight(projectId);
      else if (r.id === "open_code") {
        try { sessionStorage.setItem("wingman-open-file", r.file ?? ""); } catch { /* ignore */ }
        goto("code");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const start = (r: Recovery) => (r.approval ? setGate({ recovery: r }) : void perform(r));
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  const groups = analysis?.groups ?? [];
  const failing = (report?.cases ?? []).filter((c) => c.outcome === "failed" || c.outcome === "error").length;
  const regenPreview = useRemote(() => (gate === "regenerate" ? api.testsRegeneratePreview(projectId) : Promise.resolve(null)), state.tick, gate === "regenerate").data;
  const filtered = groups.filter((g) => category === "all" || g.category === category);
  const visibleGroups = allGroups ? filtered : filtered.slice(0, GROUPS_SHOWN);
  const diagnosable = diagnosableGroups(analysis);
  // The whole run was already diagnosed for this code version without a proposed file: one group at a time is next.
  const answered = wholeRunAnswered(data?.proposal, diagnosable.map((g) => g.key), data?.code_version);
  const session = data?.repair_session ?? null;
  const sessionRunning = sessionActive(session, state.busy) || session?.status === "awaiting_approval";
  // "Fix failing tests with AI" is the main recovery whenever tests that ran failed (and the run is the current code's)
  const canFix = !!report && !report.ok && diagnosable.length > 0 && !historical && currency?.state !== "stale";

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P5"
        title="Tests"
        subtitle="Derived from the acceptance criteria and run in an isolated sandbox. Wingman groups failures by cause before anything is repaired."
        status={phase.status}
        actions={
          <>
            <Button variant={hasTests && failing > 0 ? "ghost" : "secondary"} disabled={!codeApproved || state.busy} onClick={() => (hasTests ? setGate("regenerate") : void run(() => api.generateTests(projectId)))}>
              <FlaskConical className="size-4" aria-hidden /> {hasTests ? "Regenerate tests…" : "Generate tests"}
            </Button>
            <Button disabled={!hasTests || state.busy} onClick={() => setDraft({ path: "tests/test_added.py", content: "import pytest\n\n\n", baseSha: "", isNew: true })}>
              <PenLine className="size-4" aria-hidden /> Add a test
            </Button>
            <Button variant={blocking.length || !hasTests || canFix ? "secondary" : "primary"} disabled={!hasTests || state.busy || phase.status === "locked"} onClick={() => void run(() => api.runTests(projectId))}>
              <Play className="size-4" aria-hidden /> Run tests
            </Button>
            {canFix && (
              <Button variant="primary" disabled={state.busy} onClick={() => void run(() => api.fixTests(projectId))}
                title="Wingman investigates one failure group at a time, validates every candidate on an isolated copy and asks you to approve only validated improvements.">
                <Sparkles className="size-4" aria-hidden /> Fix failing tests with AI
              </Button>
            )}
            {report?.ok && currency?.valid !== false && phase.status !== "approved" && (
              <Button onClick={() => setGate("approve")} disabled={state.busy}>
                <CircleCheckBig className="size-4" aria-hidden /> Approve
              </Button>
            )}
          </>
        }
      />

      {sandbox && sandbox.runner !== "docker" && (
        <Banner tone={sandbox.available ? "amber" : "rose"} icon={<ShieldAlert className="size-4" aria-hidden />}>
          <b>{sandbox.available ? "UNSANDBOXED local execution" : "No sandbox available"}</b>
          <span className="text-[13px] opacity-90"> — {sandbox.detail}</span>
        </Banner>
      )}

      {/* where the testing workflow stands: one line, derived from the backend */}
      <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl bg-[var(--surface)] px-4 py-2.5 text-sm shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]" data-test-stage={stage}>
        <Badge tone={STAGE[stage].tone}>{working && <Loader2 className="size-3 animate-spin" aria-hidden />} {STAGE[stage].label}</Badge>
        {inventory && hasTests && <span className="text-slate-400">{inventory.files.length} test files · {inventory.total} tests</span>}
        {report && <span className="text-slate-400">· last run on code v{report.code_version}{analysis ? ` · ${analysis.summary.total} tests ran` : ""}{analysis?.summary.collection_errors ? ` · ${analysis.summary.collection_errors} module(s) not collected` : ""} · {report.runner}</span>}
        <span className="text-slate-500">· code v{data?.code_version ?? "?"}</span>
        <NextStep stage={stage} hasProposal={!!proposal && Object.keys(proposal.diffs).length > 0} />
      </div>

      {historical && (
        <Banner tone="sky" icon={<History className="size-4" aria-hidden />}>
          <b>{stage === "applying" ? "Applying the repair, then running the tests again." : "Running the tests now."}</b> The results below are from the
          previous run (code v{report!.code_version}) and are shown as history until this run finishes; they are not the current state.
        </Banner>
      )}
      {!historical && currency?.state === "stale" && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" aria-hidden />}>
          {currency.reason}
        </Banner>
      )}
      {!historical && currency?.state !== "stale" && phase.status === "stale" && report && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" aria-hidden />}>
          {phase.note || "The tests changed since this run."} Run the tests to turn the current tests into evidence.
        </Banner>
      )}
      {!historical && currency?.state === "equivalent" && (
        <Banner tone="sky" icon={<Info className="size-4" aria-hidden />}>
          {currency.reason}
        </Banner>
      )}
      {applied && (
        <Banner tone="sky" icon={<Info className="size-4" aria-hidden />}>
          <span>Saved <span className="font-mono">{applied}</span>. It is not evidence until it runs.</span>{" "}
          <Button size="sm" variant="primary" className="ml-2" disabled={state.busy} onClick={() => { setApplied(null); void run(() => api.runTests(projectId)); }}>
            <Play className="size-3.5" aria-hidden /> Run the tests
          </Button>
        </Banner>
      )}
      {error && <p role="alert" className="mb-3 text-sm tone-danger">{error}</p>}

      {session && <RepairSessionPanel projectId={projectId} session={session} busy={state.busy} onError={setError} />}

      {preflight && !historical && (blocking.length > 0 || preflight.issues.some((i) => i.severity === "warning")) && (
        <PreflightCard preflight={preflight} busy={state.busy} notRun={notRun} onRecover={start}
          onRunAnyway={() => void run(() => api.runTests(projectId, true))} onCheck={() => void run(() => api.preflight(projectId))} />
      )}

      {!report && !hasTests && !notRun && (
        <EmptyState icon={<FlaskConical className="size-5" />} title={stage === "generating" ? "The Tester is writing the tests" : codeApproved ? "No tests yet" : "Approve the code first"}>
          Tests are written from the requirements and design, tagged with the requirement and acceptance criterion they verify, then executed in isolation.
          Before each run Wingman checks that the test environment can import the application.
        </EmptyState>
      )}

      {report && (
        <div className={cn(historical && "opacity-60")}>
          {top && (
            <section aria-label="Diagnosis" className={cn("mb-5 rounded-xl p-4 ring-1 ring-inset",
              top.tone === "ok" ? "bg-tone-success ring-emerald-400/25" : top.tone === "warn" ? "bg-tone-warning ring-amber-400/25" : "bg-[var(--surface)] shadow-[var(--shadow)] ring-[var(--line)]")}>
              <h2 className="text-base font-semibold text-slate-100">{notRun ? `Last run (code v${report.code_version}): ` : ""}{top.title}</h2>
              {top.detail && <p className="mt-1 text-sm text-slate-400">{top.detail}</p>}
              {canFix && !sessionRunning && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button variant="primary" disabled={state.busy} onClick={() => void run(() => api.fixTests(projectId))}>
                    <Sparkles className="size-4" aria-hidden /> Fix failing tests with AI
                  </Button>
                  <span className="text-xs text-slate-500">One failure group at a time, shared causes first. Every candidate runs on an isolated copy; only validated improvements reach you for approval. Nothing is applied without you.</span>
                </div>
              )}
              {groups[0] && !CATEGORY[groups[0].category].ran && (() => {
                const { recovery } = recoveryFor(groups[0], preflight);
                return recovery ? (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <Button variant="primary" disabled={state.busy} onClick={() => start(recovery)}>
                      <PackageCheck className="size-4" aria-hidden /> {recovery.label}
                    </Button>
                    <RecoveryFacts r={recovery} />
                  </div>
                ) : null;
              })()}
            </section>
          )}

          <div className={cn("mb-5 grid grid-cols-2 gap-3", analysis?.summary.collection_errors ? "sm:grid-cols-6" : "sm:grid-cols-5")}>
            {analysis?.summary.collection_errors ? (
              <Stat label="Modules not collected" value={analysis.summary.collection_errors} tone="rose"
                hint={analysis.summary.previous_collected ? `last run that collected: ${analysis.summary.previous_collected} tests (v${analysis.summary.previous_version})` : "their tests did not run"} />
            ) : null}
            <Stat label="Passed" value={analysis?.summary.passed ?? data?.counts?.passed ?? 0} tone="emerald" />
            <Stat label="Failed assertions" value={analysis?.summary.failed_assertions ?? 0} tone="rose" hint="ran, wrong result" />
            <Stat label="Could not run" value={analysis?.summary.could_not_run ?? 0} tone="amber" hint="environment or setup" />
            <Stat label="Skipped" value={analysis?.summary.skipped ?? 0} />
            <Stat label="Failure groups" value={analysis?.summary.groups ?? 0}
              hint={analysis?.summary.groups ? `${analysis.summary.shared_causes ?? 0} shared · ${analysis.summary.individual ?? 0} individual` : `${analysis?.summary.total ?? report.cases.length} tests ran · ${report.duration}s`} />
          </div>

          {report.error && !notRun && (
            <Banner tone="rose" icon={<AlertTriangle className="size-4" aria-hidden />}>
              {report.error}
              {report.output_tail && <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] opacity-80">{report.output_tail}</pre>}
            </Banner>
          )}

          {proposal && !historical && Object.keys(proposal.diffs).length === 0 && !(session && proposal.session_id === session.id) && (
            <NoFixCard projectId={projectId} proposal={proposal} groups={groups} busy={state.busy} onError={setError} />
          )}
          {proposal && !historical && Object.keys(proposal.diffs).length > 0 && (
            <RepairCard projectId={projectId} proposal={proposal} busy={state.busy} attempts={data?.repair_attempts ?? 0} onError={setError}
              blocker={data?.apply_blocker ?? ""} groups={groups} />
          )}
          {!historical && <RepairHistory projectId={projectId} tick={state.tick} busy={state.busy} onError={setError} />}

          {groups.length > 0 && (
            <details open={!historical} className="mb-6">
              <summary className="mb-2 cursor-pointer list-none">
                <span className="flex flex-wrap items-center gap-2">
                  <ChevronDown className="size-4 text-slate-500" aria-hidden />
                  <span className="text-sm font-semibold text-slate-100">{historical ? "Failure groups of the previous run" : "What failed, grouped by cause"}</span>
                  <span className="text-xs text-slate-500">{groupSummary(analysis!.summary)}</span>
                </span>
              </summary>
              <div className="mb-2 flex flex-wrap gap-1" role="group" aria-label="Filter failure groups by category">
                {(["all", ...SECTION_ORDER] as const).map((cat) => {
                  const n = cat === "all" ? groups.length : groups.filter((g) => g.category === cat).length;
                  if (cat !== "all" && !n) return null;
                  return (
                    <button key={cat} onClick={() => setCategory(cat)} aria-pressed={category === cat}
                      className={cn("h-7 rounded-md px-2.5 text-xs font-medium ring-1 ring-inset",
                        category === cat ? "bg-[var(--accent)]/15 text-[var(--accent)] ring-[var(--accent)]/40" : "text-slate-400 ring-[var(--line)] hover:text-slate-200")}>
                      {cat === "all" ? "All" : CATEGORY[cat].label} <span className="tabular-nums">{n}</span>
                    </button>
                  );
                })}
              </div>
              <div className="space-y-2">
                {visibleGroups.map((g) => (
                  <GroupCard key={g.key} group={g} cases={report.cases} preflight={preflight} busy={state.busy || historical}
                    onOpenFile={(file) => void perform({ id: "open_code", label: "", ai: false, changesFiles: false, approval: false, file })}
                    onRecover={start} onSelect={onSelect} selected={selected} diagnoseCount={toDiagnose} hasProposal={!!proposal && Object.keys(proposal.diffs).length > 0}
                    wholeAnswered={answered} onDiagnoseGroup={(key) => void run(() => api.fixTests(projectId, [key]))} />
                ))}
              </div>
              {filtered.length > GROUPS_SHOWN && (
                <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAllGroups(!allGroups)}>
                  {allGroups ? "Show the most important only" : `Show all ${filtered.length} groups`}
                </Button>
              )}
            </details>
          )}
        </div>
      )}

      {(report || hasTests) && (
        <Card className="p-4">
          <div role="tablist" aria-label="Test views" className="mb-4 flex flex-wrap gap-1 border-b border-[var(--line)]">
            {([["results", `Results${report ? ` (${report.cases.length})` : ""}`], ["coverage", "Criterion coverage"], ["files", `Test files${inventory ? ` (${inventory.files.length})` : ""}`]] as const).map(([id, label]) => (
              (id !== "results" || report) && (
                <button key={id} role="tab" aria-selected={activeTab === id} onClick={() => setTab(id)}
                  className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors",
                    activeTab === id ? "border-[var(--accent)] text-slate-100" : "border-transparent text-slate-500 hover:text-slate-300")}>
                  {label}
                </button>
              )
            ))}
          </div>
          {activeTab === "results" && report && (
            <>
              {historical && <p className="mb-2 text-xs text-slate-500">Previous run (code v{report.code_version}), shown as history.</p>}
              <ResultsBrowser key={report.started_at} cases={report.cases} onSelect={onSelect} selected={selected} historical={historical} />
            </>
          )}
          {activeTab === "coverage" && (
            verification ? (
              <CoverageGrid criteria={verification.quality.criteria} requirements={state.requirements?.document?.requirements ?? []} states={analysis?.requirements}
                onSelect={onSelect} selected={selected} busy={state.busy}
                onAskAi={(criteria) => setGate({ targeted: criteria })}
                onWrite={(rid, index, text) => setDraft({ path: `tests/test_${rid.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_added.py`,
                  content: testTemplate(rid, index, text), baseSha: "", isNew: true })} />
            ) : <p className="text-sm text-slate-500">Loading the criterion evidence…</p>
          )}
          {activeTab === "files" && (
            inventory && hasTests ? (
              <TestFiles projectId={projectId} inventory={inventory} outcomes={outcomes}
                onEdit={(path, content, sha) => setDraft({ path, content, baseSha: sha, isNew: false })} />
            ) : <p className="text-sm text-slate-500">No test files yet.</p>
          )}
        </Card>
      )}

      {draft && (
        <TestDraftDrawer projectId={projectId} draft={draft} busy={state.busy} onClose={() => setDraft(null)}
          onApplied={(path) => { setDraft(null); setApplied(path); setTab("files"); }} />
      )}

      {gate === "approve" && report && (
        <GateDialog
          info={{
            title: "Approve the test results?",
            action: "Approve tests",
            happens: "The DevOps agent can then prepare the deployment files for this code version.",
            verified: [`${data?.counts?.passed ?? 0} test(s) passed (${report.runner}, code v${report.code_version})`,
              ...(currency?.state === "equivalent" ? [currency.reason] : [])],
            notVerified: [...(report.uncovered.length ? [`No test for: ${report.uncovered.join(", ")}`] : []), "Test strength: run mutation testing in Verification to measure it"],
            undo: "Any later change to code the tests depend on marks the tests out of date again.",
          }}
          onCancel={() => setGate(null)}
          onConfirm={() => { setGate(null); void actions.approve("tests"); }}
        />
      )}
      {gate === "regenerate" && (
        <GateDialog
          info={{
            title: "Regenerate the whole test suite?",
            action: "Regenerate tests",
            happens: "The Tester writes a complete new suite from the requirements and design (AI calls). The new suite replaces the previous generated suite: generated files it no longer contains are retired to maintenance/retired-tests (restorable), so two suites never run side by side. Files you edited by hand and tests added by tracked changes (test_ch_*) are kept. Afterwards you see what was added, replaced, retired and kept, and how coverage per requirement changed.",
            changes: regenPreview
              ? [...regenPreview.generated.map((f) => `replace or retire: ${f}`), ...regenPreview.kept.map((f) => `keep: ${f}`)]
              : (inventory?.files ?? []).map((f) => f.path),
            notVerified: [
              ...(failing > 0 ? [`The last run has ${failing} failing test${failing === 1 ? "" : "s"}. A failing test is evidence of a possible defect: investigate with the Tester first. Rewriting the tests can hide a code defect instead of fixing it.`] : []),
              "The new tests are not evidence until they run",
              "Code changes do not need new tests: re-run the existing ones. To add tests for a few criteria only, use Criterion coverage instead",
            ],
            undo: "Retired files are kept under maintenance/retired-tests; earlier versions stay in the code history (hashes and provenance).",
          }}
          onCancel={() => setGate(null)}
          onConfirm={() => { setGate(null); void run(() => api.generateTests(projectId)); }}
        />
      )}
      {gate && typeof gate === "object" && "targeted" in gate && (
        <GateDialog
          info={{
            title: `Ask the Tester for tests for ${gate.targeted.length} criteri${gate.targeted.length === 1 ? "on" : "a"}?`,
            action: "Ask the Tester",
            happens: "Opens a test change in Changes. The Tester receives only these criteria, their requirements and the design contract (one AI call) and proposes new test files. Nothing is written until you approve the diff there; then the tests run.",
            changes: gate.targeted,
            notVerified: ["Whether the proposed tests check the criteria well: review them in the diff"],
            undo: "Reject the change in Changes; no file is written before approval.",
          }}
          onCancel={() => setGate(null)}
          onConfirm={() => { const g = gate; setGate(null); void run(async () => { await testingApi.targeted(projectId, g.targeted); goto("changes"); }); }}
        />
      )}
      {gate && typeof gate === "object" && "recovery" in gate && (
        <GateDialog info={recoveryGate(gate.recovery, preflight)} onCancel={() => setGate(null)}
          onConfirm={() => { const r = gate.recovery; setGate(null); void perform(r); }} />
      )}
    </div>
  );
}

function NextStep({ stage, hasProposal }: { stage: ReturnType<typeof testingStage>; hasProposal: boolean }) {
  const text: Partial<Record<ReturnType<typeof testingStage>, string>> = {
    not_generated: "Next: generate the tests.",
    generated: "Next: run the tests.",
    failed: hasProposal ? "Next: review the proposed repair." : "Next: investigate the failure groups below.",
    repair_proposed: "Next: review the proposed repair.",
    stale: "Next: run the tests again.",
    passed: "Next: check criterion coverage, then approve.",
    reused: "Next: approve, or re-run to get a fresh result.",
  };
  return text[stage] ? <span className="ml-auto text-xs font-medium text-slate-300">{text[stage]}</span> : null;
}

function recoveryGate(r: Recovery, preflight: PreflightReport | null): GateInfo {
  if (r.id === "prepare_environment") {
    return {
      title: "Prepare the test environment?",
      action: "Build the environment",
      happens: "Docker builds a project test image from the sandbox image and installs exactly the packages requirements.txt declares. Packages are downloaded during this build only; the tests still run without network, read-only and as a non-root user.",
      changes: (preflight?.installable ?? []).map((p) => `install ${p}`),
      verified: ["Every line was validated: plain package names only (no URLs, paths or pip options)"],
      notVerified: ["Behaviour: only the test run afterwards shows whether the application works"],
      undo: "No project file changes. The image can be removed with docker image rm; the next run would then use the base sandbox again.",
    };
  }
  return {
    title: `Declare ${r.distribution} in requirements.txt?`,
    action: `Declare ${r.distribution}`,
    happens: `Adds the line "${r.distribution}" to requirements.txt as a new code version (tests and deployment install from this file). Then the preflight runs again; prepare the environment afterwards to install it.`,
    changes: ["requirements.txt"],
    verified: ["The package was identified from installed package metadata, not guessed"],
    notVerified: ["Whether this version works with the code: the test run shows it"],
    undo: "Every code version stays in the history; the line can be removed again.",
  };
}

function RecoveryFacts({ r }: { r: Recovery }) {
  return (
    <span className="flex flex-wrap gap-1.5 text-[11px]">
      <Badge tone={r.ai ? "violet" : "slate"}>{r.ai ? "1 AI call" : "no AI call"}</Badge>
      <Badge tone={r.changesFiles ? "amber" : "slate"}>{r.changesFiles ? "changes files" : "no file changes"}</Badge>
      {r.approval && <Badge tone="slate">asks for approval</Badge>}
    </span>
  );
}

function PreflightCard({ preflight, busy, notRun, onRecover, onRunAnyway, onCheck }: {
  preflight: PreflightReport; busy: boolean; notRun: boolean; onRecover: (r: Recovery) => void; onRunAnyway: () => void; onCheck: () => void;
}) {
  const blocking = preflight.issues.filter((i) => i.severity === "blocking");
  const warnings = preflight.issues.filter((i) => i.severity === "warning");
  const notInstalled = blocking.filter((i) => i.kind === "not_installed");
  const undeclared = blocking.filter((i) => i.kind === "not_declared" && i.distribution);
  const docker = preflight.image !== "local";
  return (
    <Card className={cn("mb-5 p-4", blocking.length > 0 && "ring-1 ring-amber-400/30")}>
      <div className="flex flex-wrap items-start gap-2">
        <PackageCheck className="mt-0.5 size-4 shrink-0 tone-warning" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-slate-100">
            {blocking.length ? `Test environment: ${blocking.length} blocking problem${blocking.length === 1 ? "" : "s"}` : "Test environment: warnings"}
          </h2>
          <p className="text-xs text-slate-500">
            Preflight (no AI): imports of the code vs requirements.txt vs what the {preflight.environment === "project" ? "project test environment" : "base sandbox"} provides
            {preflight.python ? ` (Python ${preflight.python})` : ""}. {notRun ? "The tests were not run, because every test would fail the same way." : ""}
          </p>
        </div>
      </div>
      <ul className="mt-3 space-y-1.5 text-sm">
        {[...blocking, ...warnings].map((i, n) => (
          <li key={n} className="flex gap-2">
            <Badge tone={i.severity === "blocking" ? "amber" : "slate"}>{i.severity}</Badge>
            <span className="min-w-0 text-slate-300">{i.detail}{i.files.length > 0 && <span className="text-xs text-slate-500"> ({i.files.slice(0, 2).join(", ")})</span>}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {undeclared.map((i) => (
          <Button key={i.distribution} variant="primary" disabled={busy}
            onClick={() => onRecover({ id: "declare_dependency", label: "", ai: false, changesFiles: true, approval: true, distribution: i.distribution })}>
            Review dependency fix: {i.distribution}
          </Button>
        ))}
        {notInstalled.length > 0 && docker && (
          <Button variant={undeclared.length ? "secondary" : "primary"} disabled={busy}
            onClick={() => onRecover({ id: "prepare_environment", label: "", ai: false, changesFiles: false, approval: true })}>
            <PackageCheck className="size-4" aria-hidden /> Prepare test environment ({notInstalled.map((i) => i.distribution).join(", ")})
          </Button>
        )}
        <Button variant="ghost" disabled={busy} onClick={onCheck}>Check again</Button>
        {blocking.length > 0 && <Button variant="ghost" disabled={busy} onClick={onRunAnyway}>Run the tests anyway</Button>}
        <span className="text-xs text-slate-500">No AI call. Building the environment changes no project file.</span>
      </div>
    </Card>
  );
}

function GroupCard({ group, cases, preflight, busy, onRecover, onSelect, selected, diagnoseCount, hasProposal, onOpenFile, wholeAnswered = false, onDiagnoseGroup }: {
  group: FailureGroup; cases: TestCase[]; preflight: PreflightReport | null; busy: boolean; onRecover: (r: Recovery) => void;
  onOpenFile: (path: string) => void;
  onSelect: (id: string) => void; selected: string | null; diagnoseCount: number; hasProposal: boolean;
  /** the whole run was already diagnosed (no file proposed) for this code version: only per-group questions remain */
  wholeAnswered?: boolean;
  /** diagnose this group only (offered when there is more than one group the Tester can diagnose) */
  onDiagnoseGroup?: (key: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [showTests, setShowTests] = useState(false);
  const { recovery, note } = recoveryFor(group, preflight);
  const id = group.key.replace(/[^a-zA-Z0-9_-]/g, "_");
  const affected = cases.filter((c) => group.test_ids.includes(c.id));
  const phases = Object.entries(group.phases).map(([p, n]) => `${n} in ${p}`).join(", ");
  const diagnose = recovery?.id === "diagnose";
  const certainty = CERTAINTY[group.certainty ?? (group.confidence === "high" ? "confirmed" : group.confidence === "medium" ? "likely" : "possible")];
  return (
    <div data-failure-group={group.key} className="rounded-xl bg-[var(--surface)] px-4 py-3 shadow-[var(--shadow)] ring-1 ring-inset ring-[var(--line)]">
      <div className="flex flex-wrap items-start gap-x-2 gap-y-1">
        <h4 className="min-w-0 flex-1 text-sm font-medium text-slate-100">{group.title}</h4>
        <Badge tone={CATEGORY[group.category].ran ? "rose" : "amber"}>{group.test_ids.length} test{group.test_ids.length === 1 ? "" : "s"}</Badge>
        <Badge tone="slate">{CATEGORY[group.category].label}</Badge>
        {group.sharing && group.test_ids.length > 1 && <Badge tone={group.sharing === "shared" ? "indigo" : "slate"}>{SHARING[group.sharing]}</Badge>}
        <span title={certainty.hint} className="inline-flex"><Badge tone={certainty.tone}>{certainty.label}</Badge></span>
      </div>
      <p className={cn("mt-1 text-sm text-slate-400", !open && "line-clamp-2")}>{group.explanation}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {recovery && !diagnose && (
          <Button size="sm" variant={diagnose ? "secondary" : "primary"} disabled={busy} onClick={() => onRecover(recovery)}>
            {diagnose ? `${recovery.label} (${diagnoseCount} failing test${diagnoseCount === 1 ? "" : "s"})` : recovery.label}
          </Button>
        )}
        {diagnose && onDiagnoseGroup && !hasProposal && (
          <Button size="sm" variant={wholeAnswered ? "primary" : "secondary"} disabled={busy} onClick={() => onDiagnoseGroup(group.key)}
            title="Repair only this group: diagnosis, targeted candidate, isolated validation, your approval">
            <Sparkles className="size-3.5" aria-hidden /> Fix this group ({group.test_ids.length} test{group.test_ids.length === 1 ? "" : "s"})
          </Button>
        )}
        {recovery && <RecoveryFacts r={recovery} />}
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={`fg-${id}`}
          className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline">
          <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden /> {open ? "Hide details" : "Details and evidence"}
        </button>
      </div>
      {!recovery && note && <p className="mt-1.5 text-xs text-slate-500">{note}</p>}
      {locationActions(group).length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-2" aria-label="Where to look">
          {locationActions(group).map((a) => (
            <Button key={`${a.label}-${a.path}`} size="sm" variant="ghost" onClick={() => onOpenFile(a.path)} title={a.detail}>
              {a.label}: <span className="font-mono">{a.path}</span>{a.detail ? <span className="text-slate-500"> ({a.detail})</span> : null}
            </Button>
          ))}
        </div>
      )}
      {(group.hints ?? []).map((h, i) => (
        <p key={i} className="mt-1.5 text-xs tone-warning"><span className="font-medium">Possible test assumption (observation, not a verdict):</span> {h}</p>
      ))}
      {open && (
        <div id={`fg-${id}`} className="mt-3 space-y-3 border-t border-[var(--line)] pt-3 text-xs">
          {recovery && note && <p className="text-slate-400"><span className="font-medium text-slate-300">Recommended: </span>{note}</p>}
          <p className="text-slate-500">Certainty: <b className="text-slate-300">{certainty.label}</b> ({certainty.hint})</p>
          <div>
            <div className="font-medium text-slate-300">Evidence</div>
            <ul className="mt-1 list-disc pl-5 text-slate-400">
              {group.evidence.map((e, i) => <li key={i}>{e}</li>)}
              {phases && <li>{phases}</li>}
            </ul>
          </div>
          {group.files.length > 0 && <p className="text-slate-400"><span className="font-medium text-slate-300">Files on the failing path: </span><span className="font-mono">{group.files.join(", ")}</span></p>}
          {group.requirement_ids.length > 0 && (
            <div className="flex flex-wrap items-center gap-2"><span className="mr-1 font-medium text-slate-300">Requirements</span>{group.requirement_ids.map((r) => <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />)}</div>
          )}
          {group.traceback && (
            <div>
              <div className="font-medium text-slate-300">Representative traceback <span className="font-normal text-slate-500">({group.representative.split("::").pop()})</span></div>
              <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--surface-2)] p-2 font-mono text-[11px] text-slate-300">{group.traceback}</pre>
            </div>
          )}
          <button onClick={() => setShowTests(!showTests)} aria-expanded={showTests} className="font-medium text-[var(--accent)] hover:underline">
            {showTests ? "Hide" : "Show"} the {affected.length} affected test{affected.length === 1 ? "" : "s"}
          </button>
          {showTests && <ul className="divide-y divide-[var(--line)]">{affected.map((c) => <TestRow key={c.id} c={c} onSelect={onSelect} selected={selected} />)}</ul>}
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: number | string; hint?: string; tone?: "emerald" | "rose" | "amber" }) {
  return (
    <Card className="p-3">
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={cn("mt-1 text-lg font-semibold tabular-nums", tone === "emerald" ? "tone-success" : tone === "rose" ? "tone-danger" : tone === "amber" ? "tone-warning" : "text-slate-100")}>{value}</div>
      {hint && <div className="truncate text-xs text-slate-500">{hint}</div>}
    </Card>
  );
}
