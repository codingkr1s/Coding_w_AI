import type { Requirement } from "./types";

export interface ReqGroup {
  key: string;
  label: string;
  /** Titles of the first members: what the group is about, taken from the data. */
  blurb: string;
  ids: string[];
  kind: "topic" | "quality" | "other";
}

export interface Grouping {
  /** "flat" when no trustworthy grouping exists: the UI then shows one plain list. */
  mode: "grouped" | "flat";
  groups: ReqGroup[];
}

/** One plain list of all requirements, in document order (the "All" view). */
export function flatGrouping(ids: string[]): Grouping {
  return { mode: "flat", groups: [{ key: "all", label: "All requirements", blurb: "", ids, kind: "other" }] };
}

/** A flat list is always open; a topic group only when the developer expanded it. */
export function isGroupOpen(grouping: Grouping, open: Set<string>, key: string): boolean {
  return grouping.mode === "flat" || open.has(key);
}

/** The requirement ids a list shows for the given expanded groups. */
export function visibleIds(grouping: Grouping, open: Set<string>): string[] {
  return grouping.groups.filter((g) => isGroupOpen(grouping, open, g.key)).flatMap((g) => g.ids);
}

const STOP = new Set(
  "the and for with from into onto over under per via not are was were has have had its their this that these those can may all any each every new old own use used using by of to in on at as an a or is be it no".split(" "),
);
// Words that name the product or the document rather than a function.
const GENERIC = new Set("system user users app application feature features support basic simple optional default".split(" "));

function lemma(word: string): string {
  if (word.length > 4 && word.endsWith("ies")) return `${word.slice(0, -3)}y`;
  if (word.length > 3 && word.endsWith("s") && !word.endsWith("ss")) return word.slice(0, -1);
  return word;
}

interface Tok {
  lemma: string;
  surface: string;
  pos: number;
}

function tokens(title: string): Tok[] {
  const out: Tok[] = [];
  const seen = new Set<string>();
  title
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean)
    .forEach((surface, pos) => {
      const l = lemma(surface.toLowerCase());
      if (l.length < 2 || STOP.has(l) || GENERIC.has(l) || /^\d+$/.test(l) || seen.has(l)) return;
      seen.add(l);
      out.push({ lemma: l, surface, pos });
    });
  return out;
}

/**
 * Groups requirements by the words their titles share. Pure and deterministic: no LLM, no invented names, and
 * every requirement lands in exactly one group.
 *
 *  - non-functional requirements form one "Quality & constraints" group (their type is stored data);
 *  - a word that several functional titles share becomes a topic. Words that mostly START a title are treated as
 *    verbs ("Add", "List") and only used when nothing better is left, so "Add expense" and "Add category" are not
 *    glued together by "Add";
 *  - everything else goes to "Other requirements";
 *  - if that does not yield at least two real topics and a small remainder, the result is "flat".
 */
