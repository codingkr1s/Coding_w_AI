// What the Tests view shows for a run: the root causes first, each with only the recovery that exists for it.
// Everything here is derived from the backend's deterministic analysis and preflight; no counts are invented.
import type { FailureCategory, FailureGroup, FailureLocation, GroupRepair, PreflightReport, Proposal, RepairOutcome, RepairSession, RepairStepName, RequirementTestState, TestAnalysis } from "./types";

export const CATEGORY: Record<FailureCategory, { label: string; blurb: string; ran: boolean }> = {
  environment: { label: "Environment", blurb: "The tests could not run here; the application code is not the problem yet.", ran: false },
  infrastructure: { label: "Test setup", blurb: "The test harness failed before the behaviour was checked.", ran: false },
  application: { label: "Application defects", blurb: "The application raised an error while running.", ran: true },
  test_quality: { label: "Test quality", blurb: "The test itself looks wrong.", ran: true },
  assertion: { label: "Test assertions", blurb: "The application ran, but the result differs from the expectation.", ran: true },
  unknown: { label: "Unclear", blurb: "There is not enough evidence to name a cause.", ran: true },
};

export const SECTION_ORDER: FailureCategory[] = ["environment", "infrastructure", "application", "test_quality", "assertion", "unknown"];

export type RecoveryId = "prepare_environment" | "declare_dependency" | "diagnose" | "open_code" | "preflight";

export interface Recovery {
  id: RecoveryId;
  label: string;
  /** what the developer must know before clicking */
  ai: boolean;
  changesFiles: boolean;
  approval: boolean;
  /** extra data for the call */
  distribution?: string;
  file?: string;
}

/** The one recovery that fits a root cause, or null with a note when only the developer can resolve it. */
export function recoveryFor(group: FailureGroup, preflight: PreflightReport | null): { recovery: Recovery | null; note: string } {
  const module = group.key.startsWith("missing-module:") ? group.key.slice("missing-module:".length) : "";
  const docker = !!preflight && preflight.image !== "local";
  switch (group.action) {
    case "prepare_environment":
      return docker
        ? { recovery: { id: "prepare_environment", label: "Prepare test environment", ai: false, changesFiles: false, approval: true }, note: "Installs the packages requirements.txt declares into a project test image. No AI call; no project file changes." }
        : { recovery: null, note: "A project test environment needs Docker. Install the declared packages for the local runner yourself." };
    case "declare_dependency": {
      const issue = preflight?.issues.find((i) => i.kind === "not_declared" && i.module === module);
      return issue?.distribution
        ? { recovery: { id: "declare_dependency", label: `Review dependency fix`, ai: false, changesFiles: true, approval: true, distribution: issue.distribution }, note: `Adds ${issue.distribution} to requirements.txt (a new code version). No AI call.` }
        : { recovery: null, note: "Run the preflight again to confirm which package provides the module." };
    }
    case "diagnose_code":
      return { recovery: { id: "diagnose", label: "Investigate with the Tester", ai: true, changesFiles: false, approval: false }, note: "One AI diagnosis for the failures that really ran; a fix comes back as a diff you approve." };
    case "open_code":
    case "review_tests": {
      const source = group.locations?.find((l) => l.role === "expected_source" && l.exists);
      if (source) return { recovery: { id: "open_code", label: `Open ${source.path}`, ai: false, changesFiles: false, approval: false, file: source.path }, note: group.remediation };
      return group.files[0]
        ? { recovery: { id: "open_code", label: "Open affected code", ai: false, changesFiles: false, approval: false, file: group.files.find((f) => group.action === "review_tests" ? f.startsWith("tests/") : !f.startsWith("tests/")) ?? group.files[0] }, note: group.remediation }
        : { recovery: null, note: group.remediation };
    }
    default:
      return { recovery: module ? { id: "preflight", label: "Check the test environment", ai: false, changesFiles: false, approval: false } : null, note: group.remediation };
  }
}

