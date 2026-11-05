import type { PhaseId, PhaseState, ProjectMeta } from "./types";

export const PHASE_META: { id: PhaseId; code: string; label: string; view: string; purpose: string }[] = [
  { id: "requirements", code: "P1", label: "Requirements", view: "requirements", purpose: "Clarify the idea and agree on testable requirements." },
  { id: "design", code: "P2", label: "Design", view: "design", purpose: "UML design generated from the approved requirements." },
  { id: "refinement", code: "P3", label: "Refinement", view: "review", purpose: "Review findings and refine the design." },
  { id: "code", code: "P4", label: "Code", view: "code", purpose: "Code generated from the approved design." },
  { id: "tests", code: "P5", label: "Tests", view: "tests", purpose: "Tests derived from requirements, run in a sandbox." },
  { id: "deploy", code: "P6", label: "Deployment", view: "deploy", purpose: "Container files, built and started for real." },
  { id: "maintenance", code: "P7", label: "Maintenance", view: "maintenance", purpose: "Change requests, drift and reconciliation." },
];

export type AttentionKind = "answer" | "approve" | "fix" | "stale" | "start" | "working" | "done";

export interface Attention {
  kind: AttentionKind;
  phase: PhaseId;
  title: string;
  detail: string;
  view: string;
  /** true when the person has to act (not the agents) */
  needsYou: boolean;
}

const APPROVE_LABEL: Partial<Record<PhaseId, string>> = {
  requirements: "Review and approve the requirements",
  design: "Review and approve the design",
  code: "Review and approve the generated code",
  tests: "Review the test results",
  deploy: "Check and approve the deployment",
};

const view = (id: PhaseId) => PHASE_META.find((p) => p.id === id)!.view;

/** The single most useful next step, derived only from stored phase states. */
export function attentionFor(meta: ProjectMeta): Attention {
  const phases = meta.phases;
  const order: PhaseId[] = ["requirements", "design", "code", "tests", "deploy", "maintenance"];

  for (const id of order) {
    const p: PhaseState = phases[id];
    if (p.status === "failed" || p.status === "blocked") {
      return { kind: "fix", phase: id, title: p.status === "failed" ? "A step failed" : "A step is blocked", detail: p.note || "Open the phase for details.", view: view(id), needsYou: true };
    }
  }
  for (const id of order) {
    const p = phases[id];
    if (p.status === "active" && /waiting for your answers/i.test(p.note)) {
      return { kind: "answer", phase: id, title: "The Analyst needs your answers", detail: "A few questions decide what the requirements say.", view: view(id), needsYou: true };
    }
    if (p.status === "review") {
      return { kind: "approve", phase: id, title: APPROVE_LABEL[id] ?? "Review this phase", detail: p.note || "Nothing moves on until you approve.", view: view(id), needsYou: id !== "maintenance" };
    }
    if (p.status === "stale") {
      return { kind: "stale", phase: id, title: `${PHASE_META.find((m) => m.id === id)!.label} is out of date`, detail: p.note || "An earlier artefact changed.", view: view(id), needsYou: true };
    }
    if (p.status === "active") {
      const ready = /^ready|^watching/i.test(p.note);
      return { kind: ready ? "start" : "working", phase: id, title: ready ? p.note || "Ready to start" : p.note || "Agents are working", detail: ready ? "Start it from the phase page." : "Wingman is working on this step.", view: view(id), needsYou: ready };
    }
  }
  return { kind: "done", phase: "maintenance", title: "All phases approved", detail: "Use Maintenance for changes and drift checks.", view: "maintenance", needsYou: false };
}

/** 0..7: how many of the seven phases are approved (refinement is approved together with design). */
export function approvedCount(meta: ProjectMeta): number {
  return PHASE_META.filter((p) => meta.phases[p.id].status === "approved").length;
}

export const STATUS_LABEL: Record<string, string> = {
  locked: "Not started",
  active: "In progress",
  review: "Needs your approval",
  approved: "Approved",
  stale: "Out of date",
  failed: "Failed",
  blocked: "Blocked",
};
