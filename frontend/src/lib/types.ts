// Mirrors the Pydantic models in backend/wingman/models.
import type { OperationEvent, ToolEvent } from "./types-v2";

export * from "./types-v2";

export type PhaseId = "requirements" | "design" | "refinement" | "code" | "tests" | "deploy" | "maintenance";
export type PhaseStatus = "locked" | "active" | "review" | "approved" | "stale" | "failed" | "blocked";

export interface PhaseState {
  status: PhaseStatus;
  updated_at: number;
  note: string;
}

export interface CostMeter {
  usd: number;
  input_tokens: number;
  output_tokens: number;
  calls: number;
  cached?: number;
  uncertain?: boolean;
}

export interface ProjectMeta {
  id: string;
  name: string;
  description: string;
  created_at: number;
  phases: Record<PhaseId, PhaseState>;
  cost: CostMeter;
  versions: Record<string, number>;
  approved_versions: Record<string, number>;
  basis: Record<string, number>;
  /** the background job in flight (persisted by the backend); phase is "" for jobs not tied to one phase */
  job?: { label: string; phase: string; op?: string } | null;
  /** why the last background job failed (classified by the backend), until the same step succeeds */
  last_failure?: JobFailure | null;
}

export interface ChatMessage {
  id: string;
  ts: number;
  role: "developer" | "agent" | "system";
  agent: string;
  kind: string;
  text: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload: Record<string, any>;
}

// --- requirements -----------------------------------------------------------

export interface ClarifyingQuestion {
  id: string;
  question: string;
  why: string;
  options: string[];
  default: string;
}

export interface Answer {
  question_id: string;
  question: string;
  answer: string;
  used_default: boolean;
}

export interface Clarifications {
  rounds: { understanding: string; questions: ClarifyingQuestion[]; answers: Answer[] }[];
}

export interface Requirement {
  id: string;
  title: string;
  statement: string;
  type: "functional" | "non-functional";
  priority: "must" | "should" | "could";
  acceptance_criteria: string[];
  source: string[];
}

export interface RequirementsDoc {
  summary: string;
  user_roles: { name: string; description: string }[];
  requirements: Requirement[];
  assumptions: string[];
  out_of_scope: string[];
}

export interface Suggestion {
  id: string;
  ts: number;
  source: "assist" | "chat" | "review";
  requirement_id: string | null;
  title: string;
  rationale: string;
  base_version: number;
  document: RequirementsDoc;
  diff: { added: string[]; removed: string[]; changed: string[] };
  /** "outdated" is computed by the server: the document changed after the suggestion was made */
  status: "pending" | "accepted" | "rejected" | "outdated";
}

export interface ReviewIssue {
  id: string;
  kind: "unclear" | "contradiction" | "missing_criteria" | "gap" | "untestable" | "assumption";
  severity: "high" | "medium" | "low";
  title: string;
  explanation: string;
  requirement_ids: string[];
  fix: Requirement[];
  status: "open" | "accepted" | "dismissed";
}

export interface AiReview {
  status: "in_progress" | "no_issues" | "issues" | "failed";
  requirements_version: number;
  ts: number;
  summary: string;
  error: string;
  issues: ReviewIssue[];
}

export interface RequirementsResponse {
  document: RequirementsDoc | null;
  clarifications: Clarifications | null;
  version: number;
  next_id: string;
  suggestions: Suggestion[];
  ai_review: AiReview | null;
}

export type AssistAction = "explain" | "check" | "suggest" | "impact";

// --- design -------------------------------------------------------------------

export interface DomainClass {
  name: string;
  kind: string;
  description: string;
  attributes: { name: string; type: string; visibility: string }[];
  methods: {
    name: string;
    parameters: { name: string; type: string }[];
    returns: string;
    description: string;
    requirement_ids: string[];
  }[];
  enum_values: string[];
  requirement_ids: string[];
}

export interface DesignModel {
  system_name: string;
  architecture_style: string;
  tech_stack: { language: string; interface: string; frameworks: string[]; persistence: string };
  actors: { name: string; kind: string; description: string }[];
  use_cases: {
    id: string;
    name: string;
    description: string;
    actors: string[];
    requirement_ids: string[];
    includes: string[];
    extends: string[];
  }[];
  classes: DomainClass[];
  relationships: unknown[];
  sequences: { id: string; title: string; use_case_ids: string[]; participants: string[] }[];
  components: {
    name: string;
    kind: string;
    technology: string;
    description: string;
    classes: string[];
    requirement_ids: string[];
  }[];
  connectors: unknown[];
  deployment: { name: string; kind: string; technology: string; components: string[] }[];
  decisions: {
    id: string;
    title: string;
    decision: string;
    rationale: string;
    alternatives: string[];
    requirement_ids: string[];
  }[];
}