/** Tests the AI diagnosis would look at: only those that ran and failed (never the ones blocked by the environment). */
export function semanticTests(analysis: TestAnalysis): number {
  return analysis.groups.filter((g) => CATEGORY[g.category].ran).reduce((n, g) => n + g.test_ids.length, 0);
}

// ------------------------------------------------------------------------------- "Fix failing tests with AI" session

/** The progress steps the session shows, in the order a repair passes them. */
export const REPAIR_PIPELINE: { step: RepairStepName; label: string }[] = [
  { step: "analyzing", label: "Analyzing failures" },
  { step: "investigating", label: "Investigating root cause" },
  { step: "generating", label: "Generating targeted repair" },
  { step: "validating", label: "Validating on an isolated copy" },
  { step: "awaiting_approval", label: "Awaiting your approval" },
  { step: "running_tests", label: "Running the test suite" },
];

export const REPAIR_STEP: Record<RepairStepName, string> = {
  analyzing: "Analyzing failures",
  investigating: "Investigating root cause",
  generating: "Generating targeted repair",
  validating: "Validating on an isolated copy",
  regression_retry: "Regression detected: trying a safer approach",
  awaiting_approval: "Validated improvement: awaiting your approval",
  running_tests: "Running the test suite",
  completed: "Completed: all tests pass",
  partial: "Partially resolved",
  blocked: "Blocked",
  stopped: "Stopped",
};

export const GROUP_STATUS: Record<GroupRepair["status"], { label: string; tone: "emerald" | "rose" | "amber" | "sky" | "violet" | "slate" }> = {
  pending: { label: "Waiting", tone: "slate" },
  working: { label: "Working on it", tone: "violet" },
  awaiting_approval: { label: "Validated: awaiting approval", tone: "sky" },
  applied: { label: "Repair applied", tone: "emerald" },
  resolved: { label: "Passes now", tone: "emerald" },
  unresolved: { label: "No safe repair found", tone: "rose" },
  needs_decision: { label: "Your decision needed", tone: "amber" },
  blocked: { label: "Blocked", tone: "amber" },
  rejected: { label: "You rejected the repair", tone: "slate" },
};

/** Is the session doing something right now (a stored "running" only counts while a job runs)? */
export function sessionActive(s: RepairSession | null | undefined, busy: boolean): boolean {
  return !!s && s.status === "running" && busy;
}

/** Where the pipeline stands: the index of the current step (regression retries count as investigating again). */
export function pipelineIndex(step: RepairStepName): number {
  const at = REPAIR_PIPELINE.findIndex((p) => p.step === (step === "regression_retry" ? "investigating" : step));
  return at;
}

/** The headline of a session: what happened, with real before/after counts. */
export function sessionHeadline(s: RepairSession, busy: boolean): string {
  const before = s.before.failed ?? 0, after = s.after.failed ?? before;
  const counts = `${before} failing → ${after} failing`;
  if (sessionActive(s, busy)) return `${REPAIR_STEP[s.step]} (${counts})`;
  if (s.status === "running") return `Interrupted (${counts}); start the fix again to continue`;
  if (s.status === "awaiting_approval") return `A validated repair awaits your approval (${counts})`;
  return `${REPAIR_STEP[s.status as RepairStepName] ?? s.status} (${counts})`;
}

/** The failure groups the Tester can diagnose (the tests ran and failed), most important first. */
export function diagnosableGroups(analysis: TestAnalysis | null): FailureGroup[] {
  return (analysis?.groups ?? []).filter((g) => CATEGORY[g.category].ran);
}

/** Did the latest diagnosis already answer "diagnose all of these" for this code version without proposing a file?
 *  Then asking again repeats the same AI call on the same evidence (the server refuses it); one group at a time is the
 *  next question. */
export function wholeRunAnswered(p: Proposal | null | undefined, keys: string[], codeVersion: number | undefined): boolean {
  if (!p || p.kind !== "test_fix" || p.applied || p.status === "rejected" || Object.keys(p.diffs ?? {}).length) return false;
  const a = [...(p.group_keys ?? [])].sort(), b = [...keys].sort();
  return a.length > 0 && a.length === b.length && a.every((k, i) => k === b[i]) && p.code_version === codeVersion;
}

