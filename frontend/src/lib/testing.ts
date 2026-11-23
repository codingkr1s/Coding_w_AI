// What the Tests view shows for a run: the root causes first, each with only the recovery that exists for it.
// Everything here is derived from the backend's deterministic analysis and preflight; no counts are invented.
import type { FailureCategory, FailureGroup, PreflightReport, RequirementTestState, TestAnalysis } from "./types";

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
    case "review_tests":
      return group.files[0]
        ? { recovery: { id: "open_code", label: "Open affected code", ai: false, changesFiles: false, approval: false, file: group.files.find((f) => group.action === "review_tests" ? f.startsWith("tests/") : !f.startsWith("tests/")) ?? group.files[0] }, note: group.remediation }
        : { recovery: null, note: group.remediation };
    default:
      return { recovery: module ? { id: "preflight", label: "Check the test environment", ai: false, changesFiles: false, approval: false } : null, note: group.remediation };
  }
}

/** Tests the AI diagnosis would look at: only those that ran and failed (never the ones blocked by the environment). */
export function semanticTests(analysis: TestAnalysis): number {
  return analysis.groups.filter((g) => CATEGORY[g.category].ran).reduce((n, g) => n + g.test_ids.length, 0);
}

/** The single most important message of the run. */
export function lead(analysis: TestAnalysis | null, preflight: PreflightReport | null, testsRan: boolean): { title: string; detail: string; tone: "ok" | "warn" | "bad" } | null {
  const blocking = preflight?.issues.filter((i) => i.severity === "blocking") ?? [];
  if (!testsRan && blocking.length) {
    return { title: "The tests were not run: the test environment cannot run the application", detail: blocking.map((i) => i.detail).join(" "), tone: "warn" };
  }
  if (!analysis) return null;
  const s = analysis.summary;
  if (!s.affected && analysis.groups[0]) return { title: analysis.groups[0].title, detail: analysis.groups[0].explanation, tone: "warn" };
  if (!s.affected) return { title: `All ${s.passed} tests passed`, detail: analysis.stale ? "This run is from an older code version; run the tests again." : "", tone: "ok" };
  const first = analysis.groups[0];
  const shared = first && first.test_ids.length > 1 && !CATEGORY[first.category].ran;
  return {
    title: shared
      ? `${s.affected} tests did not pass. ${first.test_ids.length === s.affected ? "One" : "A single"} ${first.category === "environment" ? "environment" : "test-setup"} problem explains ${first.test_ids.length === s.affected ? "all of them" : `${first.test_ids.length} of them`}`
      : `${s.affected} of ${s.total} tests did not pass`,
    detail: `${s.groups} distinct cause${s.groups === 1 ? "" : "s"}. ${shared ? `Detected: ${first.title}.` : ""}`.trim(),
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
