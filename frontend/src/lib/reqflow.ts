import type { Clarifications, PhaseStatus } from "./types";

export type StepId = "describe" | "clarify" | "review" | "approve";
export type StepState = "done" | "current" | "upcoming" | "skipped";
export type Stage = "understanding" | "clarify" | "drafting" | "review" | "reopened" | "approved" | "failed";

export interface FlowStep {
  id: StepId;
  label: string;
  state: StepState;
}

export interface Flow {
  stage: Stage;
  steps: FlowStep[];
}

export interface FlowInput {
  status: PhaseStatus;
  note: string;
  hasDoc: boolean;
  pendingQuestions: boolean;
  clarifications: Clarifications | null;
}

/** The four steps inside P1, derived from stored state only (phase status, questions, document). */
export function reqFlow(input: FlowInput): Flow {
  const rounds = input.clarifications?.rounds ?? [];
  const asked = rounds.some((r) => r.questions.length > 0);

  let stage: Stage;
  if (input.status === "failed") stage = "failed";
  else if (input.hasDoc && input.status === "approved") stage = "approved";
  else if (input.hasDoc && /after approval/i.test(input.note)) stage = "reopened";
  else if (input.hasDoc) stage = "review";
  else if (input.pendingQuestions) stage = "clarify";
  else if (rounds.length > 0) stage = "drafting";
  else stage = "understanding";

  const at = { understanding: 0, clarify: 1, drafting: 2, review: 2, reopened: 2, approved: 4, failed: -1 }[stage];
  const state = (index: number, skipped = false): StepState => (skipped ? "skipped" : at === -1 ? (index === 0 ? "done" : "upcoming") : index < at ? "done" : index === at ? "current" : "upcoming");

  const steps: FlowStep[] = [
    { id: "describe", label: "Understand your idea", state: state(0) },
    { id: "clarify", label: "Clarify details", state: state(1, !asked && (input.hasDoc || rounds.length > 0)) },
    { id: "review", label: "Review requirements", state: state(2) },
    { id: "approve", label: "Approve and continue", state: stage === "approved" ? "done" : "upcoming" },
  ];
  // While drafting, step 3 is the active one even though the document is not there yet.
  return { stage, steps };
}
