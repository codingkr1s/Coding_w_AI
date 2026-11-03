import {
  ClipboardList,
  Feather,
  type LucideIcon,
  Route,
  Shapes,
  ShieldCheck,
  User,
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
