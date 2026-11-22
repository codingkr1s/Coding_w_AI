// What the Change Studio shows for a plan: where it is in the flow, what the developer can do, and one sentence that
// says what is going on. Derived only from the plan's persisted status.
import type { ChangeKind, ChangePlan, ChangeStatus } from "./types";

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
  | { id: "reanalyze"; label: string; fresh?: boolean }
  | { id: "repair"; label: string; primary?: boolean }
  | { id: "restore"; label: string };

const RESOLUTION_LABEL: Record<string, string> = {
  code_to_design: "Update the design from the code",
  design_to_code: "Update the code to match the design",
  defer: "Defer (keep the differences listed)",
  close: "Close the report without a code change",
};

export const MAX_REPAIR_ROUNDS = 2;

export function actionsFor(plan: ChangePlan): ChangeAction[] {
  switch (plan.status) {
    case "awaiting_approval":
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
      return [
        { id: "approve-code", label: n ? `Apply ${n} file change${n === 1 ? "" : "s"} and verify` : "Apply and verify", primary: true },
        { id: "reject", label: "Reject the code change" },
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
      return [
        { id: "reanalyze", label: "Try again" },
        { id: "reanalyze", label: "Try again without cached answers", fresh: true },
        ...(plan.restorable ? [{ id: "restore" as const, label: "Restore the previous state" }] : []),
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

/** One plain sentence: what is happening and whether the developer needs to act. */
export function headline(plan: ChangePlan): { text: string; needsYou: boolean } {
  switch (plan.status) {
    case "draft":
    case "analyzing":
      return { text: "Wingman is analysing the request. Nothing has been changed.", needsYou: false };
    case "awaiting_approval":
      return plan.kind === "code"
        ? { text: "Choose how to resolve the differences. Nothing has been changed yet.", needsYou: true }
        : { text: "The plan is ready for your review. Nothing has been applied yet.", needsYou: true };
    case "awaiting_code_approval":
      return {
        text: plan.applied.length
          ? "Requirements and design are applied. Review the code diff; the code is unchanged until you approve."
          : "Review the proposed code diff. No file is written until you approve.",
        needsYou: true,
      };
    case "applying":
      return { text: "Applying the approved changes.", needsYou: false };
    case "verifying":
      return { text: "Running the tests and the design/code comparison.", needsYou: false };
    case "completed":
      return { text: plan.verification?.tests_ran ? "Applied and verified: the tests pass and the code matches the design." : "Applied. " + (plan.verification?.note || ""), needsYou: false };
    case "verification_failed":
      return { text: "Applied, but verification found problems. Repair it or restore the previous state.", needsYou: true };
    case "failed":
      return { text: plan.partial ? "Failed after a partial write. Restore to return to the state before the change." : "Failed before anything was written.", needsYou: true };
    case "conflict":
      return { text: "The project changed since this plan was made, so nothing was applied. Analyse it again.", needsYou: true };
    case "rejected":
      return { text: "Rejected. " + (plan.applied.length ? "The parts applied before stay; restore to undo them." : "Nothing was applied."), needsYou: false };
    case "restored":
      return { text: "The state before this change was restored.", needsYou: false };
  }
}

export const KIND_LABEL: Record<ChangeKind, string> = {
  requirement: "Requirement or feature",
  design: "Design change",
  code: "Code ↔ design reconciliation",
  bug: "Bug report",
  tests: "Test improvement",
};

export const STATUS_TEXT: Record<ChangeStatus, string> = {
  draft: "Recorded",
  analyzing: "Analysing",
  awaiting_approval: "Waiting for your approval",
  applying: "Applying",
  awaiting_code_approval: "Code diff waiting for approval",
  verifying: "Verifying",
  completed: "Completed",
  verification_failed: "Verification failed",
  failed: "Failed",
  rejected: "Rejected",
  conflict: "Version conflict",
  restored: "Restored",
};

export function isActive(status: ChangeStatus): boolean {
  return status === "draft" || status === "analyzing" || status === "applying" || status === "verifying";
}
