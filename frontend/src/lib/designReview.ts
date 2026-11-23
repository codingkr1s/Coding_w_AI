// What the Design view offers for the current review: which action is primary, which fixes exist, whether an AI fix
// is possible. Pure functions, so the rules are tested without rendering.
import type { BudgetResponse } from "./types-v2";
import type { DesignQuality, FindingGroup, Repair } from "./types";

export interface ReviewState {
  /** blocking findings and their distinct root causes */
  blocking: number;
  blockingGroups: number;
  /** "resolve": blocking problems exist, so resolving them is the main action and approval needs an override */
  primary: "resolve" | "approve" | null;
}

export function reviewState(quality: DesignQuality | null | undefined, status: string): ReviewState {
  const blocking = quality?.blocking ?? 0;
  const blockingGroups = quality?.blocking_groups ?? 0;
  if (status !== "review") return { blocking, blockingGroups, primary: null };
  return { blocking, blockingGroups, primary: blocking > 0 ? "resolve" : "approve" };
}

export function repairsFor(group: FindingGroup, quality: DesignQuality): Repair[] {
  return quality.repairs.filter((r) => group.repair_ids.includes(r.id));
}

/** One line for the blocking dialog: "Undefined actor: Librarian (17 findings)". */
export function blockerLines(quality: DesignQuality | null | undefined): string[] {
  return (quality?.groups ?? [])
    .filter((g) => g.severity === "error")
    .map((g) => (g.finding_ids.length > 1 ? `${g.title} (${g.finding_ids.length} findings)` : g.title));
}

/** Why an AI fix cannot run right now, or null. Checked before the click so no request is wasted. */
export function aiBlockedReason(budget: BudgetResponse | null | undefined): string | null {
  if (!budget) return null;
  const { limits, usage, provider } = budget;
  if (limits.max_usd_per_project != null && usage.usd >= limits.max_usd_per_project)
    return "The project's AI budget is used up. Deterministic repairs still work.";
  if (limits.max_calls_per_project != null && usage.calls >= limits.max_calls_per_project)
    return "The project's AI call limit is reached. Deterministic repairs still work.";
  if (provider?.remaining_usd != null && provider.remaining_usd <= 0)
    return "The provider's daily budget is used up. Deterministic repairs still work.";
  return null;
}

export function pluralize(n: number, word: string, many?: string): string {
  return `${n} ${n === 1 ? word : (many ?? `${word}s`)}`;
}
