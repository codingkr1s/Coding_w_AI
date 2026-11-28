// What the Change Studio shows for a plan: where it is in the flow, what the developer can do, and one sentence that
// says what is going on. Derived only from the plan's persisted state (status, what was applied, what was verified).
import type { Blocker, ChangeKind, ChangePlan, ChangeStatus } from "./types";

export const CHANGE_STEPS = ["Understand", "Impact", "Review", "Apply", "Verify"] as const;

export type StepState = "working" | "waiting" | "done" | "failed" | "stopped";

export interface FlowPosition {
  /** index into CHANGE_STEPS of the step the plan is at */
  current: number;
  state: StepState;
}

export function positionOf(plan: Pick<ChangePlan, "status" | "applied">): FlowPosition {
  const s: ChangeStatus = plan.status;
  switch (s) {
    case "draft":
    case "analyzing":
      return { current: 0, state: "working" };          // understanding the request and computing its impact
    case "blocked":
      return { current: 0, state: "stopped" };          // a precondition is missing; nothing was changed
    case "awaiting_approval":
    case "awaiting_code_approval":
      return { current: 2, state: "waiting" };
    case "applying":
      return { current: 3, state: "working" };
    case "verifying":
      return { current: 4, state: "working" };
    case "completed":
      return { current: 4, state: "done" };
    case "verification_failed":
      return { current: 4, state: "failed" };
    case "failed":
      return { current: plan.applied.length ? 3 : 0, state: "failed" };
    case "conflict":
    case "rejected":
      return { current: 2, state: "stopped" };
    case "restored":
      return { current: 4, state: "stopped" };
  }
}

export type ChangeAction =
  | { id: "approve"; label: string; resolution?: string; primary?: boolean }
  | { id: "approve-code"; label: string; primary?: boolean }
  | { id: "reject"; label: string }
  /** at the code gate of a requirement/design change: reject the diff but keep the requirements/design already written */
  | { id: "reject-keep"; label: string }
  | { id: "reanalyze"; label: string; fresh?: boolean; primary?: boolean }
  | { id: "repair"; label: string; primary?: boolean }
  | { id: "restore"; label: string }
  /** leave the Change Studio for the phase that provides the missing precondition */
  | { id: "open"; label: string; view: string; primary?: boolean }
  /** analyse the same request again as another kind (the developer picks it) */
  | { id: "choose-kind"; label: string; primary?: boolean }
  /** pick one of the existing files (missing, ambiguous or unnamed file) */
  | { id: "pick-file"; label: string; primary?: boolean };

const RESOLUTION_LABEL: Record<string, string> = {
  code_to_design: "Update the design from the code",
  design_to_code: "Update the code to match the design",
  defer: "Defer (keep the differences listed)",
  close: "Close the report without a code change",
  propose_code: "Request a focused code proposal (1 AI call)",
  keep_code: "Keep the code as it is",
};

/** The code update that follows a design approved in Architecture (the design is already authoritative). */
export const isContinuation = (plan: Pick<ChangePlan, "source">) => plan.source === "design_approval";

export const MAX_REPAIR_ROUNDS = 2;

/** What is missing, in words, and where it can be provided. */
export const BLOCKERS: Record<Blocker, { title: string; open?: { label: string; view: string }; pickFile?: boolean; hint?: string }> = {
  missing_file: { title: "The file was not found in the generated code", pickFile: true },
  ambiguous_file: { title: "Several files have this name", pickFile: true },
  choose_file: { title: "The request does not say which file to edit", pickFile: true },
  no_code: { title: "There is no generated code yet", open: { label: "Open Code", view: "code" }, hint: "Generate the code in P4 first, or describe the change as a feature or architecture change." },
  no_tests: { title: "There are no generated tests yet", open: { label: "Open Testing", view: "tests" }, hint: "Generate the tests in P5 first. If the request is not about the test suite (for example a code edit), choose another kind of change." },
  no_design: { title: "There is no design yet", open: { label: "Open Architecture", view: "design" }, hint: "Approve the requirements so the Architect can create the design." },
  no_requirements: { title: "There are no requirements yet", open: { label: "Open Requirements", view: "requirements" }, hint: "Describe the idea and approve the requirements first." },
  unsupported_file: { title: "The file cannot be edited as text" },
  no_edit: { title: "No file change could be prepared from the request" },
};