export interface Finding {
  id: string;
  severity: "error" | "warning" | "info";
  category: string;
  message: string;
  elements: string[];
  suggestion: string;
  source: "rule" | "llm";
  status?: "open" | "revised" | "accepted" | "uncertain";
  status_note?: string;
  reconciliation?: "" | "still_open" | "new" | "uncertain" | "resolved" | "superseded";
  first_design_version?: number;
  /** root-cause key of rule findings (empty in reports written before it existed) */
  rule?: string;
  subject?: string;
}

/** Findings that share one root cause, e.g. eleven use cases naming the same undefined actor. */
export interface FindingGroup {
  key: string;
  rule: string;
  subject: string;
  severity: "error" | "warning" | "info";
  source: "rule" | "llm";
  title: string;
  explanation: string;
  finding_ids: string[];
  elements: string[];
  messages: string[];
  suggestion: string;
  repair_ids: string[];
  /** the Architect already returned the design unchanged for this cause at the current version */
  fix_unchanged?: boolean;
  /** AI findings: open | revised (not re-checked) | accepted by the developer | uncertain (not reported again) */
  status?: "open" | "revised" | "accepted" | "uncertain";
  status_note?: string;
}

/** A deterministic repair the model (or its previous version, or the requirements) proves; no AI involved. */
export interface Repair {
  id: string;
  kind: "restore" | "normalize" | "add-actor" | "dedupe";
  title: string;
  explanation: string;
  evidence: string;
  /** unambiguous and limited to the broken references: applied automatically to a freshly generated design */
  safe: boolean;
  group_keys: string[];
  changes: { element: string; before: string; after: string }[];
}

export interface DesignQuality {
  groups: FindingGroup[];
  repairs: Repair[];
  /** blocking findings (errors) */
  blocking: number;
  /** distinct root causes among them */
  blocking_groups: number;
  /** blocking root causes without a deterministic repair: they need the Architect or the developer */
  needs_judgement: string[];
}

export interface ReviewReport {
  findings: Finding[];
  summary: string;
  coverage: Record<string, string[]>;
  /** design version the AI review last examined (0: none); rule findings are always for the current design */
  ai_design_version?: number;
  ai_reviewed_at?: number;
  closed?: Finding[];
  reconciled?: Record<string, number>;
}

export interface DiagramView {
  name: string;
  title: string;
  kind: "use-case" | "class" | "sequence" | "component" | "deployment";
  source: string;
}

export interface DesignResponse {
  model: DesignModel | null;
  review: ReviewReport | null;
  version: number;
  views: DiagramView[];
  quality?: DesignQuality | null;
}

// --- traceability -----------------------------------------------------------

export interface TraceNode {
  id: string;
  type: "requirement" | "use-case" | "class" | "sequence" | "component" | "decision" | "actor" | "file" | "code" | "test";
  label: string;
  detail: string;
}

export interface TraceEdge {
  source: string;
  target: string;
  kind: string;
  detail: string;
}

export interface TraceRow {
  id: string;
  title: string;
  type: string;
  priority: string;
  use_cases: string[];
  classes: string[];
  methods: string[];
  sequences: string[];
  components: string[];
  decisions: string[];
  code: string[];
  tests: string[];
  status: "covered" | "partial" | "missing";
}

export interface Trace {
  nodes: TraceNode[];
  edges: TraceEdge[];
  matrix: TraceRow[];
}

// --- runtime --------------------------------------------------------------------

export interface Health {
  version: string;
  mock: boolean;
  providers: Record<string, { ok: boolean; detail: string }>;
  agents: Record<string, string[]>;
  plantuml: { local: boolean; url: string; public_fallback: boolean };
}

export interface LLMCall {
  id: string;
  ts: number;
  agent: string;
  task: string;
  model: string;
  status: "ok" | "failed" | "cached" | "fallback_offered" | "fallback_started" | "fallback_rejected";
  op?: string;
  attempt?: number;
  /** set when the configured fallback model answered instead of the primary (llm/fallback.py) */
  fallback_from?: string;
  fallback_reason?: string;
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number;
  seconds?: number;
  error?: string;
  total_usd?: number;
}

