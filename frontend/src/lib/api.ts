import type { Alignment, PendingCodeUpdate, RegenerationPreview, TestRegenerationPreview } from "./types-v2";
import type {
  BlueprintResponse,
  ChatContextIn,
  RepairRecord,
  DesignProposal,
  BudgetLimits,
  BudgetResponse,
  ChangeKind,
  ChangeSuggestion,
  ChangePlan,
  CompareResponse,
  EvidenceResponse,
  VerificationResponse,
  AssistAction,
  ChatMessage,
  CodeResponse,
  DeployResponse,
  ImpactResult,
  MaintenanceResponse,
  SandboxStatus,
  TestsResponse,
  DesignResponse,
  Health,
  HistoryEntry,
  ProjectMeta,
  RequirementsDoc,
  RequirementsResponse,
  Trace,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** The request never got an answer (server stopped or restarted, connection lost). Whether a POST reached the server is
 *  unknown, so the message says to reload the state before repeating an action (approvals are idempotent anyway). */
export const UNREACHABLE = "Wingman did not answer (the server stopped, restarted or the connection dropped). Nothing is lost: reload to see the current state before repeating the action.";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

const post = (body?: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body ?? {}) });

export const api = {
  health: () => request<Health>("/api/health"),
  projects: () => request<ProjectMeta[]>("/api/projects"),
  createProject: (name: string, description: string) =>
    request<ProjectMeta>("/api/projects", post({ name, description })),
  project: (id: string) =>
    request<{ meta: ProjectMeta; busy: boolean; pending_questions: boolean; alignment?: Alignment }>(`/api/projects/${id}`),
  chat: (id: string) => request<ChatMessage[]>(`/api/projects/${id}/chat`),
  /** `view: "preview"`: the message was written on Run & Preview; the backend adds the runtime state to the question. */
  /** The context is a hint about what the developer is looking at; the server checks every id against the project. */
  sendMessage: (id: string, text: string, context?: ChatContextIn | null) =>
    request(`/api/projects/${id}/chat`, post({ text, context: context ?? null })),
  designProposals: (id: string) => request<DesignProposal[]>(`/api/projects/${id}/design/proposals`),
  resolveDesignProposal: (id: string, proposalId: string, decision: "accept" | "reject") =>
    request(`/api/projects/${id}/design/proposals/${proposalId}/${decision}`, post()),
  assist: (id: string, action: AssistAction, requirementId: string, text?: string) =>
    request(`/api/projects/${id}/requirements/assist`, post({ action, requirement_id: requirementId, text })),
  reviewRequirements: (id: string) => request(`/api/projects/${id}/requirements/review`, post()),
  resolveSuggestion: (id: string, suggestionId: string, decision: "accept" | "reject") =>
    request<{ version: number | null }>(`/api/projects/${id}/requirements/suggestions/${suggestionId}/${decision}`, post()),
  resolveIssue: (id: string, issueId: string, decision: "accept" | "dismiss") =>
    request<{ version: number | null }>(`/api/projects/${id}/requirements/review/issues/${issueId}/${decision}`, post()),
  answers: (id: string, answers: { question_id: string; answer: string }[]) =>
    request(`/api/projects/${id}/answers`, post({ answers })),
  approve: (id: string, phase: string, overrideReason?: string) =>
    request(`/api/projects/${id}/approve`, post({ phase, override_reason: overrideReason })),
  sandbox: () => request<SandboxStatus>("/api/sandbox"),
  code: (id: string) => request<CodeResponse>(`/api/projects/${id}/code`),
  codeFile: (id: string, path: string) =>
    request<{ path: string; content: string }>(`/api/projects/${id}/code/file?path=${encodeURIComponent(path)}`),
  saveCodeFile: (id: string, path: string, content: string) =>
    request(`/api/projects/${id}/code/file?path=${encodeURIComponent(path)}`, { method: "PUT", body: JSON.stringify({ content }) }),
  generateCode: (id: string, overwrite = false, overrideReason?: string, replaceRepaired = false) =>
    request(`/api/projects/${id}/code/generate`, post({ overwrite, override_reason: overrideReason, replace_repaired: replaceRepaired })),
  /** what a full regeneration would touch (deterministic, before any AI call) */
  regeneratePreview: (id: string) => request<RegenerationPreview>(`/api/projects/${id}/code/regenerate-preview`),
  testsRegeneratePreview: (id: string) => request<TestRegenerationPreview>(`/api/projects/${id}/tests/regenerate-preview`),
  /** create or reuse the tracked code update for the approved design (no AI call) */
  continueDesign: (id: string) => request<{ pending_change: PendingCodeUpdate | null }>(`/api/projects/${id}/changes/continue-design`, post()),
  tests: (id: string) => request<TestsResponse>(`/api/projects/${id}/tests`),
  generateTests: (id: string, overwrite = false) => request(`/api/projects/${id}/tests/generate`, post({ overwrite })),
  runTests: (id: string, force = false) => request(`/api/projects/${id}/tests/run`, post({ force })),
  preflight: (id: string) => request(`/api/projects/${id}/tests/preflight`, post()),
  prepareEnvironment: (id: string) => request(`/api/projects/${id}/tests/environment`, post()),
  declareDependency: (id: string, distribution: string, codeVersion: number) =>
    request(`/api/projects/${id}/tests/dependency`, post({ distribution, code_version: codeVersion })),
  /** groupKeys: only these failure groups (one AI diagnosis of a narrower question); omitted: every failure that ran */
  /** "Fix failing tests with AI": a bounded session; groupKeys limits it to those groups ("Fix this group");
   *  decision answers one group's ambiguity ("code": the test is right, "tests": the application is right) */
  fixTests: (id: string, groupKeys?: string[], decision?: "code" | "tests") =>
    request(`/api/projects/${id}/tests/fix`, post({ group_keys: groupKeys ?? [], decision: decision ?? null })),
  stopFixTests: (id: string) => request(`/api/projects/${id}/tests/fix/stop`, post()),
  diagnose: (id: string, groupKeys?: string[]) => request(`/api/projects/${id}/tests/diagnose`, post({ group_keys: groupKeys ?? [] })),
  /** A repair applies only after a validated improvement; `overrideReason` is the separate, recorded exception. */
  applyProposal: (id: string, overrideReason?: string) =>
    request(`/api/projects/${id}/proposal/apply`, post(overrideReason ? { override_reason: overrideReason } : {})),
  validateProposal: (id: string) => request(`/api/projects/${id}/proposal/validate`, post()),
  rejectProposal: (id: string) => request(`/api/projects/${id}/proposal/reject`, post()),
  repairs: (id: string) => request<RepairRecord[]>(`/api/projects/${id}/repairs`),
  restoreRepair: (id: string, proposalId: string) => request(`/api/projects/${id}/repairs/${proposalId}/restore`, post()),
  rereviewDesign: (id: string) => request(`/api/projects/${id}/design/rereview`, post()),
  deploy: (id: string) => request<DeployResponse>(`/api/projects/${id}/deploy`),
  generateDeploy: (id: string, overrideReason?: string) =>
    request(`/api/projects/${id}/deploy/generate`, post({ override_reason: overrideReason })),
  validateDeploy: (id: string) => request(`/api/projects/${id}/deploy/validate`, post()),
  applyDeployRepair: (id: string, repairId: string) =>
    request(`/api/projects/${id}/deploy/repair/${encodeURIComponent(repairId)}`, post()),
  maintenance: (id: string) => request<MaintenanceResponse>(`/api/projects/${id}/maintenance`),
  scanDrift: (id: string) => request(`/api/projects/${id}/maintenance/scan`, post()),
  reconcile: (id: string, direction: string, accept?: string[]) =>
    request(`/api/projects/${id}/maintenance/reconcile`, post({ direction, accept })),
  changeRequest: (id: string, text: string) => request(`/api/projects/${id}/maintenance/change`, post({ text })),
  impact: (id: string, seeds: string[]) => request<ImpactResult>(`/api/projects/${id}/maintenance/impact`, post({ seeds })),
  propagate: (id: string) => request(`/api/projects/${id}/propagate`, post()),
  repairDesign: (id: string, repairIds: string[]) => request(`/api/projects/${id}/design/repairs`, post({ repair_ids: repairIds })),
  fixDesign: (id: string, groupKeys: string[]) => request(`/api/projects/${id}/design/fix`, post({ group_keys: groupKeys })),
  requirements: (id: string) => request<RequirementsResponse>(`/api/projects/${id}/requirements`),
  saveRequirements: (id: string, doc: RequirementsDoc) =>
    request<{ version: number }>(`/api/projects/${id}/requirements`, { method: "PUT", body: JSON.stringify(doc) }),
  design: (id: string) => request<DesignResponse>(`/api/projects/${id}/design`),
  trace: (id: string) => request<Trace>(`/api/projects/${id}/trace`),
  history: (id: string) => request<HistoryEntry[]>(`/api/projects/${id}/history`),
  activity: (id: string) => request<Record<string, unknown>[]>(`/api/projects/${id}/activity`),
  diagramUrl: (id: string, name: string, version: number) => `/api/projects/${id}/diagrams/${name}.svg?v=${version}`,

  // Change Impact Studio
  changes: (id: string) => request<ChangePlan[]>(`/api/projects/${id}/changes`),
  change: (id: string, changeId: string) => request<ChangePlan>(`/api/projects/${id}/changes/${changeId}`),
  createChange: (id: string, kind: ChangeKind | "auto", text: string, file = "") => request<ChangePlan>(`/api/projects/${id}/changes`, post({ kind, text, file })),
  suggestChange: (id: string, text: string) => request<ChangeSuggestion>(`/api/projects/${id}/changes/suggest?text=${encodeURIComponent(text)}`),
  setFindingStatus: (id: string, findingId: string, status: "accepted" | "open", reason = "") =>
    request(`/api/projects/${id}/design/findings/${findingId}`, post({ status, reason })),
  retargetChange: (id: string, changeId: string, kind: ChangeKind, file = "") => request(`/api/projects/${id}/changes/${changeId}/retarget`, post({ kind, file })),
  reanalyzeChange: (id: string, changeId: string, fresh = false) => request(`/api/projects/${id}/changes/${changeId}/analyze`, post({ fresh })),
  approveChange: (id: string, changeId: string, resolution?: string) =>
    request(`/api/projects/${id}/changes/${changeId}/approve`, post({ resolution: resolution ?? null })),
  approveChangeCode: (id: string, changeId: string) => request(`/api/projects/${id}/changes/${changeId}/approve-code`, post()),
  rejectChange: (id: string, changeId: string, keepApplied = false) =>
    request<{ status: string }>(`/api/projects/${id}/changes/${changeId}/reject`, post({ keep_applied: keepApplied })),
  restoreChange: (id: string, changeId: string) => request(`/api/projects/${id}/changes/${changeId}/restore`, post()),
  repairChange: (id: string, changeId: string) => request(`/api/projects/${id}/changes/${changeId}/repair`, post()),

  // Verification, blueprint, evidence
  verification: (id: string) => request<VerificationResponse>(`/api/projects/${id}/verification`),
  runMutation: (id: string, limit = 10) => request(`/api/projects/${id}/verification/mutation`, post({ limit })),
  classifyMutant: (id: string, mutantId: string, verdict: "equivalent" | "gap", reason: string) =>
    request(`/api/projects/${id}/verification/mutation/${mutantId}`, post({ verdict, reason })),
  blueprint: (id: string) => request<BlueprintResponse>(`/api/projects/${id}/blueprint`),
  compare: (id: string, artefact: "requirements" | "design", a: number, b: number) =>
    request<CompareResponse>(`/api/projects/${id}/compare?artefact=${artefact}&a=${a}&b=${b}`),
  evidence: (id: string) => request<EvidenceResponse>(`/api/projects/${id}/evidence`),

  // LLM budget and cache
  budget: (id: string) => request<BudgetResponse>(`/api/projects/${id}/budget`),
  saveBudget: (id: string, limits: Partial<BudgetLimits>) =>
    request<BudgetResponse>(`/api/projects/${id}/budget`, { method: "PUT", body: JSON.stringify(limits) }),
  clearCache: (id: string) => request<{ removed: number }>(`/api/projects/${id}/llm-cache/clear`, post()),
  cacheSummary: (id: string) => request<import("./types-evidence").CacheSummary>(`/api/projects/${id}/llm-cache`),
  fallback: (id: string) => request<import("./types-evidence").FallbackView>(`/api/projects/${id}/fallback`),
  setFallbackPolicy: (id: string, policy: import("./types-evidence").FallbackPolicy) =>
    request<import("./types-evidence").FallbackView>(`/api/projects/${id}/fallback`, { method: "PUT", body: JSON.stringify({ policy }) }),
  allowFallbackOnce: (id: string, model: string) =>
    request<import("./types-evidence").FallbackView>(`/api/projects/${id}/fallback/consent`, post({ model })),
  showcases: () => request<import("./types-v2").ShowcaseResult[]>("/api/showcases"),
};
