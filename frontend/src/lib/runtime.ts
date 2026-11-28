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

/**
 * The small status mark of the Run & Preview entry in the sidebar: only for a session that exists and matters
 * (launching, running, outdated, failed). Stopped, expired or no session: no mark, the entry stays neutral.
 * It is the preview session's state, never the deployment approval.
 */
/** A web application (ASGI served by uvicorn, or WSGI served by gunicorn): it has a URL to preview. */
export function isWebKind(kind: string | null | undefined): boolean {
  return kind === "asgi" || kind === "wsgi";
}

const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]", "::1"]);

/** The address the preview iframe loads. The backend publishes the container on 127.0.0.1; when Wingman itself is
 *  opened as `localhost`, an iframe on 127.0.0.1 is a different *site*, so the browser withholds the application's
 *  SameSite=Lax cookies inside it and every request looks like a new visitor (a Tic-Tac-Toe started a new game on every
 *  click). Same host name as the Wingman page -> same site (ports do not matter), cookies work as in a real tab. */
export function previewUrl(url: string, pageHostname: string): string {
  try {
    const u = new URL(url);
    if (!LOOPBACK.has(u.hostname) || !LOOPBACK.has(pageHostname) || u.hostname === pageHostname) return url;
    u.hostname = pageHostname;
    return u.toString();
  } catch {
    return url;
  }
}

/** Does an artefact change decide whether Run & Preview is available (or which code it would run)? Then the runtime
 *  status is reloaded: without it the page kept saying "Generate the deployment files first" after a verified deploy. */
export function affectsRuntime(artefact: string): boolean {
  return artefact === "deploy" || artefact === "code";
}

export function railIndicator(status: RuntimeStatus | null | undefined): { tone: "sky" | "emerald" | "amber" | "rose"; label: string } | null {
  const { view } = runView(status);
  if (view === "launching") return { tone: "sky", label: "Launching" };
  if (view === "running") return { tone: "emerald", label: "Running" };
  if (view === "outdated") return { tone: "amber", label: "Outdated" };
  if (view === "failed") return { tone: "rose", label: "Failed" };
  return null;
}

/**
 * What P6 says about Run & Preview. `stage` is P6's own deployment stage (lib/deploy.deployHeadline); `status` is the
 * runtime status. The link is prominent only once the deployment is verified; it never bypasses a check.
 */
export function deployPreviewLink(stage: string, status: RuntimeStatus | null | undefined): {
  primary: boolean;
  tone: "sky" | "amber" | "rose" | "slate";
  text: string;
} {
  if (status && !status.available) return { primary: false, tone: "slate", text: status.reason || "Run & Preview is not available for this project." };
  if (stage === "verified") {
    return { primary: true, tone: "sky", text: "The deployment is verified. Launch the application and use it yourself in Run & Preview." };
  }
  if (stage === "failed") {
    return { primary: false, tone: "rose",
      text: "The last deployment check failed. Resolve it here first (diagnosis and repair below): Run & Preview would start the same failing image." };
  }
  if (stage === "stale") {
    return { primary: false, tone: "amber", text: "The files changed since the last check. Build and verify again, then open Run & Preview." };
  }
  return { primary: false, tone: "slate", text: "Build and start the container first, so Run & Preview runs a verified image." };
}