export interface HistoryEntry {
  ts: number;
  artefact: string;
  version: number;
  agent: string;
  summary: string;
}

export type WingmanEvent =
  | { type: "chat"; message: ChatMessage }
  | { type: "busy"; busy: boolean; label?: string }
  | { type: "activity"; agent: string; text: string; ts: number; op?: string }
  | ({ type: "llm" } & LLMCall)
  | { type: "phase"; phase: PhaseId; status: PhaseStatus; note: string }
  | { type: "artefact"; artefact: string; version?: number; change_id?: string; status?: string }
  | { type: "runtime"; action: string; session?: string }
  | OperationEvent
  | ToolEvent;

// --- P4-P7 -----------------------------------------------------------------------

export interface Deviation {
  element: string;
  severity: "error" | "warning" | "info";
  message: string;
}

export interface CodeFileInfo {
  path: string;
  kind: "source" | "test" | "config" | "deploy" | "doc";
  layer: string;
  sha256: string;
  elements: string[];
  requirement_ids: string[];
  origin: string;
  generation: number;
  edited: boolean;
}

export interface CodeResponse {
  manifest: {
    deviations: Deviation[];
    module_map: Record<string, string>;
    entrypoint: string;
    conflicts: string[];
    design_version: number;
    /** files a regeneration kept because they hold an accepted repair */
    preserved?: string[];
    /** did the application start in the sandbox (tools/smoke.py) */
    smoke?: import("./types-v2").SmokeCheck | null;
  } | null;
  files: CodeFileInfo[];
  version: number;
}

export interface TestCase {
  id: string;
  name: string;
  outcome: "passed" | "failed" | "error" | "skipped";
  duration: number;
  message: string;
  traceback: string;
  requirement_ids: string[];
  file: string;
}

export interface TestReport {
  runner: "docker" | "local-unsandboxed" | "unavailable";
  started_at?: number;
  ok: boolean;
  duration: number;
  cases: TestCase[];
  coverage: Record<string, { tests: number; passed: number }>;
  uncovered: string[];
  error: string;
  output_tail: string;
  code_version: number;
  attempt: number;
}

export interface Proposal {
  id: string;
  kind: "test_fix" | "sync_code" | "change";
  summary: string;
  explanation: string;
  classification: string;
  files: Record<string, string>;
  diffs: Record<string, string>;
  applied: boolean;
  /** repair safety (test fixes); optional for proposals stored before it existed */
  status?: "proposed" | "validating" | "validated" | "applied" | "rejected" | "superseded";
  scope?: "" | "code" | "tests" | "mixed";
  dropped?: string[];
  confidence?: string;
  causes?: DiagnosedCause[];
  /** failure groups the diagnosis was made for, and the code version it was made against */
  group_keys?: string[];
  code_version?: number;
  /** why no (or only part of a) file change is proposed (deterministic, from the server) */
  note?: string;
  /** failure groups this proposal does not address: each can be diagnosed on its own */
  open_groups?: string[];
  /** the "fix failing tests" session that produced it ("" = a single diagnosis) */
  session_id?: string;
  strategy?: string;
  /** why Wingman (unsafe validation) or the developer rejected it */
  rejected_reason?: string;
  validation?: RepairValidation | null;
  override_reason?: string;
  restored?: boolean;
  created_at?: number;
  applied_at?: number;
}

export interface JobFailure {
  label: string;
  phase: string;
  at: number;
  category: "budget" | "quota" | "auth" | "configuration" | "provider_unavailable" | "invalid_output" | "fallback_offer" | "sandbox" | "interrupted" | "internal";
  offer?: import("./types-evidence").FallbackOffer;
  title: string;
  detail: string;
  recovery: string;
  retry: boolean;
  resumable: boolean;
  resets_at: string | null;
}

export interface TestsResponse {
  report: TestReport | null;
  counts: Record<string, number> | null;
  /** deterministic root-cause analysis of the latest run (no AI) */
  analysis: TestAnalysis | null;
  /** the latest dependency preflight of the test environment */
  preflight: PreflightReport | null;
  code_version: number;
  proposal: Proposal | null;
  repair_attempts: number;
  /** why applying the repair would be refused now; "" = it may apply */
  apply_blocker?: string;
  /** the latest "Fix failing tests with AI" session */
  repair_session?: RepairSession | null;
}

