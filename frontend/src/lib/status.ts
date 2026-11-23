// One vocabulary for artefact status across the Blueprint, Verification and Evidence views. Every status has a text
// label and an icon so colour is never the only signal (WCAG 1.4.1).
import type { BlueprintStatus } from "./types";

export type Tone = "slate" | "sky" | "violet" | "amber" | "emerald" | "rose" | "indigo" | "teal";

export interface StatusMeta {
  label: string;
  tone: Tone;
  /** lucide icon name, resolved in the component */
  icon: "check" | "x" | "alert" | "clock" | "pencil" | "help" | "circle" | "split" | "minus";
  /** short explanation for tooltips and the legend */
  hint: string;
}

export const STATUS_META: Record<BlueprintStatus, StatusMeta> = {
  verified: { label: "Verified", tone: "emerald", icon: "check", hint: "Linked tests passed on the current code." },
  failing: { label: "Failing", tone: "rose", icon: "x", hint: "A linked test failed in the latest run." },
  blocked: { label: "Blocked", tone: "amber", icon: "alert", hint: "Linked tests could not run (environment or test setup): no evidence either way." },
  approved: { label: "Approved", tone: "sky", icon: "circle", hint: "Part of an approved version. Not proof of behaviour." },
  modified: { label: "Modified", tone: "violet", icon: "pencil", hint: "Changed since the approved version." },
  stale: { label: "Stale", tone: "amber", icon: "clock", hint: "Built from, or evidenced by, an older version." },
  inconsistent: { label: "Inconsistent", tone: "rose", icon: "split", hint: "Design and code differ (AST comparison)." },
  missing: { label: "Missing", tone: "rose", icon: "alert", hint: "Required upstream but absent." },
  unverified: { label: "Unverified", tone: "slate", icon: "help", hint: "No executed evidence." },
  draft: { label: "Draft", tone: "slate", icon: "minus", hint: "Not approved yet." },
  not_run: { label: "Not run", tone: "slate", icon: "help", hint: "Tests exist but did not run." },
  "n/a": { label: "Not applicable", tone: "slate", icon: "minus", hint: "Non-functional requirement without a code test." },
};

export function statusMeta(status: string): StatusMeta {
  return STATUS_META[status as BlueprintStatus] ?? STATUS_META.unverified;
}

/** Order used when several statuses are summarised: the most urgent first. */
export const STATUS_ORDER: BlueprintStatus[] = ["failing", "blocked", "missing", "inconsistent", "stale", "modified", "unverified", "not_run", "draft", "approved", "verified", "n/a"];

export function countStatuses<T extends { status: string }>(items: T[]): [BlueprintStatus, number][] {
  const counts = new Map<string, number>();
  for (const item of items) counts.set(item.status, (counts.get(item.status) ?? 0) + 1);
  return STATUS_ORDER.filter((s) => counts.has(s)).map((s) => [s, counts.get(s)!]);
}
