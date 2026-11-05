import type { AiReview, Requirement } from "./types";

export interface FieldChange {
  field: "title" | "statement" | "type" | "priority";
  before: string;
  after: string;
}

export interface RequirementChange {
  fields: FieldChange[];
  criteria: { kept: string[]; added: string[]; removed: string[] };
  /** nothing differs */
  same: boolean;
}

/** What a proposal would change in one requirement. Only compares stored fields; invents nothing. */
export function diffRequirement(before: Requirement, after: Requirement): RequirementChange {
  const fields: FieldChange[] = [];
  for (const field of ["title", "statement", "type", "priority"] as const) {
    if (before[field] !== after[field]) fields.push({ field, before: before[field], after: after[field] });
  }
  const old = new Set(before.acceptance_criteria);
  const next = new Set(after.acceptance_criteria);
  const criteria = {
    kept: after.acceptance_criteria.filter((c) => old.has(c)),
    added: after.acceptance_criteria.filter((c) => !old.has(c)),
    removed: before.acceptance_criteria.filter((c) => !next.has(c)),
  };
  return { fields, criteria, same: fields.length === 0 && criteria.added.length === 0 && criteria.removed.length === 0 };
}

export type ReviewKind = "not_reviewed" | "in_progress" | "no_issues" | "issues" | "failed";

export interface ReviewView {
  kind: ReviewKind;
  /** the document changed after the review ran, so its verdict may no longer hold */
  outdated: boolean;
  open: number;
  /** the review found things, and every finding has been applied or dismissed since */
  resolved: boolean;
}

/**
 * The review state shown to the user. Absence of a stored review is "not reviewed", never "no issues".
 * "issues" with every finding resolved is shown as "no_issues" only for the version that was reviewed.
 */
export function reviewView(review: AiReview | null | undefined, currentVersion: number): ReviewView {
  if (!review) return { kind: "not_reviewed", outdated: false, open: 0, resolved: false };
  const outdated = review.status !== "in_progress" && review.requirements_version !== currentVersion;
  const open = review.issues.filter((i) => i.status === "open").length;
  if (review.status === "in_progress" || review.status === "failed") return { kind: review.status, outdated, open, resolved: false };
  if (review.status === "no_issues") return { kind: "no_issues", outdated, open: 0, resolved: false };
  return { kind: open > 0 ? "issues" : "no_issues", outdated, open, resolved: open === 0 };
}
