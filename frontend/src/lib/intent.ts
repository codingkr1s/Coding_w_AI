// Which change workflow fits a free-text request? A deterministic first guess (no AI call when the page opens or while
// typing). The developer sees the guess and its reason and can pick another workflow; the analysis that follows is
// done by the agents anyway.
import type { ChangeKind } from "./types";

export interface IntentGuess {
  kind: ChangeKind;
  /** the words that led to the guess, or a sentence explaining the default */
  reason: string;
}

const RULES: { kind: ChangeKind; pattern: RegExp; reason: string }[] = [
  { kind: "code", pattern: /\b(hand[- ]?edit(ed|s)?|edited (the )?code|my (code )?edits|reconcile|drift|out of sync|code and (the )?design differ)\b/i, reason: "mentions hand edits or code/design differences" },
  { kind: "bug", pattern: /\b(bug|crash(es|ed)?|error|exception|fails?|failing|broken|wrong|incorrect|doesn'?t work|does not work|not working|is (accepted|allowed|possible),? (although|but|even)|(must|should) (be rejected|not be (accepted|allowed|possible))|regression)\b/i, reason: "describes something that goes wrong" },
  { kind: "tests", pattern: /\b(tests?|coverage|untested|mutation|test gaps?|verify|verification)\b/i, reason: "is about tests and verification" },
  { kind: "design", pattern: /\b(architecture|architect|class(es)?|interface|adapter|component|layer(s|ed)?|refactor|pattern|repository|uml|design|sqlite|database|persistence layer|dependency injection)\b/i, reason: "is about the structure of the software" },
];

export function guessIntent(text: string): IntentGuess {
  const t = text.trim();
  if (!t) return { kind: "requirement", reason: "Describe the change; Wingman suggests the right workflow." };
  for (const rule of RULES) {
    const match = t.match(rule.pattern);
    if (match) return { kind: rule.kind, reason: `The request ${rule.reason} (“${match[0]}”).` };
  }
  return { kind: "requirement", reason: "New or changed behaviour: the requirements change first, then design and code follow." };
}
