// Wingman 2.0: changes, verification, blueprint, evidence, budget. Mirrors backend/wingman/models/change.py,
// models/verification.py and the read models in insights.py / verify.py.
import type { CostMeter, DesignModel, HistoryEntry, RequirementsDoc, TraceEdge, TraceNode, TraceRow } from "./types";

export type ChangeKind = "requirement" | "design" | "code" | "bug" | "tests" | "edit";
export type ChangeStatus =
  | "draft"
  | "analyzing"
  | "awaiting_approval"
  | "applying"
  | "awaiting_code_approval"
  | "verifying"
  | "completed"
  | "verification_failed"
  | "failed"
  | "blocked"
  | "rejected"
  | "conflict"
  | "restored";

export interface ChangeStep {
  ts: number;
  actor: string;
  action: string;
  detail: string;
  status: "ok" | "warning" | "failed" | "info";
}

export interface ImpactItem {
  id: string;
  type: string;
  label: string;
  relation: "confirmed" | "direct" | "inferred";
  reason: string;
}

export interface CodeChange {
  path: string;
  content: string;
  diff: string;
  hand_edited: boolean;
  new_file: boolean;
  /** tools/change_scope.categorize: behaviour | structure | metadata | comments | tests | config | docs */
  category?: ChangeCategory | "";
  summary?: string;
  flags?: string[];
}

export type ChangeCategory = "behaviour" | "structure" | "metadata" | "comments" | "tests" | "config" | "docs";

/** What a change writes, what to review, what is linked, what may be affected (never inferred as "modified"). */
export interface ChangeScope {
  modified: string[];
  review: string[];
  direct: string[];
  indirect: string[];
  indirect_total: number;
  files_to_inspect: string[];
  note: string;
}

export interface ChangeGate {
  id: "plan" | "code" | "authoritative";
  title: string;
  writes: string;
  state: "approved" | "pending" | "rejected" | "not_reached" | "info";
}

export interface ChangeOutcome {
  state: "verified_by_tests" | "reused_evidence" | "verified_structurally" | "unverified_behaviour" | "partially_verified"
    | "regression_passed" | "stale" | "failed" | "applied" | "restored" | "none";
  label: string;
  detail: string;
}

export interface ChangeVerification {
  ran_at: number;
  code_version: number;
  tests_ran: boolean;
  runner: string;
  passed: number;
  failed: number;
  errors: number;
  failing_tests: string[];
  /** failing tests that already failed in the last run before the change (not caused by it) */
  preexisting_failures?: string[];
  affected_requirements: Record<string, "verified" | "failing" | "unverified">;
  structural_differences: number;
  deployment?: "validated" | "failed" | "unavailable" | "not_applicable";
  /** edit plans: files re-read after the write that hold exactly the approved text (and those that do not) */
  files_checked?: string[];
  files_mismatch?: string[];
  note: string;
  /** executed = the tests ran after the change; reused = not re-run, the previous run is still valid by content */
  evidence?: "executed" | "reused" | "not_run" | "";
  evidence_note?: string;
  /** public classes/methods/functions the change added, and those no test refers to */
  new_symbols?: string[];
  untested_symbols?: string[];
  /** start check of the changed application */
  smoke?: "passed" | "failed" | "environment" | "inconclusive" | "not_checked" | "";
  smoke_detail?: string;
  /** user-visible changes: did a file that renders the page change (updated), or none (unchanged / not_found) */
  ui_check?: "updated" | "unchanged" | "not_found" | "";
  ui_files_changed?: string[];
}

export interface ElementDiff {
  added?: string[];
  changed?: string[];
  removed?: string[];
}

