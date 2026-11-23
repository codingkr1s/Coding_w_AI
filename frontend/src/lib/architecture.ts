// The Architecture workspace: P2 (design) and P3 (refinement) are separate lifecycle phases with their own states and
// approvals in the backend, but one place to work in the UI. This module maps between the two.
import type { HistoryEntry } from "./types";

export type ArchitectureStage = "explore" | "review" | "revisions";

/** Which part of the workspace a tab belongs to. Old links to the review ("#/…/review") open the review stage. */
export function architectureStage(tab: string): ArchitectureStage {
  return tab === "review" ? "review" : tab === "revisions" ? "revisions" : "explore";
}

/** "original design", "revision", "approved revision": whether the developer is looking at the first design or a later one. */
export function revisionLabel(entry: Pick<HistoryEntry, "version" | "agent" | "summary">, approvedVersion: number): string {
  const approved = entry.version === approvedVersion ? " (approved)" : "";
  if (entry.version === 1) return `original design${approved}`;
  if (/^restored/i.test(entry.summary)) return `restored version${approved}`;
  if (entry.agent === "system") return `repaired without AI${approved}`;
  if (/^CH-\d+/.test(entry.summary)) return `changed by ${entry.summary.match(/^CH-\d+/)![0]}${approved}`;
  if (entry.agent === "developer") return `edited by you${approved}`;
  return `revision${approved}`;
}

/** One rail entry for both phases. Its status is the refinement status, which already follows the design until the
 *  design is approved (see displayStatus). */
export const ARCHITECTURE_NAV = { code: "P2–P3", label: "Architecture", view: "design" } as const;

export function isArchitectureView(view: string): boolean {
  return view === "design" || view === "review";
}
