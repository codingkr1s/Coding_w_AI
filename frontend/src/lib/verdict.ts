// "What is verified?" as separate properties, never one blended score. Derived only from the persisted verification
// response; a property without evidence says so instead of looking good.
import { mutationCounts } from "./mutation.ts";
import type { VerificationResponse } from "./types";

export type PropertyState = "good" | "warn" | "bad" | "unknown";

export interface VerificationProperty {
  key: "tests" | "linked" | "criteria" | "mutation" | "structure" | "deployment";
  label: string;
  state: PropertyState;
  value: string;
  explain: string;
}

export function properties(v: VerificationResponse): VerificationProperty[] {
  const functional = v.requirements.filter((r) => r.type === "functional");
  const linked = functional.filter((r) => r.tests.length > 0).length;
  const counts = v.tests?.counts ?? {};
  const failing = (counts.failed ?? 0) + (counts.error ?? 0);
  const criteria = v.quality.criteria;
  const critPassed = criteria.filter((c) => c.status === "passed").length;
  const critByMarker = criteria.filter((c) => c.status === "passed" && c.mapping === "marker").length;
  const m = v.mutation;
  const mc = m ? mutationCounts(m) : null;
  return [
    {
      key: "tests",
      label: "Tests executed",
      state: !v.tests ? "unknown" : failing ? "bad" : !v.tests.current ? "warn" : "good",
      value: v.tests ? `${counts.passed ?? 0} passed · ${failing} failing` : "never run",
      explain: v.tests ? (v.tests.current ? `on the current code (v${v.code_version})` : `on older code (v${v.tests.code_version}); run them again`) : "Run the tests in P5.",
    },
    {
      key: "linked",
      label: "Requirements linked to tests",
      state: !functional.length ? "unknown" : linked === functional.length ? "good" : "warn",
      value: `${linked} / ${functional.length} functional`,
      explain: "A linked test is necessary, not sufficient: it says which requirement a test is about, not that it checks every criterion.",
    },
    {
      key: "criteria",
      label: "Acceptance criteria with a passing test",
      state: !criteria.length ? "unknown" : critPassed === criteria.length && critByMarker === critPassed ? "good" : critPassed === 0 ? "bad" : "warn",
      value: `${critPassed} / ${criteria.length}`,
      explain: critByMarker === critPassed
        ? "Mapped through criterion markers on the tests."
        : `${critPassed - critByMarker} of these are matched by wording only (no criterion marker): treat them as likely, not certain.`,
    },
    {
      key: "mutation",
      label: "Injected defects detected",
      state: !m || !mc || !mc.evaluated ? "unknown" : !m.current || mc.survived || mc.unresolved || !mc.complete ? "warn" : "good",
      value: !m || !mc ? "not measured" : `${mc.killed} / ${mc.evaluated}` + (mc.unresolved ? ` · ${mc.unresolved} unresolved` : ""),
      explain: !m || !mc
        ? "Mutation testing has not run."
        : `${mc.survived} survived${mc.equivalent ? `, ${mc.equivalent} reviewed as equivalent` : ""}`
          + (mc.unresolved ? `, ${mc.unresolved} without a clear result (timeout, error or inconclusive; not counted as detected)` : "")
          + `${m.current ? "" : "; measured on older code"}${mc.complete ? "" : "; partial run"}. A sample of ${mc.sampled}, not proof.`,
    },
    {
      key: "structure",
      label: "Code matches the design",
      state: !v.structure ? "unknown" : v.structure.differences ? "bad" : "good",
      value: v.structure ? `${v.structure.differences} difference${v.structure.differences === 1 ? "" : "s"}` : "not measured",
      explain: "Names, signatures and relationships (AST). Says nothing about behaviour.",
    },
    {
      key: "deployment",
      label: "Deployment validated",
      state: !v.deploy ? "unknown" : v.deploy.current ? "good" : "warn",
      value: !v.deploy ? "not measured" : v.deploy.current ? "for the current code" : v.deploy.verified ? `for code v${v.deploy.code_version}` : "not validated",
      explain: !v.deploy ? "No deployment files yet." : v.deploy.current ? "The image was built and the container started for this code version." : "The container has not been checked against the current code.",
    },
  ];
}

/** One sentence that never lets "all tests pass" stand in for "the software is verified". */
export function headline(v: VerificationResponse): string {
  const p = Object.fromEntries(properties(v).map((x) => [x.key, x]));
  if (!v.tests) return "No test has run yet, so nothing about the behaviour is verified.";
  if (p.tests.state === "bad") return "Some executed tests fail: the software does not yet do what its requirements say.";
  const caveats: string[] = [];
  if (p.criteria.state !== "good") caveats.push("not every acceptance criterion has a passing test");
  if (v.quality.entry && !v.quality.entry.exercised) caveats.push("no test runs the application the way a user does");
  if (p.mutation.state === "warn" && v.mutation?.survived) caveats.push("mutation testing found injected defects the tests miss");
  if (v.mutation && mutationCounts(v.mutation).unresolved) caveats.push("some injected defects have no clear result (timeouts or errors)");
  if (p.mutation.state === "unknown") caveats.push("test strength is not measured");
  if (p.tests.state === "warn") caveats.push("the test run is older than the code");
  if (!caveats.length) return "All executed tests pass, every acceptance criterion has a passing test, and the injected defects were caught. This is strong evidence, not proof.";
  return `All executed tests pass, but ${caveats.slice(0, -1).join(", ")}${caveats.length > 1 ? " and " : ""}${caveats[caveats.length - 1]}.`;
}