/** The sentence under the headline of a stopped plan: the specific reason, unless it only repeats the headline. */
export function blockerDetail(plan: Pick<ChangePlan, "blocker" | "error">): string {
  if (!plan.blocker) return plan.error;
  return BLOCKERS[plan.blocker].hint ?? plan.error;
}

export interface TimelineStep<T> {
  step: T;
  /** how many times this step (or this pair of steps) happened in a row */
  repeats: number;
}

/**
 * Consecutive identical attempts ("Analysis started", "Analysis failed", five times) become one entry with a count.
 * Nothing is dropped: the count says how often, the first occurrence keeps its time.
 */
export function compactSteps<T extends { actor: string; action: string; detail: string; status: string }>(steps: T[]): TimelineStep<T>[] {
  const same = (a: T, b: T) => a.actor === b.actor && a.action === b.action && a.detail === b.detail && a.status === b.status;
  const out: TimelineStep<T>[] = [];
  let i = 0;
  while (i < steps.length) {
    // a repeated pair (started/failed), then a repeated single step
    if (i + 3 < steps.length && same(steps[i], steps[i + 2]) && same(steps[i + 1], steps[i + 3])) {
      let n = 1;
      while (i + 2 * n + 1 < steps.length && same(steps[i], steps[i + 2 * n]) && same(steps[i + 1], steps[i + 2 * n + 1])) n++;
      out.push({ step: steps[i], repeats: n }, { step: steps[i + 1], repeats: n });
      i += 2 * n;
      continue;
    }
    let n = 1;
    while (i + n < steps.length && same(steps[i], steps[i + n])) n++;
    out.push({ step: steps[i], repeats: n });
    i += n;
  }
  return out;
}

