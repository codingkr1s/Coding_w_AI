import { Code, FlaskConical, type LucideIcon, Rocket, Wrench } from "lucide-react";

import { Badge, Card } from "./ui";

const PHASES: Record<string, { code: string; title: string; agent: string; icon: LucideIcon; points: string[] }> = {
  code: {
    code: "P4",
    title: "Code generation",
    agent: "Developer agent",
    icon: Code,
    points: [
      "Generates code from the approved design model, not from the original description.",
      "Classes and methods keep the exact names of the class diagram; sequence messages become calls.",
      "Every class and function carries trace tags (REQ/UC ids), so code joins the trace matrix.",
    ],
  },
  tests: {
    code: "P5",
    title: "Testing",
    agent: "Tester agent",
    icon: FlaskConical,
    points: [
      "Derives tests from acceptance criteria and sequence scenarios: at least one test per requirement.",
      "Runs pytest, explains failures, proposes a fix and re-runs after your approval.",
      "Bug-injection demo: a mutated line makes a generated test fail, the fix makes it pass.",
    ],
  },
  deploy: {
    code: "P6",
    title: "Deployment",
    agent: "DevOps agent",
    icon: Rocket,
    points: [
      "Writes the Dockerfile and docker-compose.yml from the deployment diagram.",
      "Builds the image, starts the container and smoke-tests it.",
    ],
  },
  maintenance: {
    code: "P7",
    title: "Maintenance",
    agent: "Maintainer agent",
    icon: Wrench,
    points: [
      "Change requests and bug reports propagate through requirements, design, code, tests and deployment.",
      "Drift detection compares hand-edited code with the class model and offers to sync either way.",
      "Already working: change a requirement after approval and approve again; the design follows.",
    ],
  },
};

export function PlaceholderView({ phase }: { phase: string }) {
  const info = PHASES[phase];
  if (!info) return null;
  const Icon = info.icon;
  return (
    <div className="mx-auto max-w-2xl px-8 py-16">
      <Card className="p-8">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-xl bg-indigo-500/10 text-indigo-300 ring-1 ring-indigo-400/20">
            <Icon className="size-5" />
          </span>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs text-slate-500">{info.code}</span>
              <h1 className="text-lg font-semibold text-white">{info.title}</h1>
              <Badge tone="amber">next milestone</Badge>
            </div>
            <p className="text-sm text-slate-400">{info.agent}</p>
          </div>
        </div>
        <ul className="mt-6 space-y-2.5">
          {info.points.map((point) => (
            <li key={point} className="flex gap-2.5 text-sm text-slate-300">
              <span className="mt-2 size-1.5 shrink-0 rounded-full bg-indigo-400" />
              {point}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