export type RepairStepName = "analyzing" | "investigating" | "generating" | "validating" | "regression_retry"
  | "awaiting_approval" | "running_tests" | "completed" | "partial" | "blocked" | "stopped";

export interface RepairAttempt {
  strategy: string;
  classification: string;
  scope: string;
  files: string[];
  /** improvement | regression | no_improvement | collection_failed | invalid_candidate | repeated_candidate | no_fix | needs_decision | blocked */
  outcome: string;
  summary: string;
  regressed: string[];
  fixed: string[];
  proposal_id: string;
}

export interface GroupRepair {
  key: string;
  title: string;
  category: string;
  tests: string[];
  status: "pending" | "working" | "awaiting_approval" | "applied" | "resolved" | "unresolved" | "needs_decision" | "blocked" | "rejected";
  reason: string;
  question: string;
  attempts: RepairAttempt[];
}

export interface RepairSession {
  id: string;
  status: "running" | "awaiting_approval" | "completed" | "partial" | "blocked" | "stopped";
  step: RepairStepName;
  detail: string;
  started_at: number;
  updated_at: number;
  only_groups: string[];
  before: Record<string, number>;
  after: Record<string, number>;
  groups: GroupRepair[];
  diagnoses: number;
  applied: number;
  pending_proposal: string;
  log: { ts: number; step: RepairStepName; group: string; detail: string }[];
  blockers: string[];
}

export type FailureCategory = "environment" | "infrastructure" | "application" | "assertion" | "test_quality" | "unknown";
export type FailureAction = "" | "prepare_environment" | "declare_dependency" | "diagnose_code" | "review_tests" | "open_code";

export interface DiagnosedCause {
  classification: string;
  tests: string[];
  expected: string;
  actual: string;
  requirement_says: string;
  reasoning: string;
  confidence: "high" | "medium" | "low";
}

export type RepairOutcome = "improvement" | "no_improvement" | "regression" | "collection_failed" | "blocked" | "not_comparable";

export interface RepairValidation {
  outcome: RepairOutcome;
  summary: string;
  runner: string;
  ran_at: number;
  duration: number;
  base_code_version: number;
  baseline_run_version: number;
  baseline_counts: Record<string, number>;
  candidate_counts: Record<string, number>;
  baseline_collected: number;
  candidate_collected: number;
  collection_errors: string[];
  issues: { kind: string; path: string; symbol: string; detail: string; blocking: boolean }[];
  delta: { fixed: string[]; regressed: string[]; still_failing: string[]; newly_skipped: string[]; missing: string[]; added: string[] };
  targeted_fixed: number;
  targeted_total: number;
}

/** One entry of GET /repairs: a repair proposal with its latest state (no file contents). */
export type RepairRecord = Omit<Proposal, "files" | "diffs"> & { files: string[]; version: number };

export interface FailureLocation {
  role: "observed" | "expected_source" | "raising";
  path: string;
  symbol: string;
  exists: boolean;
}

export interface FailureGroup {
  /** where to look, by role; only paths marked exists are project files */
  locations?: FailureLocation[];
  /** deterministic observations that question the test itself (never a verdict) */
  hints?: string[];
  key: string;
  category: FailureCategory;
  title: string;
  explanation: string;
  confidence: "high" | "medium" | "low";
  evidence: string[];
  test_ids: string[];
  phases: Record<string, number>;
  representative: string;
  traceback: string;
  files: string[];
  requirement_ids: string[];
  remediation: string;
  action: FailureAction;
  ai_needed: boolean;
  changes_files: boolean;
  needs_approval: boolean;
  /** how sure the classification is (never stronger than the evidence) */
  certainty?: "confirmed" | "likely" | "possible" | "unclear";
  /** shared = several tests, same deterministic evidence; probable = same error text only */
  sharing?: "shared" | "probable" | "individual";
}

export type RequirementTestState = "verified" | "failing" | "blocked_environment" | "blocked_infrastructure" | "not_run" | "unverified" | "stale";

