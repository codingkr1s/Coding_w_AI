import assert from "node:assert/strict";
import { test } from "node:test";

import { deployHeadline, lineDiff } from "./deploy.ts";
import type { DeployResponse } from "./types.ts";

const report = (extra: Partial<NonNullable<DeployResponse["report"]>> = {}): NonNullable<DeployResponse["report"]> => ({
  spec: null,
  files: ["Dockerfile"],
  checks: [],
  commands: [],
  verified: false,
  ...extra,
});

test("a failed startup shows the real outcome, not 'not verified yet'", () => {
  const h = deployHeadline(
    { report: report({ validated: true, outcome: "Image built. Application startup failed." }), status: { stage: "failed", label: "x", current: true, reason: "" } },
    false,
  );
  assert.equal(h.tone, "rose");
  assert.equal(h.title, "Image built. Application startup failed.");
});

test("files ready but not built before any validation", () => {
  const h = deployHeadline({ report: report(), status: { stage: "files_ready", label: "", current: false, reason: "" } }, false);
  assert.match(h.title, /not built yet/);
});

test("stale verification uses the backend's reason", () => {
  const h = deployHeadline(
    { report: report({ verified: true, validated: true }), status: { stage: "stale", label: "", current: false, reason: "since then changed: run.sh" } },
    false,
  );
  assert.equal(h.stage, "stale");
  assert.match(h.detail, /run\.sh/);
});

test("while validating, the running state replaces old results", () => {
  const h = deployHeadline(
    { report: report({ validated: true, outcome: "Image built. Application startup failed." }), status: { stage: "failed", label: "", current: true, reason: "" } },
    true,
  );
  assert.equal(h.stage, "validating");
});

test("lineDiff marks added lines and keeps unchanged ones", () => {
  const d = lineDiff("FROM x\nUSER app\n", "FROM x\nWORKDIR /data\nUSER app\n", "Dockerfile");
  assert.match(d, /\+WORKDIR \/data/);
  assert.doesNotMatch(d, /-USER app/);
  assert.equal(lineDiff("a", "a", "f"), "");
});

test("B8: an approved configuration without a verified container start is labelled as such", () => {
  const h = deployHeadline({ report: report(), status: { stage: "files_ready", label: "Files ready; not built yet", current: false, reason: "", approved: true, verified: false } }, false);
  assert.match(h.title, /^Configuration approved, deployment not verified/);
  assert.match(h.detail, /Run the deployment checks/);
  const ok = deployHeadline({ report: report({ verified: true, validated: true }), status: { stage: "verified", label: "Deployment verified", current: true, reason: "", approved: true, verified: true } }, false);
  assert.equal(ok.title, "Deployment verified");
});