/** The single most important message of the run. */
export function lead(analysis: TestAnalysis | null, preflight: PreflightReport | null, testsRan: boolean): { title: string; detail: string; tone: "ok" | "warn" | "bad" } | null {
  const blocking = preflight?.issues.filter((i) => i.severity === "blocking") ?? [];
  if (!testsRan && blocking.length) {
    return { title: "The tests were not run: the test environment cannot run the application", detail: blocking.map((i) => i.detail).join(" "), tone: "warn" };
  }
  if (!analysis) return null;
  const s = analysis.summary;
  // pytest could not import a test module: that is ONE module whose tests never ran, not one failed test and not the
  // size of the suite. Say how many tests did run, and what the last run that collected tests had (history).
  if (s.collection_errors) {
    const modules = s.collection_errors;
    const first = analysis.groups.find((g) => g.key.startsWith("collection:"));
    const previous = s.previous_collected ? ` The previous run (v${s.previous_version}) collected ${s.previous_collected} tests; that is history, not the current suite.` : "";
    return {
      title: "Test collection failed",
      detail: (s.total
        ? `pytest could not import ${modules} test module${modules === 1 ? "" : "s"}; their tests did not run. ${s.total} tests of the other modules ran: ${s.passed} passed, ${s.affected} did not pass.`
        : `pytest could not import ${modules} test module${modules === 1 ? "" : "s"}, so no test ran. Requirements cannot be verified until the suite can be collected.`)
        + (first ? ` Cause: ${first.title}.` : "") + previous,
      tone: "bad",
    };
  }
  if (!s.affected && analysis.groups[0]) return { title: analysis.groups[0].title, detail: analysis.groups[0].explanation, tone: "warn" };
  if (!s.affected) return { title: `All ${s.passed} tests passed`, detail: analysis.stale ? "This run is from an older code version; run the tests again." : "", tone: "ok" };
  const first = analysis.groups[0];
  // One crash of the application behind many failures: say so first, so the next step is a diagnosis of that one
  // defect (often wiring in the entry point), not a rewrite of the tests.
  if (first && first.key.startsWith("app-crash:") && first.test_ids.length > 1) {
    const n = first.test_ids.length;
    return {
      title: `${s.affected} tests did not pass. One application crash explains ${n === s.affected ? "all of them" : `${n} of them`}`,
      detail: `${groupSummary(s)}. Detected: ${first.title}. Investigate it with the Tester before changing any test; the tests are probably right.`,
      tone: "bad",
    };
  }
  const shared = first && first.test_ids.length > 1 && !CATEGORY[first.category].ran;
  return {
    title: shared
      ? `${s.affected} tests did not pass. ${first.test_ids.length === s.affected ? "One" : "A single"} ${first.category === "environment" ? "environment" : "test-setup"} problem explains ${first.test_ids.length === s.affected ? "all of them" : `${first.test_ids.length} of them`}`
      : `${s.affected} of ${s.total} tests did not pass`,
    detail: `${groupSummary(s)}. ${shared ? `Detected: ${first.title}.` : ""}`.trim(),
    tone: "bad",
  };
}

export const REQUIREMENT_STATE: Record<RequirementTestState, { label: string; tone: "emerald" | "rose" | "amber" | "slate" }> = {
  verified: { label: "verified", tone: "emerald" },
  failing: { label: "failing", tone: "rose" },
  blocked_environment: { label: "blocked: environment", tone: "amber" },
  blocked_infrastructure: { label: "blocked: test setup", tone: "amber" },
  not_run: { label: "not run", tone: "slate" },
  unverified: { label: "no test", tone: "slate" },
  stale: { label: "older run", tone: "amber" },
};

// ---------------------------------------------------------------------------------------------------------------
// Certainty and sharing of a failure group: wording never stronger than the backend's evidence.

