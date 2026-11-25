// The single, deterministic presentation layer. Every screen asks this module what to show: the display status of a
// phase, the one next action, what the assistant may suggest, and which chat messages belong to the current context.
// Inputs are persisted backend state (ProjectMeta, busy flag, loaded artefacts). No LLM, no guessing: when something
// cannot be derived, the answer says so.
import type { ChatMessage, PhaseId, PhaseState, ProjectMeta } from "./types";

// ------------------------------------------------------------------ status vocabulary

export type DisplayStatus =
  | "not_started"
  | "ready"
  | "working"
  | "needs_input"
  | "needs_review"
  | "approved"
  | "approved_unverified"
  | "out_of_date"
  | "failed"
  | "blocked";

export interface DisplayMeta {
  label: string;
  tone: "neutral" | "info" | "accent" | "warning" | "success" | "danger";
  hint: string;
}

export const DISPLAY: Record<DisplayStatus, DisplayMeta> = {
  not_started: { label: "Not started", tone: "neutral", hint: "Waits for the previous phase." },
  ready: { label: "Ready to start", tone: "info", hint: "Nothing is running. You can start this step." },
  working: { label: "Working", tone: "accent", hint: "An agent is working on this right now." },
  needs_input: { label: "Needs your input", tone: "warning", hint: "Wingman is waiting for your answers." },
  needs_review: { label: "Needs your review", tone: "warning", hint: "Ready for you to review and approve." },
  approved: { label: "Approved", tone: "success", hint: "You approved this version." },
  approved_unverified: { label: "Approved · not verified", tone: "warning", hint: "You approved the configuration, but there is no successful container start for the current code." },
  out_of_date: { label: "Out of date", tone: "danger", hint: "Something it was built from has changed." },
  failed: { label: "Failed", tone: "danger", hint: "The last step failed. Open it to see why and retry." },
  blocked: { label: "Blocked", tone: "warning", hint: "It cannot continue until a precondition is met." },
};

export const PHASES: { id: PhaseId; code: string; label: string; view: string }[] = [
  { id: "requirements", code: "P1", label: "Requirements", view: "requirements" },
  { id: "design", code: "P2", label: "Design", view: "design" },
  { id: "refinement", code: "P3", label: "Refinement", view: "review" },
  { id: "code", code: "P4", label: "Code", view: "code" },
  { id: "tests", code: "P5", label: "Tests", view: "tests" },
  { id: "deploy", code: "P6", label: "Deployment", view: "deploy" },
  { id: "maintenance", code: "P7", label: "Maintenance", view: "maintenance" },
];

export function phaseLabel(id: PhaseId): string {
  return PHASES.find((p) => p.id === id)!.label;
}

/** The backend writes "active" both for "an agent works" and for "ready / waiting". The note says which; this is the
 *  only place that reads it. */
export function classifyNote(note: string): "ready" | "answers" | "watching" | "other" {
  if (/^ready/i.test(note)) return "ready";
  if (/waiting for your answers/i.test(note)) return "answers";
  if (/^watching/i.test(note)) return "watching";
  return "other";
}

export interface Runtime {
  busy: boolean;
  /** phase of the running job ("" or undefined when the job is not tied to a phase) */
  jobPhase?: string;
  /** is the deployment verified for the current code (alignment.deployment.verified); undefined = no deployment yet */
  deployVerified?: boolean;
}

export function displayStatus(id: PhaseId, state: PhaseState, run: Runtime, all?: Record<PhaseId, PhaseState>): DisplayStatus {
  if (id === "refinement" && all) {
    // Refinement is the review of the design: it shares the design's state unless the design is approved.
    const design = all.design;
    if (design.status === "approved") return state.status === "stale" ? "out_of_date" : "approved";
    return displayStatus("design", design, run);
  }
  switch (state.status) {
    case "locked":
      return "not_started";
    case "review":
      return "needs_review";
    case "approved":
      return "approved";
    case "stale":
      return "out_of_date";
    case "failed":
      return "failed";
    case "blocked":
      return "blocked";
    case "active": {
      const kind = classifyNote(state.note);
      if (kind === "answers") return run.busy ? "working" : "needs_input";
      if (kind === "watching") return "approved";
      if (run.busy && (run.jobPhase === id || (!run.jobPhase && kind === "other"))) return "working";
      return "ready";   // nothing of this phase is running: say so, never "in progress"
    }
  }
}