/** Only actions that can actually help: a missing precondition is never answered with "Try again". */
export function actionsFor(plan: ChangePlan): ChangeAction[] {
  const blocker = plan.blocker || null;
  if (blocker && (plan.status === "blocked" || plan.status === "failed")) {
    const b = BLOCKERS[blocker];
    return [
      ...(b.pickFile ? [{ id: "pick-file" as const, label: "Select an existing file", primary: true }] : []),
      ...(b.open ? [{ id: "open" as const, label: b.open.label, view: b.open.view, primary: !b.pickFile }] : []),
      { id: "choose-kind", label: "Choose another kind of change", primary: !b.pickFile && !b.open },
      { id: "reject", label: "Dismiss" },
    ];
  }
  switch (plan.status) {
    case "awaiting_approval":
      if (isContinuation(plan)) {
        return [
          ...plan.resolution_options.map((r, i) => ({ id: "approve" as const, label: RESOLUTION_LABEL[r] ?? r, resolution: r, primary: i === 0 })),
          { id: "reject", label: "Reject (the code stays out of date)" },
        ];
      }
      if (plan.kind === "code" || (plan.kind === "bug" && plan.resolution_options.length)) {
        return [
          ...plan.resolution_options.map((r, i) => ({ id: "approve" as const, label: RESOLUTION_LABEL[r] ?? r, resolution: r, primary: i === 0 && r !== "defer" })),
          { id: "reject", label: "Reject" },
        ];
      }
      return [
        { id: "approve", label: approveLabel(plan.kind), primary: true },
        { id: "reject", label: "Reject" },
        { id: "reanalyze", label: "Analyse again" },
      ];
    case "awaiting_code_approval": {
      const n = plan.code_changes?.length ?? plan.code_files ?? 0;
      const apply = plan.kind === "edit" ? `Apply the edit${n > 1 ? ` (${n} files)` : ""}` : n ? `Apply ${n} file change${n === 1 ? "" : "s"} and verify` : "Apply and verify";
      if (isContinuation(plan)) {
        return [
          { id: "approve-code", label: apply, primary: true },
          { id: "reject", label: "Reject the code update" },
        ];
      }
      if (plan.applied.length && plan.kind !== "edit") {
        return [
          { id: "approve-code", label: apply, primary: true },
          { id: "reject", label: "Reject and restore requirements & design" },
          { id: "reject-keep", label: "Reject the code, keep requirements & design" },
        ];
      }
      return [
        { id: "approve-code", label: apply, primary: true },
        { id: "reject", label: plan.kind === "edit" ? "Reject" : "Reject the code change" },
      ];
    }
    case "verification_failed":
      return [
        ...(plan.repair_rounds < MAX_REPAIR_ROUNDS ? [{ id: "repair" as const, label: "Diagnose and propose a fix", primary: true }] : []),
        ...(plan.restorable ? [{ id: "restore" as const, label: "Restore the previous state" }] : []),
      ];
    case "completed":
      return plan.restorable ? [{ id: "restore", label: "Restore the previous state" }] : [];
    case "failed":
      // An agent or tool failed (not a missing precondition): retrying can help, and the cache can be bypassed.
      return [
        { id: "reanalyze", label: "Try again", primary: true },
        { id: "reanalyze", label: "Try again without cached answers", fresh: true },
        ...(plan.restorable ? [{ id: "restore" as const, label: "Restore the previous state" }] : []),
        ...(!plan.applied.length ? [{ id: "reject" as const, label: "Dismiss" }] : []),
      ];
    case "conflict":
    case "rejected":
      return [{ id: "reanalyze", label: "Analyse again on the current version" }, ...(plan.restorable ? [{ id: "restore" as const, label: "Restore the previous state" }] : [])];
    default:
      return [];
  }
}

function approveLabel(kind: ChangeKind): string {
  return kind === "requirement" ? "Approve requirement and design changes" : kind === "design" ? "Approve design changes" : "Approve";
}

const list = (items: string[]) => (items.length > 1 ? `${items.slice(0, -1).join(", ")} and ${items.at(-1)}` : items[0] ?? "");

/** What a completed plan actually proves, from what it wrote and what ran. Never "verified" without passing tests. */
export function completionText(plan: ChangePlan): string {
  const v = plan.verification;
  const testsPassed = !!v?.tests_ran && !(v.failed + v.errors);
  const before = v?.preexisting_failures?.length ?? 0;
  // Executed after the change, reused (not re-run, still valid by content) and not run are never mixed up.
  const untested = v?.untested_symbols ?? [];
  const testsLine = v?.tests_ran
    ? testsPassed ? `The tests ran after the change: ${v.passed} passed.${untested.length ? ` That is the regression suite: no test covers the new ${list(untested)} yet.` : ""}`
      : before === v.failed + v.errors ? `The tests ran after the change: ${v.passed} passed; ${before} were already failing before it, no new failure.`
        : `${v.failed + v.errors - before} test(s) fail that passed before.`
    : v?.evidence === "reused"
      ? `Tests not re-run: only comments or formatting changed, so the previous run (${v.passed} passed${v.failed + v.errors ? `, ${v.failed + v.errors} already failing` : ""}, code v${v.code_version}) still applies.`
      : `Behavioural tests were not run${/no tests/i.test(v?.note ?? "") ? " (no tests exist yet)" : ""}.`;
  if (plan.kind === "edit") {
    const checked = v?.files_checked ?? [];
    return `File edit applied${checked.length ? `: ${list(checked)}` : ""}. ${checked.length ? "The changed lines were verified on disk. " : ""}${testsLine}`;
  }
  if (plan.kind === "code" && plan.resolution === "defer") return "Deferred. Nothing was changed; the differences stay listed in Maintenance.";
  if (!plan.applied.length) return plan.kind === "bug" ? "Closed without a code change." : "Closed. Nothing was written.";
  const wroteCode = plan.applied.some((a) => a.startsWith("code") || a.startsWith("tests"));
  const ui = v?.ui_check === "updated" ? ` The page that shows it changed too (${list(v.ui_files_changed ?? [])}).`
    : v?.ui_check === "not_found" ? " Wingman found no file that renders the page: check the visible result yourself." : "";
  if (testsPassed && wroteCode) {
    return `Applied and verified: ${list(plan.applied)}. ${testsLine}${!v?.structural_differences ? " The code matches the design (structure)." : ""}${ui}`;
  }
  return `Applied: ${list(plan.applied)}.${wroteCode ? "" : " No code file was changed."} ${testsLine}${ui}`;
}