export interface ChangePlan {
  id: string;
  kind: ChangeKind;
  status: ChangeStatus;
  request: string;
  created_at: number;
  updated_at: number;
  base_versions: Record<string, number>;
  understanding: string;
  requirements_diff: ElementDiff;
  proposed_requirements?: RequirementsDoc | null;
  design_diff: ElementDiff;
  unexpected_changes: { removed?: string[]; changed?: string[] };
  proposed_design?: DesignModel | null;
  impact: ImpactItem[];
  affected_files: string[];
  affected_classes: string[];
  tests_to_run: string[];
  tests_to_write: string[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  findings: Record<string, any>[];
  risks: string[];
  resolution_options: string[];
  resolution: string;
  code_changes?: CodeChange[];
  code_files?: number;
  code_note: string;
  verification: ChangeVerification | null;
  repair_rounds: number;
  steps: ChangeStep[];
  applied: string[];
  partial: boolean;
  error: string;
  llm_calls: number;
  llm_cached: number;
  /** studio | chat | maintenance | design_approval (the code update after a design approved in Architecture) */
  source: string;
  /** design_approval: the design the code was built from, and the approved design it is carried to */
  design_from?: number;
  design_to?: number;
  restorable?: boolean;
  /** the missing precondition when the plan cannot continue (also derived for older failed plans) */
  blocker?: Blocker | "";
  /** existing files to pick from when a named file is missing or ambiguous */
  candidates?: string[];
  intent_reason?: string;
  file_hint?: string;
  edit_mode?: "deterministic" | "ai" | "";
  /** read model (GET /changes/{id}) */
  scope?: ChangeScope;
  categories?: { path: string; category: ChangeCategory | ""; summary: string; flags: string[] }[];
  trivial?: boolean;
  show_blueprint?: boolean;
  outcome?: ChangeOutcome;
  gates?: ChangeGate[];
}

export type Blocker = "missing_file" | "ambiguous_file" | "choose_file" | "no_code" | "no_tests" | "no_design" | "no_requirements" | "unsupported_file" | "no_edit";

/** GET /changes/suggest: the workflow Wingman would pick for a request (deterministic, no AI call). */
export interface ChangeSuggestion {
  kind: ChangeKind;
  confidence: "high" | "medium" | "low";
  reason: string;
  files: string[];
  payload: string;
  code_exists: boolean;
  resolved: string[];
  missing: string[];
  ambiguous: Record<string, string[]>;
  similar: string[];
}

export interface FitnessCheck {
  id: string;
  title: string;
  status: "passed" | "failed" | "warning" | "not_run";
  detail: string;
  items: string[];
  /** what must hold, what it is computed from, the screen that resolves it, what to do when it fails */
  expected?: string;
  basis?: string;
  screen?: string;
  action?: string;
}

export interface Mutant {
  id: string;
  file: string;
  line: number;
  operator: string;
  original: string;
  mutated: string;
  /** killed: a test that ran failed · survived: all tests passed · timeout / error / inconclusive: no clear result
   *  (never counted as detected) · invalid: could not be built, not executed */
  outcome: "killed" | "survived" | "timeout" | "error" | "inconclusive" | "invalid";
  /** what the outcome rests on (test_failure, test_error, collection, runner, timeout, no_results, ...) */
  evidence?: string;
  exit_code?: number | null;
  tests_run?: number;
  killed_by: string[];
  requirement_ids: string[];
  seconds: number;
  detail: string;
  function: string;
  affects: string[];
  hint: string;
  verdict: "" | "equivalent" | "gap";
  verdict_reason: string;
}

export interface MutationResult {
  ran_at: number;
  code_version: number;
  runner: string;
  candidates: number;
  mutants: Mutant[];
  limit: number;
  timeout_s: number;
  error: string;
  note: string;
  killed: number;
  survived: number;
  equivalent?: number;
  /** killed / (killed + survived); null when nothing was evaluated */
  score: number | null;
  current: boolean;
  timeouts?: number;
  errors?: number;
  inconclusive?: number;
  invalid?: number;
  unresolved?: number;
  evaluated?: number;
  attempted?: number;
  sampled?: number;
  complete?: boolean;
  interrupted?: string;
  formula?: string;
  headline?: string;
}

export type RequirementEvidence = "verified" | "failing" | "blocked" | "stale" | "not_run" | "unverified" | "n/a";

export interface RequirementRow {
  id: string;
  title: string;
  type: string;
  priority: string;
  criteria: string[];
  tests: string[];
  results: { id: string; name: string; outcome: string; message: string }[];
  passed: number;
  failed: number;
  status: RequirementEvidence;
  thin: boolean;
  run_code_version: number | null;
}

export interface TestsSummary {
  runner: string;
  ok: boolean;
  counts: Record<string, number>;
  code_version: number;
  current: boolean;
  started_at: number;
  duration: number;
  error: string;
  currency?: import("./types-evidence").EvidenceCurrency;
}

export interface VerificationResponse {
  code_version: number;
  requirements: RequirementRow[];
  summary: Partial<Record<RequirementEvidence, number>>;
  tests: TestsSummary | null;
  fitness: FitnessCheck[];
  mutation: MutationResult | null;
  structure: { differences: number; edited_files: string[]; scanned_at: number } | null;
  deploy: { verified: boolean; code_version: number; current: boolean } | null;
  risks: string[];
  quality: TestQuality;
  legend: string;
}

export interface CriterionCoverage {
  requirement_id: string;
  index: number;
  text: string;
  tests: string[];
  mapping: "marker" | "inferred" | "none";
  status: "passed" | "failed" | "blocked" | "not_run" | "stale" | "no_test";
  /** linked test id -> outcome in the latest run */
  results?: Record<string, string>;
}

export interface EntryPointEvidence {
  interface: string;
  run_command: string;
  env_vars: string[];
  exercised: boolean;
  via: string[];
  exit_codes: boolean;
  output: boolean;
  error_paths: boolean;
  persistence_across_runs: boolean;
  http_status: boolean;
}

export interface QualityGap {
  kind: string;
  severity: "high" | "medium" | "low";
  detail: string;
  requirement_id: string;
  criterion: number;
  location: string;
}

export interface TestQuality {
  criteria: CriterionCoverage[];
  entry: EntryPointEvidence | null;
  gaps: QualityGap[];
  by_marker: number;
  inferred: number;
  summary: string;
}

export type BlueprintStatus =
  | "verified"
  | "failing"
  | "blocked"
  | "approved"
  | "modified"
  | "stale"
  | "inconsistent"
  | "missing"
  | "unverified"
  | "draft"
  | "not_run"
  | "n/a";

export interface BlueprintNode extends TraceNode {
  status: BlueprintStatus;
  reasons: string[];
  layer: number;
}

export interface BlueprintResponse {
  nodes: BlueprintNode[];
  edges: TraceEdge[];
  matrix: TraceRow[];
  versions: Record<string, number>;
  approved: Record<string, number>;
  legend: Record<string, string>;
}

export interface CompareResponse {
  artefact: string;
  a: number;
  b: number;
  diff: { added: string[]; changed: string[]; removed: string[] };
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  details: Record<string, { before?: any; after?: any }>;
  relationships: { added: string[]; removed: string[] };
  /** human-readable, field-by-field summary of each changed element (deterministic) */
  changes?: SemanticChange[];
  a_meta?: HistoryEntry;
  b_meta?: HistoryEntry;
}

export interface SemanticChange {
  ref: string;
  kind: string;
  change: "added" | "changed" | "removed";
  title: string;
  changes: string[];
  requirements: string[];
}

export interface BudgetLimits {
  max_calls_per_operation: number | null;
  max_calls_per_project: number | null;
  max_tokens_per_project: number | null;
  max_usd_per_project: number | null;
}

export interface BudgetResponse {
  limits: BudgetLimits;
  defaults: BudgetLimits;
  overrides: Partial<BudgetLimits>;
  usage: CostMeter;
  cache: { enabled: boolean; entries: number };
  mock: boolean;
  fallback?: import("./types-evidence").FallbackView;
  /** the provider's own spending limit for the key (e.g. the university's daily OpenRouter budget) */
  provider: { limit_usd: number | null; remaining_usd: number | null; spent_today_usd: number | null; reset_interval: string | null; resets_at: string | null } | null;
}

export interface ShowcaseResult {
  file: string;
  scenario: string;
  level: string;
  mode: string;
  date?: string;
  total_seconds?: number;
  llm?: { calls: number; input_tokens: number; output_tokens: number; cost_usd: number | null };
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  tests?: any;
  deployment_verified?: boolean;
  final_phases?: Record<string, string>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  verification?: any;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  change?: any;
  note?: string;
}

export interface EvidenceResponse {
  project: { id: string; name: string; created_at: number; phases: Record<string, string>; versions: Record<string, number> };
  llm: {
    mode: "none" | "mock" | "real" | "mixed";
    calls: number;
    cached: number;
    input_tokens: number;
    output_tokens: number;
    usd: number;
    usd_uncertain: boolean;
    failed_calls: number;
    models: Record<string, number>;
    by_agent: Record<string, { calls: number; input_tokens: number; output_tokens: number; usd: number }>;
  };
  scope?: "project";
  requirements: {
    total: number; functional: number; verified: number; with_tests: number;
    non_functional?: number; verified_all?: number; by_status?: Record<string, number>;
    criteria?: number; criteria_with_passing_evidence?: number; criteria_by_status?: Record<string, number>;
    versions?: { requirements: number; code: number };
  };
  code: { files: number | null; source_files: number | null; test_files: number | null };
  tests: TestsSummary | null;
  fitness: { passed: number; failed: number; total: number; warnings?: number; not_run?: number; checks?: FitnessCheck[]; code_version?: number };
  mutation: { score: number | null; killed: number; survived: number; sampled: number; current: boolean; code_version?: number;
    evaluated?: number; attempted?: number; unresolved?: number; timeouts?: number; errors?: number; inconclusive?: number;
    complete?: boolean;
    currency?: import("./types-evidence").EvidenceCurrency | null } | null;
  deploy: (NonNullable<VerificationResponse["deploy"]> & { outcome?: import("./types-evidence").OperationResult }) | null;
  structure: VerificationResponse["structure"];
  changes: {
    total: number;
    by_status: Record<string, number>;
    by_kind: Record<string, number>;
    llm_calls: number;
    cached: number;
    items: { id: string; kind: ChangeKind; status: ChangeStatus; request: string; llm_calls: number; verification: ChangeVerification | null }[];
  };
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  overrides: Record<string, any>[];
}

export interface OperationEvent {
  id: string;
  ts: number;
  op?: string;
  type: "operation";
  status: "started" | "completed" | "failed" | "budget" | "quota";
  label: string;
  phase: string;
  calls?: number;
  cached?: number;
  detail?: string;
  category?: string;
  /** what the operation found (e.g. "image built; the application failed to start"), apart from completing */
  result?: import("./types-evidence").OperationResult;
}

export interface ToolEvent {
  id: string;
  ts: number;
  op?: string;
  type: "tool";
  agent: string;
  tool: string;
  path: string;
  outcome?: string;
  /** registry calls: who chose the tool ("model" = the agent's model chose it), the validated arguments, the result */
  selected_by?: "model" | "wingman";
  status?: "ok" | "rejected" | "error";
  args?: Record<string, unknown>;
  chars?: number;
}

/** A tracked change that carries the code to the approved design (GET /api/projects/{id} -> alignment). */
export interface PendingCodeUpdate {
  id: string;
  status: ChangeStatus;
  source: string;
  design_from: number;
  design_to: number;
  code_files: number;
  files: string[];
}

export interface SmokeCheck {
  status: "passed" | "failed" | "environment" | "inconclusive" | "not_checked";
  kind: string;
  command: string;
  category: string;
  detail: string;
  runner: string;
  code_version: number;
  checked_at: number;
}

/** One answer for every page: is the code built from the approved design, and is the drift result current? */
export interface Alignment {
  /** design_from_code: the design was taken from the code (Maintenance / Change Studio) and waits for approval; the
   *  code already implements it, nothing was approved automatically */
  code_state: "none" | "current" | "update_pending" | "awaiting_code_approval" | "update_required" | "design_from_code";
  design_version: number;
  approved_design_version: number;
  design_in_review?: boolean;
  code_version: number;
  code_design_version: number;
  pending_change: PendingCodeUpdate | null;
  drift: { current: boolean; structural: number | null; edited_files: number | null; scanned_design_version: number; scanned_code_version: number } | null;
  smoke: SmokeCheck | null;
  /** deployment configuration approval and verified deployment, kept apart */
  deployment?: { stage: string; label: string; verified: boolean; approved: boolean; current: boolean } | null;
}

/** GET /code/regenerate-preview */
export interface RegenerationPreview {
  available: boolean;
  reason?: string;
  design_version: number;
  approved_design_version: number;
  code_design_version: number;
  code_version: number;
  layers: string[];
  model_calls: { min: number; max: number };
  files: { path: string; origin: string; generation: number; kind: string; fate: "regenerated" | "repaired" | "hand_edited" }[];
  repaired: string[];
  hand_edited: string[];
  tests: string[];
  deploy: boolean;
  pending_change: PendingCodeUpdate | null;
}

/** GET /tests/regenerate-preview */
export interface TestRegenerationPreview {
  files: { path: string; fate: "generated" | "hand_edited" | "change_test" }[];
  generated: string[];
  kept: string[];
  last_run_failing: number;
  last_run_total: number;
}