export function phaseStatuses(meta: ProjectMeta, run: Runtime): Record<PhaseId, DisplayStatus> {
  const out = {} as Record<PhaseId, DisplayStatus>;
  for (const p of PHASES) out[p.id] = displayStatus(p.id, meta.phases[p.id], run, meta.phases);
  // Approving the deployment configuration is not evidence that it runs: without a verified container start for the
  // current code the phase says so.
  if (out.deploy === "approved" && run.deployVerified === false) out.deploy = "approved_unverified";
  return out;
}

// ------------------------------------------------------------------ next action

export interface Context extends Runtime {
  meta: ProjectMeta;
  busyLabel?: string;
  pendingChanges?: number;
  /** blocking design deviations in the current code (Code view knows them; others may omit) */
  codeBlocking?: number;
  /** blocking design-review findings and their root causes (from the design's grouped review) */
  designBlocking?: { findings: number; causes: number };
}

export interface NextAction {
  kind: "working" | "fix" | "changes" | "issues" | "input" | "review" | "stale" | "start" | "done";
  title: string;
  detail: string;
  view: string;
  cta: string | null;
  needsYou: boolean;
  phase?: PhaseId;
}

const REVIEW: Partial<Record<PhaseId, [string, string, string]>> = {
  requirements: ["Your requirements are ready for review", "Review them before the architecture is generated.", "Review requirements"],
  design: ["Your architecture is ready for review", "Check the UML design and its review findings, then approve it.", "Review design"],
  code: ["The generated code is ready for review", "Approve it to let the Tester derive tests from the requirements.", "Review code"],
  tests: ["Test results are ready", "Approve them to prepare the deployment.", "Review tests"],
  deploy: ["The deployment is ready for review", "Approve it to switch to maintenance.", "Review deployment"],
};

const READY: Partial<Record<PhaseId, [string, string, string]>> = {
  code: ["Your architecture is approved", "You can now generate the implementation from it.", "Go to code generation"],
  tests: ["The code is approved", "You can now generate tests from the requirements.", "Go to testing"],
  deploy: ["The tests are approved", "You can now prepare the deployment.", "Go to deployment"],
};

const STALE: Partial<Record<PhaseId, [string, string]>> = {
  design: ["The requirements changed after the design was made", "Update design"],
  code: ["The design changed after the code was generated", "Update code"],
  tests: ["The code changed after the tests ran", "Run tests again"],
  deploy: ["The application changed since its last deployment validation", "Validate again"],
};

