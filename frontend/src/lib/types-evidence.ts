/** Evidence currency, model fallback, operation results and cache scope (backend: tools/evidence.py, llm/fallback.py,
 * outcomes.py, api_observability.py). */

export interface EvidenceCurrency {
  state: "current" | "equivalent" | "stale" | "none";
  evidence_version: number;
  current_version: number;
  reason: string;
  changed: string[];
  ignored: string[];
  comment_only: string[];
  valid: boolean;
}

export type FallbackPolicy = "disabled" | "ask" | "auto";

export interface FallbackView {
  configured: { model: string; structured: boolean; context_tokens: number; max_output_tokens: number } | null;
  policy: FallbackPolicy;
  consent: { model: string; granted_at: number } | null;
  primary: string[];
  note: string;
}

export interface FallbackOffer {
  model: string;
  reason: string;
  reason_text: string;
  from: string;
}

/** What an operation found, apart from whether it ran to completion. */
export interface OperationResult {
  ok: boolean;
  text: string;
  screen: string;
}

export interface CacheSummary {
  enabled: boolean;
  entries: number;
  by_agent: Record<string, number>;
  by_model: Record<string, number>;
  oldest: number | null;
  newest: number | null;
  consequences: string[];
}
