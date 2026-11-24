import type { RuntimeEvent, RuntimeStatus } from "./runtimeApi.ts";

/** Remove ANSI escape sequences (colours, cursor moves): output is shown as text, never interpreted. */
export function stripAnsi(text: string): string {
  // eslint-disable-next-line no-control-regex
  return text.replace(/\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]/g, "");
}

export type RunView = "unavailable" | "ready" | "launching" | "running" | "outdated" | "failed" | "stopped" | "expired";

/** What the Run & Preview section shows, derived only from the backend status. */
export function runView(status: RuntimeStatus | null | undefined): { view: RunView; tone: "slate" | "sky" | "emerald" | "amber" | "rose"; label: string } {
  if (!status) return { view: "unavailable", tone: "slate", label: "Checking…" };
  const s = status.session;
  if (s && (s.state === "running" || s.state === "launching") && status.outdated) {
    return { view: "outdated", tone: "amber", label: `Outdated: running code v${s.code_version}` };
  }
  if (s?.state === "launching") return { view: "launching", tone: "sky", label: "Launching" };
  if (s?.state === "running") return { view: "running", tone: "emerald", label: s.kind === "cli" ? "Ready for commands" : "Running" };
  if (s?.state === "failed") return { view: "failed", tone: "rose", label: "Failed to run" };
  if (!status.available) return { view: "unavailable", tone: "slate", label: "Not available" };
  if (s?.state === "expired") return { view: "expired", tone: "slate", label: "Stopped (expired)" };
  if (s?.state === "stopped" || s?.state === "stopping") return { view: "stopped", tone: "slate", label: "Stopped" };
  return { view: "ready", tone: "slate", label: "Not running" };
}

/** Command history navigation for the console input (ArrowUp = older). Returns the new index and the text. */
export function historyStep(history: string[], index: number | null, direction: "up" | "down"): { index: number | null; text: string } {
  if (!history.length) return { index: null, text: "" };
  if (direction === "up") {
    const next = index === null ? history.length - 1 : Math.max(0, index - 1);
    return { index: next, text: history[next] };
  }
  if (index === null) return { index: null, text: "" };
  const next = index + 1;
  return next >= history.length ? { index: null, text: "" } : { index: next, text: history[next] };
}

const EVENT_TEXT: Record<string, string> = {
  launch_requested: "Launch requested",
  image_reused: "Existing image reused (same code)",
  building: "Building the image",
  ready: "Application ready",
  command: "Command run",
  stopped: "Stopped",
  failed: "Failed",
  crashed: "Application crashed",
  expired: "Stopped after inactivity",
  reset: "Preview data reset",
};

export function eventText(e: RuntimeEvent): string {
  const base = EVENT_TEXT[e.action] ?? e.action;
  if (e.action === "command") return `${base} (exit ${e.exit_code ?? "timeout"})`;
  if (e.action === "failed" && e.kind) return `${base}: ${e.kind}`;
  return base;
}