export const CERTAINTY: Record<string, { label: string; tone: "emerald" | "sky" | "amber" | "slate"; hint: string }> = {
  confirmed: { label: "confirmed", tone: "emerald", hint: "The evidence identifies the cause." },
  likely: { label: "likely", tone: "sky", hint: "Strong evidence; one interpretation remains." },
  possible: { label: "possible", tone: "amber", hint: "Plausible from the error alone; the test or the application may be at fault." },
  unclear: { label: "unclear", tone: "slate", hint: "Not enough evidence to name a cause." },
};

export const SHARING: Record<string, string> = {
  shared: "shared cause",
  probable: "probably shared",
  individual: "individual failure",
};

/** "54 failure groups" is not "54 root causes": say what the grouping established. */
export function groupSummary(s: { groups: number; shared_causes?: number; probable_shared?: number; individual?: number }): string {
  const parts: string[] = [];
  const n = (k: number, one: string, many: string) => `${k} ${k === 1 ? one : many}`;
  if (s.shared_causes) parts.push(n(s.shared_causes, "shared cause", "shared causes"));
  if (s.probable_shared) parts.push(n(s.probable_shared, "probably shared", "probably shared"));
  if (s.individual) parts.push(n(s.individual, "individual failure", "individual failures"));
  return `${n(s.groups, "failure group", "failure groups")}${parts.length ? ` (${parts.join(", ")})` : ""}`;
}

// ---------------------------------------------------------------------------------------------------------------
// The P5 lifecycle, derived from the backend's phase, the running job, the report and the evidence currency.

export type TestingStage =
  | "locked" | "not_generated" | "generating" | "generated" | "preflight" | "running" | "diagnosing" | "repair_proposed"
  | "applying" | "fixing" | "failed" | "passed" | "stale" | "reused";

export interface StageInput {
  phase: string;              // backend phase status of "tests"
  busyLabel: string;          // the running job's label ("" when idle)
  hasTests: boolean;          // test modules exist (inventory)
  report: { ok: boolean; code_version: number } | null;
  currency?: { state: string } | null;
  proposalPending: boolean;
}

export function testingStage(i: StageInput): TestingStage {
  const job = i.busyLabel.toLowerCase();
  if (job.includes("writing tests")) return "generating";
  if (job.includes("checking the test environment")) return "preflight";
  if (job.includes("running tests")) return "running";
  if (job.includes("diagnosing")) return "diagnosing";
  if (job.includes("fixing failing tests")) return "fixing";
  if (job.includes("applying")) return "applying";
  if (i.phase === "locked") return "locked";
  if (!i.hasTests && !i.report) return "not_generated";
  if (!i.report) return "generated";
  if (i.currency?.state === "stale" || i.phase === "stale") return "stale";
  if (i.proposalPending) return "repair_proposed";
  if (!i.report.ok) return "failed";
  return i.currency?.state === "equivalent" ? "reused" : "passed";
}

export const STAGE: Record<TestingStage, { label: string; tone: "emerald" | "rose" | "amber" | "sky" | "violet" | "slate" }> = {
  locked: { label: "Waiting for approved code", tone: "slate" },
  not_generated: { label: "No tests yet", tone: "slate" },
  generating: { label: "Writing tests", tone: "violet" },
  generated: { label: "Tests written, not run yet", tone: "sky" },
  preflight: { label: "Checking the test environment", tone: "violet" },
  running: { label: "Running tests", tone: "violet" },
  diagnosing: { label: "Analysing failures", tone: "violet" },
  repair_proposed: { label: "Repair proposed", tone: "amber" },
  applying: { label: "Applying repair, then re-testing", tone: "violet" },
  fixing: { label: "Fixing failing tests with AI", tone: "violet" },
  failed: { label: "Tests failed", tone: "rose" },
  passed: { label: "All tests passed", tone: "emerald" },
  stale: { label: "Results out of date", tone: "amber" },
  reused: { label: "Passed (result reused)", tone: "emerald" },
};

// ---------------------------------------------------------------------------------------------------------------
// Criterion evidence (B3/E3). Separate states; never merged into one percentage.

export type CriterionState = "passed" | "failed" | "blocked" | "not_run" | "stale" | "no_test";