export function groupRequirements(reqs: Requirement[]): Grouping {
  const flat: Grouping = { mode: "flat", groups: [{ key: "all", label: "All requirements", blurb: "", ids: reqs.map((r) => r.id), kind: "other" }] };
  const functional = reqs.filter((r) => r.type === "functional");
  const quality = reqs.filter((r) => r.type !== "functional");
  if (functional.length < 4) return flat;

  const toks = new Map(functional.map((r) => [r.id, tokens(r.title)]));
  const stats = new Map<string, { df: number; lead: number; pos: number; forms: Map<string, number>; nexts: Set<string> }>();
  for (const r of functional) {
    const list = toks.get(r.id)!;
    list.forEach((t, i) => {
      const s = stats.get(t.lemma) ?? { df: 0, lead: 0, pos: 0, forms: new Map(), nexts: new Set<string>() };
      s.df += 1;
      if (i === 0 && t.pos === 0) {
        s.lead += 1;
        if (list[1]) s.nexts.add(list[1].lemma);
      }
      s.pos += t.pos;
      s.forms.set(t.surface, (s.forms.get(t.surface) ?? 0) + 1);
      stats.set(t.lemma, s);
    });
  }

  const maxDf = Math.max(2, Math.floor(functional.length * 0.6));
  const verbish = (l: string) => {
    const s = stats.get(l)!;
    // A leading word followed by DIFFERENT words each time is an action ("Add X", "Add Y"); a shared leading
    // subject ("CSV Data …", "CSV Export") is not.
    return s.df >= 2 && s.lead / s.df >= 0.6 && s.nexts.size >= 2;
  };
  const candidates = [...stats.entries()].filter(([, s]) => s.df >= 2 && s.df <= maxDf).map(([l]) => l);

  const assigned = new Map<string, string>(); // requirement id -> topic lemma
  const pass = (allowVerbs: boolean) => {
    const pool = candidates.filter((l) => allowVerbs || !verbish(l));
    for (const r of functional) {
      if (assigned.has(r.id)) continue;
      let best: string | null = null;
      for (const t of toks.get(r.id)!) {
        if (!pool.includes(t.lemma)) continue;
        if (best === null || better(t.lemma, best)) best = t.lemma;
      }
      if (best) assigned.set(r.id, best);
    }
  };
  // Higher document frequency wins; ties go to the word that appears earlier in titles (usually the subject).
  const better = (a: string, b: string) => {
    const x = stats.get(a)!;
    const y = stats.get(b)!;
    return x.df !== y.df ? x.df > y.df : x.pos / x.df < y.pos / y.df;
  };
  pass(false);
  pass(true);

  const byTopic = new Map<string, string[]>();
  const rest: string[] = [];
  for (const r of functional) {
    const topic = assigned.get(r.id);
    if (topic) byTopic.set(topic, [...(byTopic.get(topic) ?? []), r.id]);
    else rest.push(r.id);
  }
  // A "topic" with a single member after reassignment is not a group.
  for (const [topic, ids] of [...byTopic]) {
    if (ids.length < 2) {
      rest.push(...ids);
      byTopic.delete(topic);
    }
  }

  const title = (id: string) => reqs.find((r) => r.id === id)!.title;
  const order = new Map(reqs.map((r, i) => [r.id, i]));
  const sortIds = (ids: string[]) => [...ids].sort((a, b) => order.get(a)! - order.get(b)!);
  const blurb = (ids: string[]) => {
    const names = sortIds(ids).map(title);
    return names.slice(0, 3).join(" · ") + (names.length > 3 ? ` · +${names.length - 3}` : "");
  };

  const groups: ReqGroup[] = [...byTopic.entries()]
    .sort((a, b) => order.get(sortIds(a[1])[0])! - order.get(sortIds(b[1])[0])!)
    .map(([topic, ids]) => {
      const forms = [...stats.get(topic)!.forms.entries()].sort((a, b) => b[1] - a[1])[0][0];
      const label = forms === forms.toUpperCase() ? forms : forms.charAt(0).toUpperCase() + forms.slice(1).toLowerCase();
      return { key: `topic:${topic}`, label, blurb: blurb(ids), ids: sortIds(ids), kind: "topic" as const };
    });

  if (groups.length < 2 || rest.length > Math.max(1, Math.floor(functional.length * 0.4))) return flat;
  if (rest.length) groups.push({ key: "other", label: "Other requirements", blurb: blurb(rest), ids: sortIds(rest), kind: "other" });
  if (quality.length) groups.push({ key: "quality", label: "Quality & constraints", blurb: blurb(quality.map((r) => r.id)), ids: quality.map((r) => r.id), kind: "quality" });

  // Safety net: the grouping must be a partition of the input. If it is not, show the plain list instead.
  const flatIds = groups.flatMap((g) => g.ids);
  if (flatIds.length !== reqs.length || new Set(flatIds).size !== reqs.length) return flat;
  return { mode: "grouped", groups };
}
