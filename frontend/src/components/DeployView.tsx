import { AlertTriangle, Check, CircleCheckBig, Container, Hammer, Rocket, X } from "lucide-react";

import { api } from "../lib/api";
import { useState } from "react";

import { useRemote } from "../lib/useRemote";
import { GateDialog } from "./GateDialog";
import { Banner, ViewHeader } from "./ViewHeader";
import { Badge, Button, Card, EmptyState, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const CHECK_TONE = { passed: "emerald", failed: "rose", unavailable: "amber", skipped: "slate" } as const;

export function DeployView({ state, actions }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.deploy;
  const testsApproved = state.meta!.phases.tests.status === "approved";
  const { data } = useRemote(() => api.deploy(projectId), state.tick);
  const report = data?.report ?? null;
  const [gate, setGate] = useState(false);

  return (
    <div className="mx-auto max-w-[1280px] px-6 py-6">
      <ViewHeader
        code="P6"
        title="Deployment"
        subtitle="Dockerfile, Compose file and start scripts generated from the design and the code, then checked for real."
        status={phase.status}
        actions={
          <>
            <Button disabled={!testsApproved || state.busy} onClick={() => api.generateDeploy(projectId)}>
              <Rocket className="size-4" /> {report ? "Regenerate files" : "Generate deployment files"}
            </Button>
            {report && (
              <Button variant="primary" disabled={state.busy} loading={state.busy} onClick={() => api.validateDeploy(projectId)}>
                <Hammer className="size-4" /> Build and start container
              </Button>
            )}
            {report && phase.status !== "approved" && (
              <Button onClick={() => setGate(true)} disabled={state.busy}>
                <CircleCheckBig className="size-4" /> Approve
              </Button>
            )}
          </>
        }
      />

      {!report && (
        <EmptyState icon={<Container className="size-5" />} title={testsApproved ? "No deployment files yet" : "Approve the tests first"}>
          Deployment files are only generated for tested code.
        </EmptyState>
      )}

      {report && (
        <>
          {report.verified ? (
            <Banner tone="sky" icon={<Check className="size-4" />}>
              <b>Verified:</b> the image built, the container started and answered. This is evidence from a real run.
            </Banner>
          ) : (
            <Banner tone="amber" icon={<AlertTriangle className="size-4" />}>
              <b>Not verified yet.</b> The files exist and pass static checks, but no container has been built and started
              {phase.status === "blocked" ? " (Docker is not available)" : ""}.
            </Banner>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <Card className="p-4">
              <SectionTitle>Checks</SectionTitle>
              <ul className="space-y-2 text-sm">
                {report.checks.map((c) => (
                  <li key={c.name} className="flex gap-2">
                    <Badge tone={CHECK_TONE[c.status]}>
                      {c.status === "passed" ? <Check className="size-3" /> : c.status === "failed" ? <X className="size-3" /> : null}
                      {c.status}
                    </Badge>
                    <div className="min-w-0">
                      <div className="text-slate-200">{c.name}</div>
                      {c.detail && <div className="whitespace-pre-wrap break-words font-mono text-[11.5px] text-slate-500">{c.detail}</div>}
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
            <div className="space-y-5">
              <Card className="p-4">
                <SectionTitle>How to run it (outside Wingman)</SectionTitle>
                <p className="mb-2 text-xs text-slate-500">Open the project folder, then its app/ subfolder:</p>
                <pre className="overflow-auto rounded-lg bg-[var(--surface-2)] p-3 font-mono text-xs text-slate-300">{report.commands.join("\n")}</pre>
              </Card>
              {report.spec && (
                <Card className="p-4">
                  <SectionTitle>Start-up plan</SectionTitle>
                  <dl className="grid grid-cols-[110px_1fr] gap-y-1 text-sm">
                    <dt className="text-slate-500">Entry point</dt>
                    <dd className="font-mono text-slate-200">{report.spec.entrypoint}</dd>
                    <dt className="text-slate-500">Port / health</dt>
                    <dd className="font-mono text-slate-200">
                      {report.spec.port || "–"} {report.spec.health_path}
                    </dd>
                    <dt className="text-slate-500">Environment</dt>
                    <dd className="font-mono text-slate-200">{report.spec.env_vars.join(", ") || "none"}</dd>
                    <dt className="text-slate-500">Data volume</dt>
                    <dd className="font-mono text-slate-200">{report.spec.data_dir || "none"}</dd>
                  </dl>
                </Card>
              )}
              <Card className="p-4">
                <SectionTitle>Generated files</SectionTitle>
                <div className="flex flex-wrap gap-1.5">
                  {report.files.map((f) => (
                    <Badge key={f} tone="violet">
                      {f}
                    </Badge>
                  ))}
                </div>
              </Card>
            </div>
          </div>
        </>
      )}
      {gate && report && (
        <GateDialog
          info={{
            title: "Approve the deployment?",
            action: "Approve deployment",
            happens: "Maintenance becomes active: changes, bug reports and drift go through the Change Studio from here on.",
            changes: [`${report.files.length} deployment file(s)`],
            verified: report.verified ? ["The image was built, the container started and answered"] : [],
            notVerified: report.verified ? [] : ["No container has been built and started for this code yet"],
            undo: "A later code change marks the deployment out of date; validate it again then.",
          }}
          onCancel={() => setGate(false)}
          onConfirm={() => {
            setGate(false);
            void actions.approve("deploy");
          }}
        />
      )}
    </div>
  );
}