export const CRITERION: Record<CriterionState, { label: string; tone: "emerald" | "rose" | "amber" | "sky" | "slate"; cell: string; legend: string }> = {
  passed: { label: "passing", tone: "emerald", cell: "bg-emerald-500/70", legend: "linked tests ran on this code and passed" },
  failed: { label: "failing", tone: "rose", cell: "bg-rose-500/75", legend: "a linked test ran and failed" },
  blocked: { label: "blocked", tone: "amber", cell: "bg-amber-400/70", legend: "linked tests could not reach the behaviour (environment or setup)" },
  stale: { label: "out of date", tone: "amber", cell: "bg-amber-400/25 ring-1 ring-inset ring-amber-400/60", legend: "results are from code that changed since" },
  not_run: { label: "not run", tone: "sky", cell: "bg-sky-400/20 ring-1 ring-inset ring-sky-400/50", legend: "linked tests exist but no run covered them" },
  no_test: { label: "no linked test", tone: "slate", cell: "bg-[var(--surface-2)] ring-1 ring-inset ring-[var(--line-strong)]", legend: "no test is marked for this criterion" },
};

export interface CriterionLike { requirement_id: string; index: number; status: string; mapping: string }

/** Counts per state (each criterion counted once): the coverage summary shown next to the grid. */
export function criterionCounts(criteria: CriterionLike[]): Record<CriterionState, number> {
  const out: Record<CriterionState, number> = { passed: 0, failed: 0, blocked: 0, stale: 0, not_run: 0, no_test: 0 };
  for (const c of criteria) if (c.status in out) out[c.status as CriterionState] += 1;
  return out;
}

/** Criteria the developer can ask tests for: no linked test (an inferred link by wording counts as weak). */
export function openCriteria(criteria: CriterionLike[]): string[] {
  return criteria.filter((c) => c.status === "no_test" || c.mapping === "inferred").map((c) => `${c.requirement_id}#${c.index}`);
}

// ---------------------------------------------------------------------------------------------------------------
// Result browser (B7): filtering, grouping by file and paging are pure so they are testable and cheap.

export interface CaseLike { id: string; name: string; outcome: string; file: string; requirement_ids: string[]; duration: number }
export interface ResultFilter { outcome: "all" | "passed" | "failed" | "error" | "skipped"; query: string; requirement: string }

export function filterCases<T extends CaseLike>(cases: T[], f: ResultFilter): T[] {
  const q = f.query.trim().toLowerCase();
  return cases.filter((c) => (f.outcome === "all" || c.outcome === f.outcome)
    && (!f.requirement || c.requirement_ids.includes(f.requirement))
    && (!q || c.name.toLowerCase().includes(q) || c.id.toLowerCase().includes(q)));
}

const OUTCOME_RANK: Record<string, number> = { failed: 0, error: 1, skipped: 2, passed: 3 };

/** Group by file; files with failures first, failing tests first inside a file. */
export function byFile<T extends CaseLike>(cases: T[]): { file: string; cases: T[]; failed: number }[] {
  const map = new Map<string, T[]>();
  for (const c of cases) {
    const file = c.file || c.id.split("::")[0];
    map.set(file, [...(map.get(file) ?? []), c]);
  }
  return [...map.entries()].map(([file, list]) => ({
    file,
    cases: [...list].sort((a, b) => (OUTCOME_RANK[a.outcome] ?? 9) - (OUTCOME_RANK[b.outcome] ?? 9) || a.name.localeCompare(b.name)),
    failed: list.filter((c) => c.outcome === "failed" || c.outcome === "error").length,
  })).sort((a, b) => b.failed - a.failed || a.file.localeCompare(b.file));
}

/** A starting point for a hand-written test of one criterion. It fails until the check is written, so an unfinished
 *  template can never count as passing evidence. */
