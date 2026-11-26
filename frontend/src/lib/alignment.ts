// Words for the relation between the approved design and the code, derived only from GET /api/projects/{id} ->
// alignment, so Architecture, Code, Maintenance and Tests say the same thing about the same state.
import type { Alignment } from "./types-v2";

export interface CodeUpdateText {
  title: string;
  detail: string;
  action: string;
  note: string;
}

/** The banner for a code update after a design approval, or null when the code is built from the approved design. */
export function codeUpdateText(a: Alignment | null): CodeUpdateText | null {
  if (!a || a.code_state === "none" || a.code_state === "current" || a.code_state === "design_from_code") return null;
  const from = a.code_design_version;
  const to = a.approved_design_version;
  const p = a.pending_change;
  const files = p?.files ?? [];
  const scope = files.length ? `${files.length} source file${files.length === 1 ? "" : "s"} may need an update (${files.slice(0, 3).join(", ")}${files.length > 3 ? ", …" : ""}).`
    : "No source file maps directly to the changed design elements.";
  switch (a.code_state) {
    case "awaiting_code_approval":
      return {
        title: `Code update ready for review (${p!.id})`,
        detail: `Design v${to} is approved; the code was built from design v${from}. A focused diff for ${p!.code_files} file${p!.code_files === 1 ? "" : "s"} waits for your approval.`,
        action: "Review the code diff",
        note: "No file is written until you approve it.",
      };
    case "update_pending":
      return {
        title: `Design v${to} approved · code update pending (${p!.id})`,
        detail: `The current code was built from design v${from}. ${scope}`,
        action: "Update affected code",
        note: "Requesting the focused proposal makes one AI call; nothing is written before you approve the diff.",
      };
    case "update_required":
      return {
        title: `Design v${to} approved · code built from design v${from}`,
        detail: "No tracked update is open (it was rejected or superseded). Create one to get a focused diff for the affected files.",
        action: "Create the code update",
        note: "Creating it is free (no AI call); full regeneration is not needed.",
      };
  }
  return null;
}

/** Maintenance: is the stored drift result for the current design and code? Never show an old "in sync". */
export function driftState(a: Alignment | null): { current: boolean; text: string } {
  const d = a?.drift;
  if (!a || !d) return { current: false, text: "No drift scan yet." };
  if (!d.current) {
    return { current: false, text: `Scan required: the last scan compared design v${d.scanned_design_version} with code v${d.scanned_code_version || "?"}; the project is now at design v${a.design_version}, code v${a.code_version}.` };
  }
  const structural = d.structural ?? 0;
  const behind = a.code_state !== "current" && a.code_state !== "design_from_code";
  return {
    current: true,
    text: structural
      ? `${structural} structural difference${structural === 1 ? "" : "s"} between design v${a.design_version} and code v${a.code_version}.`
      : behind
        ? `The structure matches design v${a.design_version}, but the code was built from design v${a.code_design_version}: behaviour the newer design describes may not be implemented yet.`
        : `Design v${a.design_version} and code v${a.code_version} match (structure).`,
  };
}

export interface NextStepText {
  title: string;
  detail: string;
  action: string;
  view: string;
}

/** The Code page's next step when no tracked code update is pending: a revised design that is not approved yet comes
 *  first (approve it in Architecture), and after a code update the evidence (tests, deployment) is next. */
export function codeNextStep(a: Alignment | null, phases: { tests?: string; deploy?: string; code?: string }): NextStepText | null {
  if (!a || a.code_state === "none") return null;
  if (a.code_state === "design_from_code") {
    return {
      title: `Design v${a.design_version} was taken from the code and is not approved yet`,
      detail: "The code already implements it, so no code update is needed. Review and approve the design in Architecture, then approve the code. Nothing was approved automatically; tests and deployment wait for both approvals.",
      action: "Review and approve the design",
      view: "design",
    };
  }
  if (a.design_in_review) {
    return {
      title: `Design v${a.design_version} was revised and is not approved yet`,
      detail: `The code was built from design v${a.code_design_version}. Review and approve the revised design in Architecture; Wingman then prepares a focused code update. Do not regenerate the code or re-run the tests for it yet.`,
      action: "Approve revised design",
      view: "design",
    };
  }
  if (a.code_state === "current" && (phases.tests === "stale" || phases.deploy === "stale")) {
    return {
      title: "The code is current",
      detail: "Its evidence is not: the tests and/or the deployment were made for an earlier code version. Run them again to turn the current code into evidence.",
      action: "Review current test and deployment evidence",
      view: phases.tests === "stale" ? "tests" : "deploy",
    };
  }
  return null;
}
