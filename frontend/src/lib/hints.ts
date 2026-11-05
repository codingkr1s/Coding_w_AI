import type { RequirementsDoc } from "./types";

/** Deterministic review hints computed from the stored requirements. Nothing here is invented. */
export function hintsFor(doc: RequirementsDoc): { id?: string; text: string }[] {
  const out: { id?: string; text: string }[] = [];
  if (!doc.requirements.some((r) => r.type === "non-functional")) {
    out.push({ text: "No non-functional requirements (for example performance, security or usability). Add one only if it matters for this product." });
  }
  if (!doc.requirements.some((r) => r.priority === "must")) out.push({ text: "No requirement is marked “must”. Decide what the product cannot do without." });
  for (const r of doc.requirements) {
    if (!r.acceptance_criteria.length) out.push({ id: r.id, text: `${r.id} has no acceptance criteria, so it cannot be tested.` });
    else if (r.acceptance_criteria.some((c) => !/given/i.test(c) || !/then/i.test(c))) out.push({ id: r.id, text: `${r.id} has a criterion that is not written as Given / When / Then.` });
    if (!/\bshall\b/i.test(r.statement)) out.push({ id: r.id, text: `${r.id} is not phrased as “The system shall …”.` });
  }
  return out;
}