export function nextAction(ctx: Context): NextAction {
  const statuses = phaseStatuses(ctx.meta, ctx);
  const order: PhaseId[] = ["requirements", "design", "code", "tests", "deploy", "maintenance"];
  const view = (id: PhaseId) => PHASES.find((p) => p.id === id)!.view;
  if (ctx.busy) {
    const phase = order.find((id) => statuses[id] === "working");
    return { kind: "working", title: ctx.busyLabel ? capitalise(ctx.busyLabel) : "Wingman is working", detail: "Results appear as soon as they are ready. You can keep reading meanwhile.", view: phase ? view(phase) : "overview", cta: null, needsYou: false, phase };
  }
  const failure = ctx.meta.last_failure;
  if (failure) {
    // The backend classified why the last job failed: say that, and the one way forward.
    const where = (failure.phase && PHASES.find((p) => p.id === failure.phase)?.view) || "activity";
    // budget and fallback decisions are made in the AI budget panel (Activity & budget)
    const budget = failure.category === "budget" || failure.category === "fallback_offer";
    return { kind: "fix", title: failure.title, detail: failure.recovery, view: budget ? "activity" : where,
      cta: failure.category === "fallback_offer" ? "Decide on the fallback" : budget ? "Open Activity & budget" : where === "activity" ? "Open Activity" : `Open ${phaseLabel(failure.phase as PhaseId)}`,
      needsYou: true, phase: (failure.phase || undefined) as PhaseId | undefined };
  }
  for (const id of order) {
    if (statuses[id] === "failed" || statuses[id] === "blocked") {
      const note = ctx.meta.phases[id].note;
      return { kind: "fix", title: `${phaseLabel(id)} ${statuses[id] === "failed" ? "failed" : "is blocked"}`, detail: note || "Open it to see what happened.", view: view(id), cta: `Open ${phaseLabel(id)}`, needsYou: true, phase: id };
    }
  }
  if (ctx.pendingChanges) {
    return { kind: "changes", title: ctx.pendingChanges === 1 ? "A change is waiting for your review" : `${ctx.pendingChanges} changes are waiting for your review`, detail: "Nothing has been applied yet.", view: "changes", cta: "Review changes", needsYou: true };
  }
  if (statuses.design === "needs_review" && ctx.designBlocking?.findings) {
    const { findings, causes } = ctx.designBlocking;
    return { kind: "issues", title: `The design has ${findings} blocking issue${findings === 1 ? "" : "s"}${causes !== findings ? ` from ${causes} root cause${causes === 1 ? "" : "s"}` : ""}`, detail: "Resolve them before approving the architecture; some can be repaired without an AI call.", view: "review", cta: "Resolve design issues", needsYou: true, phase: "design" };
  }
  if (statuses.code === "needs_review" && ctx.codeBlocking) {
    return { kind: "issues", title: `${ctx.codeBlocking} issue${ctx.codeBlocking === 1 ? "" : "s"} must be resolved before the code can be approved`, detail: "The code does not match the approved architecture yet.", view: "code", cta: "Review issues", needsYou: true, phase: "code" };
  }
  for (const id of order) {
    const s = statuses[id];
    if (s === "needs_input") return { kind: "input", title: "The Analyst needs your answers", detail: "A few decisions shape the requirements.", view: view(id), cta: "Answer questions", needsYou: true, phase: id };
    if (s === "needs_review" && REVIEW[id]) {
      const [title, detail, cta] = REVIEW[id]!;
      return { kind: "review", title, detail, view: view(id), cta, needsYou: true, phase: id };
    }
    if (s === "out_of_date" && STALE[id]) {
      const [title, cta] = STALE[id]!;
      return { kind: "stale", title, detail: ctx.meta.phases[id].note || "Bring it up to date before relying on it.", view: view(id), cta, needsYou: true, phase: id };
    }
    if (s === "ready" && READY[id]) {
      const [title, detail, cta] = READY[id]!;
      return { kind: "start", title, detail, view: view(id), cta, needsYou: true, phase: id };
    }
  }
  if (statuses.deploy === "approved_unverified") {
    return { kind: "stale", title: "The deployment is approved but not verified", detail: "No successful container start exists for the current code. Run the deployment checks (build and start, no AI call).", view: "deploy", cta: "Verify the deployment", needsYou: true, phase: "deploy" };
  }
  if (statuses.requirements !== "approved") {
    return { kind: "working", title: "Requirements are being prepared", detail: "Open Requirements to follow the progress.", view: "requirements", cta: "Open requirements", needsYou: false, phase: "requirements" };
  }
  return { kind: "done", title: "All phases are approved", detail: "Describe a change or a bug, and Wingman shows its impact before anything is applied.", view: "changes", cta: "Request a change", needsYou: false };
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// ------------------------------------------------------------------ generation of an artefact (code, tests, ...)

export type GenerationStage = "blocked" | "ready" | "running" | "done" | "failed" | "interrupted";

export interface GenerationState {
  stage: GenerationStage;
  title: string;
  detail: string;
}

/**
 * The one answer every screen gives about generating an artefact. Inputs: the phase state, whether this phase's job
 * runs right now (busy + the persisted job), and whether a result exists. The backend writes "active" both for
 * "ready" and for "working", so the running job decides, never the phase status alone.
 */
export function generationState(input: {
  /** the phase that produces the artefact, e.g. "code" */
  id: string;
  phase: PhaseState;
  busy: boolean;
  jobPhase?: string;
  busyLabel?: string;
  /** the label of the job that produces this artefact, e.g. "generating code" */
  jobLabel: RegExp;
  hasResult: boolean;
  prerequisiteMet: boolean;
  noun: string;
}): GenerationState {
  const { id, phase, busy, jobPhase, busyLabel = "", jobLabel, hasResult, prerequisiteMet, noun } = input;
  const running = busy && (jobLabel.test(busyLabel) || jobPhase === id);
  if (running) return { stage: "running", title: `Generating your ${noun}`, detail: "Results appear here as soon as they are ready. You can keep working meanwhile." };
  if (phase.status === "failed") {
    return /^interrupted/i.test(phase.note)
      ? { stage: "interrupted", title: "Generation interrupted — review the current state", detail: hasResult ? `The previous ${noun} is unchanged; the interrupted run saved nothing.` : "The interrupted run saved nothing. Generate again to start over." }
      : { stage: "failed", title: `${capitalise(noun)} generation failed`, detail: phase.note || "The last attempt failed." };
  }
  if (hasResult) return { stage: "done", title: `${capitalise(noun)} ready for review`, detail: "" };
  if (!prerequisiteMet) return { stage: "blocked", title: "Approve the design first", detail: "" };
  return { stage: "ready", title: `Ready to generate ${noun}`, detail: "" };
}

// ------------------------------------------------------------------ assistant

export interface Suggestion {
  label: string;
  /** text sent to the agents; a trailing "…" means: prefill the input instead of sending */
  text: string;
}

const ELEMENT_NOUN: Record<string, string> = { class: "class", component: "component", actor: "actor", node: "deployment node", file: "file", code: "code element" };

/** A readable name for a selected element: "class BookService", "UC-3", "REQ-2". */
export function elementLabel(ref: string): string {
  const [kind, name] = ref.includes(":") ? [ref.split(":")[0], ref.slice(ref.indexOf(":") + 1)] : ["", ref];
  return kind && ELEMENT_NOUN[kind] ? `${ELEMENT_NOUN[kind]} ${name}` : name;
}

/**
 * Suggestions only where they add something the screen does not show: about the element the developer selected.
 * No generic questions, never approvals or generation (those belong to the screens' gates), nothing while busy.
 * A suggestion is only sent when the developer clicks it (an explicit AI request).
 */
/** Questions that fit the screen (no duplicate of its own buttons: these only ask the agents to explain). */
const VIEW_QUESTIONS: Record<string, (meta: ProjectMeta) => Suggestion[]> = {
  tests: (meta) => (meta.versions.testrun ?? 0) ? [
    ...(meta.phases.tests.status === "failed" ? [{ label: "Explain the failing tests", text: "Explain the current test failures: which causes are shared, and what evidence supports each one." }] : []),
    { label: "What is not verified yet?", text: "Which requirements and acceptance criteria have no passing test evidence, and why?" },
  ] : [],
  deploy: (meta) => (meta.versions.deploy ?? 0) ? [
    ...(meta.phases.deploy.status === "failed" ? [{ label: "Why did the deployment fail?", text: "Explain why the last deployment check failed, using the recorded check output." }] : []),
    { label: "How do I run it?", text: "How do I build and run this application with the generated deployment files?" },
  ] : [],
  // Run & Preview: questions about using the running application. Opening the page asks nothing (no AI call); the
  // runtime state goes with the question only when the developer sends one.
  preview: (meta) => (meta.versions.deploy ?? 0) ? [
    { label: "How do I use this application?", text: "How do I use this application in Run & Preview? Which commands or pages does it offer?" },
    { label: "Why did the last command fail?", text: "Why did the last command in Run & Preview fail, and what should I run instead?" },
    { label: "Why does the preview not start?", text: "Why does the application not start in Run & Preview, and how do I fix it?" },
  ] : [],
  // Answered from the real artefacts: the open source file, the stored drift scan, the recorded costs.
  code: (meta) => (meta.versions.code ?? 0) ? [{ label: "Explain the open file", text: "Explain the open source file: what it is responsible for, how it works, and which design element it implements." }] : [],
  maintenance: (meta) => (meta.versions.code ?? 0) ? [{ label: "Explain the drift", text: "Explain the differences between the design and the code that the last drift scan found, and the ways to resolve them." }] : [],
  activity: (meta) => meta.cost?.calls ? [{ label: "What has this cost?", text: "What has this project cost so far in AI calls and money, and which agents used the most?" }] : [],
  blueprint: (meta) => (meta.versions.code ?? 0) ? [{ label: "Explain the statuses", text: "Explain what the Blueprint statuses mean for this project right now, and what is stale or unverified." }] : [],
  verify: (meta) => (meta.versions.testrun ?? 0) ? [{ label: "Biggest verification gap?", text: "What is the biggest gap in the verification evidence of this project, and what would close it?" }] : [],
};

export function assistantSuggestions(view: string, meta: ProjectMeta, run: Runtime, selected?: string | null): Suggestion[] {
  if (run.busy) return [];
  if (!selected) return VIEW_QUESTIONS[view]?.(meta) ?? [];
  if (!(meta.versions.design ?? 0)) return [];
  if (/^REQ-\d+$/.test(selected) || selected.startsWith("test:")) return [];   // requirements have their own focus panel
  const label = elementLabel(selected);
  return [{ label: `Explain ${label}`, text: `Explain ${label} (${selected}): what it is responsible for and why it is designed this way.` }];
}

const AGENT_PHASE: Record<string, PhaseId> = {
  analyst: "requirements",
  architect: "design",
  reviewer: "design",
  engineer: "code",
  tester: "tests",
  devops: "deploy",
  maintainer: "maintenance",
};

const VIEW_PHASES: Record<string, PhaseId[]> = {
  requirements: ["requirements"],
  design: ["design", "refinement"],
  review: ["design", "refinement"],
  code: ["code"],
  tests: ["tests"],
  verify: ["tests", "code"],
  deploy: ["deploy"],
  preview: ["deploy"],
  maintenance: ["maintenance", "code"],
  changes: ["maintenance"],
};

/** The phase a chat message belongs to, from its agent and payload (null when it cannot be told). */
export function messagePhase(m: ChatMessage): PhaseId | null {
  if (m.payload?.change_id) return "maintenance";
  const artefact = m.payload?.artefact as string | undefined;
  if (artefact === "requirements" || artefact === "clarifications") return "requirements";
  if (artefact === "design" || artefact === "review") return "design";
  if (artefact === "code") return "code";
  if (artefact === "tests" || artefact === "testrun" || artefact === "proposal" || artefact === "mutation") return "tests";
  if (artefact === "deploy") return "deploy";
  if (artefact === "drift") return "maintenance";
  return AGENT_PHASE[m.agent] ?? null;
}

/** Messages relevant to the current view; the developer's own messages stay when they sit between relevant ones. */
export function contextMessages(messages: ChatMessage[], view: string): ChatMessage[] {
  const phases = VIEW_PHASES[view];
  if (!phases) return messages;
  const keep = messages.map((m) => {
    const p = messagePhase(m);
    return p !== null && phases.includes(p);
  });
  return messages.filter((m, i) => keep[i] || (m.role === "developer" && (keep[i + 1] || keep[i - 1])));
}

/** System status lines (progress notices, approvals, hand-offs, change states). They are recorded in Activity and in
 *  the Change Studio; in the conversation they are hidden unless the developer asks to see them. */
export function isStatusMessage(m: ChatMessage): boolean {
  if (m.role !== "system") return false;
  if (typeof m.payload?.change_id === "string") return true;          // the Change Studio shows the change's state
  return m.kind !== "error";                                         // a failure the developer must see stays
}

/** The conversation: questions, answers, proposals and failures. Status lines only on request. Nothing is deleted. */
export function conversation(messages: ChatMessage[], showStatus: boolean): { shown: ChatMessage[]; hidden: number } {
  const all = dedupeConsecutive(messages);
  if (showStatus) return { shown: all, hidden: 0 };
  const shown = all.filter((m) => !isStatusMessage(m));
  return { shown, hidden: all.length - shown.length };
}

/** Drop exact consecutive repeats (same agent, same text): they carry no new information. */
export function dedupeConsecutive(messages: ChatMessage[]): ChatMessage[] {
  return messages.filter((m, i) => i === 0 || !(messages[i - 1].agent === m.agent && messages[i - 1].text === m.text));
}

// ------------------------------------------------------------------ provenance

export type Provenance = "real" | "mock" | "mixed" | "none";

/** Which model produced an artefact, from the recorded LLM events of the tasks that produce it. */
export function provenance(calls: { task: string; model: string; status: string }[], taskPrefix: string | string[]): Provenance {
  const prefixes = Array.isArray(taskPrefix) ? taskPrefix : [taskPrefix];
  const relevant = calls.filter((c) => c.status === "ok" && prefixes.some((p) => c.task.startsWith(p)));
  if (!relevant.length) return "none";
  const mock = relevant.filter((c) => c.model.startsWith("mock:")).length;
  return mock === 0 ? "real" : mock === relevant.length ? "mock" : "mixed";
}