export function testTemplate(requirementId: string, index: number, criterion: string): string {
  const name = `test_${requirementId.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_criterion_${index}`;
  const text = criterion.replace(/\s+/g, " ").trim();
  return [
    "import pytest",
    "",
    "",
    `@pytest.mark.requirement("${requirementId}")`,
    `@pytest.mark.criterion("${requirementId}", ${index})`,
    `def ${name}():`,
    `    """${text.replace(/"""/g, "'''").slice(0, 300)}"""`,
    `    pytest.fail("Not written yet: replace this line with the check for ${requirementId} criterion ${index}")`,
    "",
  ].join("\n");
}

export function outcomeCounts(cases: CaseLike[]): Record<"all" | "passed" | "failed" | "error" | "skipped", number> {
  const out = { all: cases.length, passed: 0, failed: 0, error: 0, skipped: 0 };
  for (const c of cases) if (c.outcome in out) out[c.outcome as "passed"] += 1;
  return out;
}

// --------------------------------------------------------------------------------------------- where to look, repairs

const ROLE_LABEL: Record<FailureLocation["role"], string> = {
  observed: "Open the test where it failed",
  expected_source: "Open the source module",
  raising: "Open the raising code",
};

/** Buttons for a failure group's locations: only for files that exist; the role says what the file is. */
export function locationActions(group: FailureGroup): { label: string; path: string; detail: string }[] {
  return (group.locations ?? []).filter((l) => l.exists).map((l) => ({
    label: l.role === "observed" && group.key.startsWith("collection:") ? "Open the importing test" : ROLE_LABEL[l.role],
    path: l.path,
    detail: l.role === "expected_source" && l.symbol ? `should provide ${l.symbol}` : l.symbol ? `in ${l.symbol}` : "",
  }));
}

export const REPAIR_OUTCOME: Record<RepairOutcome, { label: string; tone: "emerald" | "amber" | "rose" | "slate"; explain: string }> = {
  improvement: { label: "Validated improvement", tone: "emerald", explain: "On an isolated copy, failing tests pass and no test got worse." },
  no_improvement: { label: "No demonstrated improvement", tone: "amber", explain: "Nothing got worse, but no failing test passes with it." },
  regression: { label: "Regression detected", tone: "rose", explain: "Tests that passed before would fail, be skipped or disappear." },
  collection_failed: { label: "Tests cannot be collected", tone: "rose", explain: "With this change pytest cannot import a test module (or the code does not compile)." },
  blocked: { label: "Validation blocked", tone: "amber", explain: "The candidate could not be run, so it is unverified." },
  not_comparable: { label: "Evidence not comparable", tone: "amber", explain: "There is no test run for the current code to compare with." },
};

export type RepairStep = "diagnosed" | "candidate" | "validating" | "validated" | "applied" | "closed";

/** Where a repair proposal stands, in the order the developer meets it. */
export function repairStep(p: Proposal): RepairStep {
  if (p.status === "applied" || p.applied) return "applied";
  if (p.status === "rejected" || p.status === "superseded") return "closed";
  if (p.status === "validating") return "validating";
  if (p.validation) return "validated";
  return Object.keys(p.diffs ?? {}).length ? "candidate" : "diagnosed";
}

/** May the normal "Apply" be offered? Only for a validated improvement (anything else needs a recorded override). */
export function canApplyRepair(p: Proposal): boolean {
  return repairStep(p) === "validated" && p.validation?.outcome === "improvement";
}

// ---------------------------------------------------------------------------------------------- design review freshness

export interface ReviewFreshness {
  state: "none" | "current" | "stale";
  text: string;
}

/** Is the AI review about the design as it is now? Rule findings are always current; AI findings are not re-checked
 *  until the developer re-runs the AI review. */
export function reviewFreshness(aiVersion: number | undefined, designVersion: number): ReviewFreshness {
  if (!aiVersion) return { state: "none", text: "No AI review has run for this design yet. Rule checks are current." };
  if (aiVersion !== designVersion) {
    return { state: "stale", text: `The design has changed since the last AI review. AI review based on design v${aiVersion}; current design v${designVersion}. Some findings may no longer apply.` };
  }
  return { state: "current", text: `AI review based on the current design v${designVersion}.` };
}
