import type { OperationEvent } from "./types-v2";

/** Status of an operation in two dimensions: did it run to completion, and what did it find? */
export function operationOutcome(o: { ended?: OperationEvent }, busy: boolean): { tone: "running" | "interrupted" | "ok" | "found_problem" | "failed" | "limit"; label: string } {
  if (!o.ended) return busy ? { tone: "running", label: "running" } : { tone: "interrupted", label: "interrupted" };
  const e = o.ended;
  if (e.status === "budget") return { tone: "limit", label: "stopped: Wingman budget reached" };
  if (e.status === "quota") return { tone: "limit", label: "stopped: provider budget used up" };
  if (e.category === "fallback_offer") return { tone: "limit", label: "stopped: fallback model offered" };
  if (e.status !== "completed") return { tone: "failed", label: "failed" };
  if (e.result && !e.result.ok) return { tone: "found_problem", label: `completed · result: ${e.result.text}` };
  return { tone: "ok", label: e.result ? `completed · ${e.result.text}` : "completed" };
}
