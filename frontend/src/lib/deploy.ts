import type { DeployResponse, DeployStage } from "./types";

/** The P6 headline, derived from the backend's deployment status (never invented in the browser). */
export function deployHeadline(data: DeployResponse | null | undefined, running: boolean): {
  stage: DeployStage;
  tone: "sky" | "amber" | "rose";
  title: string;
  detail: string;
} {
  const head = baseHeadline(data, running);
  // An approved configuration without a verified container start for the current code: say both, never "deployed".
  if (data?.status?.approved && head.stage !== "verified" && head.stage !== "validating" && head.stage !== "none") {
    return { ...head, title: `Configuration approved, deployment not verified: ${head.title}`,
      detail: `${head.detail} Run the deployment checks to verify it.`.trim() };
  }
  return head;
}

function baseHeadline(data: DeployResponse | null | undefined, running: boolean): {
  stage: DeployStage;
  tone: "sky" | "amber" | "rose";
  title: string;
  detail: string;
} {
  const report = data?.report ?? null;
  const status = data?.status;
  if (!report) return { stage: "none", tone: "amber", title: "No deployment files", detail: "" };
  if (running) {
    return { stage: "validating", tone: "sky", title: "Building and starting the container…", detail: "Results appear here when the run ends." };
  }
  const stage: DeployStage = status?.stage ?? (report.verified ? "verified" : "files_ready");
  switch (stage) {
    case "verified":
      return { stage, tone: "sky", title: "Deployment verified", detail: report.outcome || "The image built, the container started and answered." };
    case "failed":
      return {
        stage,
        tone: "rose",
        title: report.outcome || status?.label || "Deployment failed",
        detail: report.diagnosis ? report.diagnosis.title : "See the failed checks below.",
      };
    case "stale":
      return {
        stage,
        tone: "amber",
        title: "Verification is out of date",
        detail: status?.reason || "Files changed after the last validation. Build and start the container again.",
      };
    case "unavailable":
      return { stage, tone: "amber", title: "Docker is not available", detail: "Nothing was built; start Docker and validate again." };
    case "static_failed":
      return { stage, tone: "rose", title: "Static checks failed", detail: "Fix the failed checks before building." };
    default:
      return {
        stage,
        tone: "amber",
        title: "Files ready; not built yet",
        detail: "The files pass static checks, but no container has been built and started.",
      };
  }
}

/** Minimal line diff (LCS) as a unified-style text for reviewing a hand edit before it is saved. */
export function lineDiff(before: string, after: string, path: string): string {
  if (before === after) return "";
  const a = before.split("\n");
  const b = after.split("\n");
  const n = a.length;
  const m = b.length;
  const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  const out = [`--- a/${path}`, `+++ b/${path}`];
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) {
      out.push(` ${a[i]}`);
      i++;
      j++;
    } else if (j < m && (i === n || lcs[i][j + 1] >= lcs[i + 1][j])) {
      out.push(`+${b[j++]}`);
    } else {
      out.push(`-${a[i++]}`);
    }
  }
  return out.join("\n");
}