export interface TestAnalysis {
  summary: { total: number; passed: number; failed: number; errors: number; skipped: number; failed_assertions: number; could_not_run: number; affected: number; groups: number; shared_causes?: number; probable_shared?: number; individual?: number;
    /** modules pytest could not import (not failed tests); tests that ran; the last earlier run that collected tests */
    collection_errors?: number; executed?: number; previous_collected?: number; previous_version?: number };
  groups: FailureGroup[];
  requirements: Record<string, RequirementTestState>;
  headline: string;
  stale: boolean;
  /** tools/evidence.py: whether this run is still evidence for the current code, and why */
  currency?: { state: "current" | "equivalent" | "stale" | "none"; evidence_version: number; current_version: number; reason: string; changed: string[]; ignored: string[]; comment_only: string[]; valid: boolean };
}

export interface PreflightIssue {
  kind: "not_installed" | "not_declared" | "unresolved" | "invalid_requirement" | "missing_entrypoint" | "sandbox_unavailable";
  severity: "blocking" | "warning" | "info";
  module: string;
  distribution: string;
  files: string[];
  detail: string;
}

export interface PreflightReport {
  checked_at: number;
  image: string;
  environment: "base" | "project" | "unknown";
  python: string;
  declared: string[];
  third_party: Record<string, string[]>;
  issues: PreflightIssue[];
  installable: string[];
  ok: boolean;
}

export interface DeployCheck {
  name: string;
  status: "passed" | "failed" | "unavailable" | "skipped";
  detail: string;
}

export interface DeployRepair {
  id: string;
  title: string;
  why: string;
  files: Record<string, string>;
  diffs: Record<string, string>;
  ai_needed: boolean;
  tests_rerun: boolean;
  verification: string[];
}

export interface DeployDiagnosis {
  stage: string;
  outcome: string;
  cause: string;
  title: string;
  explanation: string;
  confidence: "confirmed" | "likely" | "possible" | "unclear";
  evidence: string[];
  probe: { user: string; cwd: string; dirs: Record<string, { owner: string; writable: string }> } | null;
  repair: DeployRepair | null;
  next_step: string;
}

export type DeployStage = "none" | "files_ready" | "static_failed" | "validating" | "verified" | "failed" | "stale" | "unavailable";

export interface DeployResponse {
  report: {
    spec: { entrypoint: string; kind: string; port: number; health_path: string; env_vars: string[]; data_dir: string; smoke_command?: string } | null;
    files: string[];
    checks: DeployCheck[];
    commands: string[];
    verified: boolean;
    code_version?: number;
    validated?: boolean;
    validated_at?: number;
    outcome?: string;
    diagnosis?: DeployDiagnosis | null;
    repair_history?: { id: string; title: string; files: string[]; ts: number }[];
  } | null;
  status?: { stage: DeployStage; label: string; current: boolean; reason: string; changed?: string[]; outcome?: string;
    /** verified for the current code (built, started, answered) */
    verified?: boolean;
    /** the developer approved the deployment configuration (not evidence that it runs) */
    approved?: boolean };
}

export interface DriftItem {
  id: string;
  kind: string;
  element: string;
  path: string;
  severity: "error" | "warning" | "info";
  detail: string;
  design: string;
  code: string;
}

export interface ChangeEntry {
  id: string;
  ts: number;
  kind: string;
  summary: string;
  before: Record<string, string[]> | null;
  after: Record<string, string[]> | null;
  artefacts: string[];
}

export interface MaintenanceResponse {
  drift: { items: DriftItem[]; edited_files: string[]; scanned_at: number; note: string; design_version?: number; code_version?: number } | null;
  alignment?: import("./types-v2").Alignment;
  proposal: Proposal | null;
  changes: ChangeEntry[];
}

export interface ImpactResult {
  seeds: string[];
  affected: Record<string, { id: string; label: string; relation: "direct" | "inferred"; distance: number }[]>;
  total: number;
  note: string;
}

export interface SandboxStatus {
  runner: string;
  available: boolean;
  detail: string;
}

/** What the developer is looking at when they write (a hint; the server validates every id). */
export interface ChatContextIn {
  view?: string;
  requirement_id?: string;
  element?: string;
  file?: string;
  change_id?: string;
  failure_group?: string;
}

/** A design change asked for in the chat before the design approval: nothing changes until it is accepted. */
export interface DesignProposal {
  id: string;
  ts: number;
  instruction: string;
  summary: string;
  base_version: number;
  diff: { added: string[]; changed: string[]; removed: string[] };
  unrequested: { removed?: string[]; changed?: string[] };
  findings: string[];
  status: "pending" | "accepted" | "rejected" | "outdated";
}
