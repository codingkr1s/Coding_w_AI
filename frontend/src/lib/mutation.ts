// Mutation testing presentation: one place maps backend outcomes to labels, tones and counts, so no screen can show a
// timeout, an error or an inconclusive run as "caught".
import type { Mutant, MutationResult } from "./types-v2.ts";

export type MutantOutcome = Mutant["outcome"];
export type OutcomeTone = "emerald" | "rose" | "amber" | "slate" | "violet";

export const OUTCOME: Record<MutantOutcome, { label: string; tone: OutcomeTone; meaning: string }> = {
  killed: { label: "killed", tone: "emerald", meaning: "A test that ran failed with this defect in place." },
  survived: { label: "survived", tone: "rose", meaning: "The tests ran and all passed with this defect in place." },
  timeout: { label: "timeout", tone: "amber", meaning: "The run exceeded its time limit; test detection is not confirmed." },
  error: { label: "error", tone: "slate", meaning: "Docker, the test runner or test collection failed; no valid result." },
  inconclusive: { label: "inconclusive", tone: "violet", meaning: "The run gave too little evidence to classify it." },
  invalid: { label: "not executable", tone: "slate", meaning: "The mutant could not be built (it does not compile); it was not run." },
};

export interface MutationCounts {
  killed: number;
  survived: number;
  equivalent: number;
  timeouts: number;
  errors: number;
  inconclusive: number;
  invalid: number;
  unresolved: number;
  evaluated: number;
  attempted: number;
  sampled: number;
  candidates: number;
  complete: boolean;
  interrupted: string;
  score: number | null;
}

/** Counts from the mutants themselves (the server's figures are used when present; older reports lack them). A
 *  timeout, error or inconclusive mutant is never counted as killed, whatever an older server said. */
export function mutationCounts(r: MutationResult): MutationCounts {
  const n = (o: MutantOutcome) => r.mutants.filter((m) => m.outcome === o).length;
  const equivalent = r.mutants.filter((m) => m.outcome === "survived" && m.verdict === "equivalent").length;
  const killed = r.mutants.length ? n("killed") : r.killed;
  const survived = r.mutants.length ? n("survived") - equivalent : r.survived;
  const timeouts = n("timeout"), errors = n("error"), inconclusive = n("inconclusive"), invalid = n("invalid");
  const evaluated = killed + survived;
  return {
    killed, survived, equivalent, timeouts, errors, inconclusive, invalid,
    unresolved: timeouts + errors + inconclusive,
    evaluated,
    attempted: r.mutants.length - invalid,
    sampled: r.sampled || r.mutants.length,
    candidates: r.candidates,
    complete: r.complete ?? true,
    interrupted: r.interrupted ?? "",
    score: evaluated ? Math.round((killed / evaluated) * 1000) / 1000 : null,
  };
}

export function formatScore(c: Pick<MutationCounts, "score">): string {
  return c.score == null ? "unavailable" : `${Math.round(c.score * 100)} %`;
}

/** The one-line result. It never says "all detected" while any attempted mutant is unresolved. */
export function mutationHeadline(c: MutationCounts): string {
  if (!c.attempted) return "No mutant could be executed; test strength is not measured.";
  let text = `${c.killed} of ${c.attempted} attempted mutants were detected by a failing test`;
  if (c.survived) text += `, ${c.survived} survived`;
  const unresolved = [[c.timeouts, "timed out"], [c.errors, "errored"], [c.inconclusive, "inconclusive"]]
    .filter(([k]) => k).map(([k, label]) => `${k} ${label}`);
  if (unresolved.length) text += `; ${unresolved.join(", ")} (not counted as detected)`;
  text += ".";
  if (!c.complete) text += ` Partial run: ${c.attempted + c.invalid} of ${c.sampled} sampled mutants have a result.`;
  return text;
}

/** The caveat that goes with every result: the size of the sample, and what is unresolved. */
export function sampleCaveat(c: MutationCounts): string {
  const parts = [`${c.sampled} of ${c.candidates} mutation sites were sampled; this measures a sample, not overall correctness.`];
  if (c.unresolved) parts.push(`${c.unresolved} attempted mutant(s) have no clear result and are excluded from the score.`);
  if (c.evaluated && c.evaluated < 5) parts.push(`The score rests on only ${c.evaluated} evaluated mutant(s).`);
  return parts.join(" ");
}

/** Status and short explanation of one mutant. Older reports said "killed after 60s (counts as caught)". */
export function mutantStatus(m: Mutant, timeoutS = 60): { label: string; tone: OutcomeTone; explanation: string } {
  const o = OUTCOME[m.outcome] ?? OUTCOME.inconclusive;
  let explanation = m.detail;
  if (m.outcome === "timeout" && (!explanation || /counts as caught/.test(explanation))) {
    explanation = `Execution exceeded ${timeoutS} seconds. Test detection could not be confirmed.`;
  }
  if (m.outcome === "survived" && m.verdict === "equivalent") {
    return { label: "equivalent", tone: "slate", explanation: `Reviewed as equivalent (excluded from the score): ${m.verdict_reason}` };
  }
  return { label: o.label, tone: o.tone, explanation: explanation || o.meaning };
}
