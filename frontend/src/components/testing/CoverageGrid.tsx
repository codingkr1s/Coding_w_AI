import { PenLine, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";

import { CRITERION, criterionCounts, REQUIREMENT_STATE, type CriterionState } from "../../lib/testing";
import type { CriterionCoverage } from "../../lib/types-v2";
import type { Requirement, RequirementTestState } from "../../lib/types";
import { Badge, Button, cn, RefChip } from "../ui";
import { OUTCOME } from "./ResultsBrowser";

const ORDER: CriterionState[] = ["passed", "failed", "blocked", "stale", "not_run", "no_test"];

/**
 * Requirement × acceptance-criterion evidence. One cell per criterion, coloured by what the latest run shows for the
 * tests MARKED for it. States are never merged into a percentage: a linked test is not a passing test, and a requirement
 * link without a criterion marker is not criterion evidence. Clicking a requirement or a cell shows the evidence.
 */
export function CoverageGrid({ criteria, requirements, states, onSelect, selected, busy, onAskAi, onWrite }: {
  criteria: CriterionCoverage[];
  /** requirement-level state of the latest run (verified / failing / blocked ...), when a run exists */
  states?: Record<string, RequirementTestState>;
  requirements: Requirement[];
  onSelect: (id: string) => void;
  selected: string | null;
  busy: boolean;
  /** request AI tests for these criteria ("REQ-3#2") through a reviewed change */
  onAskAi: (criteria: string[]) => void;
  /** open the manual editor for one criterion */
  onWrite: (requirementId: string, index: number, text: string) => void;
}) {
  const [focus, setFocus] = useState<string | null>(null);
  const [onlyGaps, setOnlyGaps] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const counts = useMemo(() => criterionCounts(criteria), [criteria]);
  const byReq = useMemo(() => {
    const m = new Map<string, CriterionCoverage[]>();
    for (const c of criteria) m.set(c.requirement_id, [...(m.get(c.requirement_id) ?? []), c]);
    return m;
  }, [criteria]);
  const rows = requirements.filter((r) => byReq.has(r.id)).filter((r) =>
    !onlyGaps || byReq.get(r.id)!.some((c) => c.status !== "passed"));
  const active = focus ?? (selected && byReq.has(selected) ? selected : null);
  const detail = active ? byReq.get(active) ?? [] : [];
  const toggle = (key: string) => setPicked(picked.includes(key) ? picked.filter((k) => k !== key) : [...picked, key]);

  if (!criteria.length) {
    return <p className="text-sm text-slate-500">No acceptance criteria yet: the requirements define them.</p>;
  }
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)]" data-coverage-grid>
      <div className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs" aria-label="Legend">
          {ORDER.map((s) => (
            <span key={s} className="inline-flex items-center gap-1.5 text-slate-400" title={CRITERION[s].legend}>
              <span className={cn("inline-block size-3 rounded-[3px]", CRITERION[s].cell)} aria-hidden />
              {CRITERION[s].label} <b className="tabular-nums text-slate-200">{counts[s]}</b>
            </span>
          ))}
          <label className="ml-auto inline-flex items-center gap-1.5 text-slate-400">
            <input type="checkbox" checked={onlyGaps} onChange={(e) => setOnlyGaps(e.target.checked)} className="accent-[var(--accent)]" />
            only requirements with gaps
          </label>
        </div>
        <p className="mb-2 text-xs text-slate-500">
          {criteria.length} acceptance criteria. A cell is <i>passing</i> only when tests marked for that criterion ran on the
          current code and passed; a requirement-level link alone is not criterion evidence.
        </p>
        <div className="max-h-[520px] overflow-auto rounded-lg ring-1 ring-inset ring-[var(--line)]">
          <table className="w-full text-sm">
            <tbody>
              {rows.map((r) => {
                const cs = byReq.get(r.id)!;
                return (
                  <tr key={r.id} className={cn("border-t border-[var(--line)] first:border-t-0", active === r.id && "bg-[var(--accent)]/[0.06]")}>
                    <td className="w-[1%] whitespace-nowrap py-1.5 pl-2.5 pr-2 align-middle">
                      <button onClick={() => setFocus(r.id)} className="font-mono text-xs font-medium text-[var(--accent)] hover:underline"
                        aria-label={`Show the evidence for ${r.id}`}>{r.id}</button>
                    </td>
                    <td className="max-w-0 py-1.5 pr-2 align-middle">
                      <span className="block truncate text-xs text-slate-400" title={r.title}>{r.title}</span>
                    </td>
                    <td className="w-[1%] py-1.5 pr-2.5 align-middle">
                      <div className="flex w-max max-w-[156px] flex-wrap justify-end gap-1">
                        {cs.map((c) => (
                          <button key={c.index} onClick={() => setFocus(r.id)}
                            aria-label={`${r.id} criterion ${c.index}: ${CRITERION[c.status as CriterionState]?.label ?? c.status}`}
                            title={`${r.id} #${c.index}: ${CRITERION[c.status as CriterionState]?.label}${c.mapping === "inferred" ? " (linked by wording only)" : ""}`}
                            className={cn("relative size-5 rounded-[4px] transition-transform hover:scale-110 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]",
                              CRITERION[c.status as CriterionState]?.cell)}>
                            {c.mapping === "inferred" && <span className="absolute right-0.5 top-0.5 size-1 rounded-full bg-slate-200" aria-hidden />}
                          </button>
                        ))}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">A dot marks a link inferred from wording only (weak: the test is not marked for the criterion).</p>
      </div>

      <div className="min-w-0">
        {!active ? (
          <p className="rounded-lg bg-[var(--surface-2)] px-3 py-6 text-center text-sm text-slate-500">Select a requirement to see which tests verify each of its criteria.</p>
        ) : (
          <div className="rounded-lg ring-1 ring-inset ring-[var(--line)]" aria-live="polite">
            <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line)] px-3 py-2">
              <RefChip id={active} onSelect={onSelect} active={selected === active} />
              <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{requirements.find((r) => r.id === active)?.title}</span>
              {states?.[active] && <span title="Requirement-level result of the latest run"><Badge tone={REQUIREMENT_STATE[states[active]].tone}>{REQUIREMENT_STATE[states[active]].label}</Badge></span>}
            </div>
            <ol className="divide-y divide-[var(--line)]">
              {detail.map((c) => {
                const key = `${c.requirement_id}#${c.index}`;
                const meta = CRITERION[c.status as CriterionState];
                const open = c.status === "no_test" || c.mapping === "inferred";
                return (
                  <li key={c.index} className="px-3 py-2.5 text-xs">
                    <div className="flex items-start gap-2">
                      {open ? (
                        <input type="checkbox" checked={picked.includes(key)} onChange={() => toggle(key)} className="mt-0.5 accent-[var(--accent)]"
                          aria-label={`Select ${key} for new tests`} />
                      ) : <span className="w-[13px]" aria-hidden />}
                      <span className="font-mono text-slate-500">#{c.index}</span>
                      <span className="min-w-0 flex-1 text-slate-300">{c.text}</span>
                      {meta && <Badge tone={meta.tone}>{meta.label}</Badge>}
                    </div>
                    <div className="ml-[26px] mt-1.5">
                      {c.tests.length === 0 ? (
                        <span className="text-slate-500">No test is marked for this criterion.</span>
                      ) : (
                        <ul className="space-y-0.5">
                          {c.tests.map((t) => {
                            const outcome = c.results?.[t];
                            const o = outcome && outcome in OUTCOME ? OUTCOME[outcome as keyof typeof OUTCOME] : null;
                            return (
                              <li key={t} className="flex items-center gap-1.5">
                                {o ? <Badge tone={o.tone}>{o.label}</Badge> : outcome === "blocked" ? <Badge tone="amber">blocked</Badge> : <Badge tone="slate">not run</Badge>}
                                <span className="min-w-0 truncate font-mono text-[11px] text-slate-400" title={t}>{t.split("::").slice(-1)[0]}</span>
                              </li>
                            );
                          })}
                          {c.mapping === "inferred" && <li className="text-slate-500">Linked by wording only; mark the test with @pytest.mark.criterion to make it explicit.</li>}
                        </ul>
                      )}
                      <button onClick={() => onWrite(c.requirement_id, c.index, c.text)} disabled={busy}
                        className="mt-1.5 inline-flex items-center gap-1 font-medium text-[var(--accent)] hover:underline disabled:opacity-40">
                        <PenLine className="size-3" aria-hidden /> Write a test for this criterion
                      </button>
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button size="sm" variant={picked.length ? "primary" : "secondary"} disabled={!picked.length || busy} onClick={() => onAskAi(picked)}>
            <Sparkles className="size-3.5" aria-hidden /> Ask the Tester for tests{picked.length ? ` (${picked.length})` : ""}
          </Button>
          <span className="text-[11px] text-slate-500">
            {picked.length ? picked.join(", ") : "Select criteria without a marked test."} One AI call; the tests come back as a reviewed change, nothing is written before you approve.
          </span>
        </div>
      </div>
    </div>
  );
}
