// Mirrors the Pydantic models in backend/wingman/models.

export type PhaseId = "requirements" | "design" | "refinement" | "code" | "tests" | "deploy" | "maintenance";
export type PhaseStatus = "locked" | "active" | "review" | "approved" | "stale";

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

export interface RequirementsResponse {
  document: RequirementsDoc | null;
  clarifications: Clarifications | null;
  version: number;
  next_id: string;
}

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
}

export interface ReviewReport {
  findings: Finding[];
  summary: string;
  coverage: Record<string, string[]>;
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
}

// --- traceability -----------------------------------------------------------

export interface TraceNode {
  id: string;
  type: "requirement" | "use-case" | "class" | "sequence" | "component" | "decision" | "actor";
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
  status: "ok" | "failed";
  attempt?: number;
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
  | { type: "activity"; agent: string; text: string; ts: number }
  | ({ type: "llm" } & LLMCall)
  | { type: "phase"; phase: PhaseId; status: PhaseStatus; note: string }
  | { type: "artefact"; artefact: string; version?: number };