/** One plain sentence: what is happening and whether the developer needs to act. */
export function headline(plan: ChangePlan): { text: string; needsYou: boolean } {
  if (plan.blocker && (plan.status === "blocked" || plan.status === "failed")) {
    return { text: `${BLOCKERS[plan.blocker].title}. Nothing was changed.`, needsYou: true };
  }
  switch (plan.status) {
    case "draft":
    case "analyzing":
      return { text: "Wingman is analysing the request. Nothing has been changed.", needsYou: false };
    case "blocked":
      return { text: "Wingman cannot continue with this request yet. Nothing was changed.", needsYou: true };
    case "awaiting_approval":
      if (isContinuation(plan)) {
        return {
          text: `Design v${plan.design_to} is approved, but the code was built from design v${plan.design_from}. Request a focused code proposal for the affected files (one AI call), or keep the code if it already fits. Nothing has been written.`,
          needsYou: true,
        };
      }
      return plan.kind === "code"
        ? { text: "Choose how to resolve the differences. Nothing has been changed yet.", needsYou: true }
        : { text: "The plan is ready for your review. Nothing has been applied yet.", needsYou: true };
    case "awaiting_code_approval":
      return {
        text: isContinuation(plan)
          ? `Design v${plan.design_to} is already approved. Review the code diff that carries the code to it; no file is written until you approve.`
          : plan.kind === "edit"
          ? "Review the edit below. The file is unchanged until you apply it."
          : plan.applied.length
            ? `Step 1 of 2 is approved: ${list(plan.applied)} ${plan.applied.length === 1 ? "is" : "are"} written and authoritative (restorable). Step 2: review the code diff; no file is written until you approve. Rejecting it restores step 1.`
            : "Review the proposed code diff. No file is written until you approve.",
        needsYou: true,
      };
    case "applying":
      return { text: "Applying the approved changes.", needsYou: false };
    case "verifying":
      return { text: plan.kind === "edit" ? "Checking the written file and running the tests that exist." : "Running the tests and the design/code comparison.", needsYou: false };
    case "completed":
      return { text: completionText(plan), needsYou: false };
    case "verification_failed":
      return { text: "Applied, but verification found problems. Repair it or restore the previous state.", needsYou: true };
    case "failed":
      return { text: plan.partial ? "Failed after a partial write. Restore to return to the state before the change." : "Failed before anything was written.", needsYou: true };
    case "conflict":
      // Superseded by a design approved elsewhere: the reason names the plan that is actionable now.
      return isSuperseded(plan)
        ? { text: plan.error || "Superseded by a newer approved design. Nothing of this plan was applied.", needsYou: false }
        : { text: "The project changed since this plan was made, so nothing was applied. Analyse it again.", needsYou: true };
    case "rejected":
      if (isContinuation(plan)) {
        return { text: plan.steps.some((s) => s.action === "Superseded") ? "Superseded: the code was updated another way. Nothing of this plan was applied." : `Rejected. Nothing was written; design v${plan.design_to} stays approved and the code stays marked out of date.`, needsYou: false };
      }
      return { text: "Rejected. " + (plan.applied.length ? `The code was not changed; ${list(plan.applied)} ${plan.applied.length === 1 ? "was" : "were"} kept on purpose, so the code is marked stale. Restore to undo ${plan.applied.length === 1 ? "it" : "them"}.` : "Nothing was applied."), needsYou: plan.applied.length > 0 };
    case "restored":
      return { text: "The state before this change was restored.", needsYou: false };
  }
}

