import {
  ClipboardList,
  Code,
  Feather,
  FlaskConical,
  type LucideIcon,
  Rocket,
  Route,
  Shapes,
  ShieldCheck,
  User,
  Wrench,
} from "lucide-react";

export interface AgentMeta {
  name: string;
  short: string;
  icon: LucideIcon;
  avatar: string; // classes for the round avatar
  label: string; // text colour for the name
  dot: string; // background colour for status dots
}

// Full class strings so Tailwind can see them.
export const AGENTS: Record<string, AgentMeta> = {
  analyst: {
    name: "Requirements Analyst",
    short: "Analyst",
    icon: ClipboardList,
    avatar: "bg-sky-500/15 text-sky-300 ring-sky-400/30",
    label: "text-sky-300",
    dot: "bg-sky-400",
  },
  architect: {
    name: "Software Architect",
    short: "Architect",
    icon: Shapes,
    avatar: "bg-violet-500/15 text-violet-300 ring-violet-400/30",
    label: "text-violet-300",
    dot: "bg-violet-400",
  },
  reviewer: {
    name: "Design Reviewer",
    short: "Reviewer",
    icon: ShieldCheck,
    avatar: "bg-amber-500/15 text-amber-300 ring-amber-400/30",
    label: "text-amber-300",
    dot: "bg-amber-400",
  },
  engineer: {
    name: "Developer",
    short: "Developer",
    icon: Code,
    avatar: "bg-lime-500/15 text-lime-300 ring-lime-400/30",
    label: "text-lime-300",
    dot: "bg-lime-400",
  },
  tester: {
    name: "Tester",
    short: "Tester",
    icon: FlaskConical,
    avatar: "bg-cyan-500/15 text-cyan-300 ring-cyan-400/30",
    label: "text-cyan-300",
    dot: "bg-cyan-400",
  },
  devops: {
    name: "DevOps",
    short: "DevOps",
    icon: Rocket,
    avatar: "bg-orange-500/15 text-orange-300 ring-orange-400/30",
    label: "text-orange-300",
    dot: "bg-orange-400",
  },
  maintainer: {
    name: "Maintainer",
    short: "Maintainer",
    icon: Wrench,
    avatar: "bg-rose-500/15 text-rose-300 ring-rose-400/30",
    label: "text-rose-300",
    dot: "bg-rose-400",
  },
  coordinator: {
    name: "Coordinator",
    short: "Coordinator",
    icon: Route,
    avatar: "bg-slate-500/15 text-slate-300 ring-slate-400/30",
    label: "text-slate-300",
    dot: "bg-slate-400",
  },
  developer: {
    name: "You",
    short: "You",
    icon: User,
    avatar: "bg-emerald-500/15 text-emerald-300 ring-emerald-400/30",
    label: "text-emerald-300",
    dot: "bg-emerald-400",
  },
  system: {
    name: "Wingman",
    short: "Wingman",
    icon: Feather,
    avatar: "bg-indigo-500/15 text-indigo-300 ring-indigo-400/30",
    label: "text-indigo-300",
    dot: "bg-indigo-400",
  },
};

export function agentMeta(agent: string | undefined): AgentMeta {
  return AGENTS[agent ?? "system"] ?? AGENTS.system;
}