/** The label of a plan's kind; the code update after an Architecture approval has its own. */
export function kindLabel(plan: Pick<ChangePlan, "kind" | "source">): string {
  return isContinuation(plan) ? "Code update for an approved design" : KIND_LABEL[plan.kind];
}

export const KIND_LABEL: Record<ChangeKind, string> = {
  requirement: "Feature or requirement",
  design: "Architecture change",
  edit: "Code edit",
  code: "Reconcile code and design",
  bug: "Bug fix",
  tests: "Test improvement",
};

export const STATUS_TEXT: Record<ChangeStatus, string> = {
  draft: "Recorded",
  analyzing: "Analysing",
  awaiting_approval: "Waiting for your approval",
  applying: "Applying",
  awaiting_code_approval: "Waiting for your approval",
  verifying: "Verifying",
  completed: "Completed",
  verification_failed: "Verification failed",
  failed: "Failed",
  blocked: "Blocked",
  rejected: "Rejected",
  conflict: "Version conflict",
  restored: "Restored",
};

export type StatusTone = "emerald" | "rose" | "amber" | "slate" | "sky";

/** The short status shown in lists: "Completed" is split by what was actually evidenced. */
/** Closed because another path made it obsolete (a newer approved design, a direct reconciliation, a regeneration). */
export function isSuperseded(plan: { steps?: ChangePlan["steps"] }): boolean {
  return (plan.steps ?? []).some((s) => s.action.startsWith("Superseded"));
}

export function statusBadge(plan: Pick<ChangePlan, "status" | "kind" | "verification" | "applied" | "resolution" | "blocker"> & { outcome?: ChangePlan["outcome"]; steps?: ChangePlan["steps"] }): { text: string; tone: StatusTone } {
  if ((plan.status === "conflict" || plan.status === "rejected") && isSuperseded(plan)) return { text: "Superseded", tone: "slate" };
  if (plan.blocker && (plan.status === "failed" || plan.status === "blocked")) return { text: "Blocked", tone: "amber" };
  if (plan.status === "completed") {
    const v = plan.verification;
    if (plan.kind === "code" && plan.resolution === "defer") return { text: "Deferred", tone: "slate" };
    if (!plan.applied.length) return { text: "Closed", tone: "slate" };
    if (plan.outcome?.state === "stale") return { text: "Verification stale", tone: "amber" };
    if (plan.outcome?.state === "partially_verified") return { text: "Partially verified", tone: "sky" };
    if (plan.outcome?.state === "regression_passed" || (v?.untested_symbols?.length && v.tests_ran && !(v.failed + v.errors))) return { text: "Regression passed · new code untested", tone: "sky" };
    if (v?.evidence === "reused") return { text: "Applied · evidence reused", tone: "sky" };
    if (v?.tests_ran && !(v.failed + v.errors)) return { text: "Verified by tests", tone: "emerald" };
    if (v?.tests_ran && (v.preexisting_failures?.length ?? 0) === v.failed + v.errors) return { text: "Applied · no new failures", tone: "sky" };
    return { text: "Applied · not tested", tone: "sky" };
  }
  const s = plan.status;
  const tone: StatusTone = s === "verification_failed" || s === "failed" || s === "conflict" ? "rose"
    : s === "awaiting_approval" || s === "awaiting_code_approval" || s === "blocked" ? "amber" : s === "rejected" || s === "restored" ? "slate" : "sky";
  return { text: STATUS_TEXT[s], tone };
}

export function isActive(status: ChangeStatus): boolean {
  return status === "draft" || status === "analyzing" || status === "applying" || status === "verifying";
}
