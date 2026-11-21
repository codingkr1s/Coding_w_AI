import { AlertTriangle, CircleCheckBig, Code, FileCode2, Hammer, Pencil, Save, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { api } from "../lib/api";
import { useRemote } from "../lib/useRemote";
import { CodeBlock } from "./CodeBlock";
import { GateDialog } from "./GateDialog";
import { ViewHeader, Banner } from "./ViewHeader";
import { Badge, Button, Card, cn, EmptyState, RefChip, SectionTitle } from "./ui";
import type { ViewProps } from "./Workspace";

const KIND_TONE = { source: "emerald", test: "sky", config: "amber", deploy: "violet", doc: "slate" } as const;

export function CodeView({ state, actions, selected, onSelect }: ViewProps) {
  const projectId = state.meta!.id;
  const phase = state.meta!.phases.code;
  const designApproved = state.meta!.phases.design.status === "approved";
  const { data, error, reload } = useRemote(() => api.code(projectId), state.tick);
  const [path, setPath] = useState<string | null>(null);
  const [content, setContent] = useState("");
  const [draft, setDraft] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [gate, setGate] = useState(false);

  const files = data?.files ?? [];
  const current = files.find((f) => f.path === path) ?? null;

  useEffect(() => {
    if (!path && files.length) setPath(files.find((f) => f.kind === "source")?.path ?? files[0].path);
  }, [files, path]);

  // Switching files discards an open draft; background events (tick) must never do that.
  useEffect(() => {
    setDraft(null);
  }, [projectId, path]);

  useEffect(() => {
    if (!path || draft !== null) return;
    setFileError(null);
    api
      .codeFile(projectId, path)
      .then((r) => setContent(r.content))
      .catch((e: Error) => setFileError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, path, state.tick]);

  const tree = useMemo(() => {
    const groups = new Map<string, typeof files>();
    for (const f of files) {
      const dir = f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : ".";
      groups.set(dir, [...(groups.get(dir) ?? []), f]);
    }
    return [...groups.entries()].sort(([a], [b]) => (a === "." ? -1 : b === "." ? 1 : a.localeCompare(b)));
  }, [files]);

  const manifest = data?.manifest;
  const blocking = manifest?.deviations.filter((d) => d.severity === "error") ?? [];
  const edited = files.filter((f) => f.edited);

  if (!manifest) {
    return (
      <div className="px-8 py-8">
        <ViewHeader code="P4" title="Code" subtitle="The Developer implements the approved design, layer by layer." status={phase.status} />
        {phase.status === "failed" && (
          <Banner tone="rose" icon={<AlertTriangle className="size-4" />}>
            {phase.note}. You can retry.
          </Banner>
        )}
        <EmptyState icon={<Code className="size-5" />} title={designApproved ? "Ready to generate code" : "Approve the design first"}>
          {designApproved
            ? "Classes, methods and signatures follow the class diagram exactly; every file records which design elements and requirements it implements."
            : "Code is generated from the approved design, never from the original idea."}
          <div className="mt-4">
            <Button variant="primary" disabled={!designApproved || state.busy} loading={state.busy} onClick={() => api.generateCode(projectId)}>
              <Hammer className="size-4" /> Generate code
            </Button>
          </div>
        </EmptyState>
        {error && <p className="mt-3 text-sm text-rose-300">{error}</p>}
      </div>
    );
  }

  const save = async () => {
    if (draft === null || !path) return;
    try {
      await api.saveCodeFile(projectId, path, draft);
      setContent(draft);
      setDraft(null);
      await reload();
    } catch (e) {
      setFileError((e as Error).message);
    }
  };

  return (
    <div className="px-8 py-8">
      <ViewHeader
        code="P4"
        title="Code"
        subtitle="Generated from the approved design. Every file lists the UML elements and requirements it implements."
        status={phase.status}
        version={data?.version}
        actions={
          <>
            <Button disabled={state.busy} onClick={() => api.generateCode(projectId, false)}>
              <Hammer className="size-4" /> Regenerate
            </Button>
            {phase.status !== "approved" && (
              <Button
                variant="primary"
                disabled={state.busy || phase.status === "stale"}
                onClick={() => setGate(true)}
              >
                <CircleCheckBig className="size-4" /> Approve code
              </Button>
            )}
          </>
        }
      />

      {phase.status === "stale" && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" />}>
          The design or requirements changed after this code was generated ({phase.note}). Regenerate, or use Maintenance → “Update code from design”.
        </Banner>
      )}
      {manifest.conflicts.length > 0 && (
        <Banner tone="amber" icon={<AlertTriangle className="size-4" />}>
          Not overwritten because you edited them: <span className="font-mono">{manifest.conflicts.join(", ")}</span>. Regenerating with overwrite would discard your edits.
        </Banner>
      )}
      {blocking.length > 0 && (
        <Banner tone="rose" icon={<AlertTriangle className="size-4" />}>
          <b>{blocking.length} blocking deviation(s) from the design</b>
          <ul className="mt-1 list-disc pl-5 text-[13px]">
            {blocking.map((d, i) => (
              <li key={i}>
                <span className="font-mono">{d.element}</span>: {d.message}
              </li>
            ))}
          </ul>
        </Banner>
      )}

      <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
        <Card className="max-h-[70vh] overflow-y-auto p-2">
          {tree.map(([dir, group]) => (
            <div key={dir} className="mb-2">
              <div className="px-2 py-1 font-mono text-[11px] text-slate-500">{dir === "." ? "/" : `${dir}/`}</div>
              {group.map((f) => (
                <button
                  key={f.path}
                  onClick={() => setPath(f.path)}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[13px]",
                    path === f.path ? "bg-white/[0.08] text-slate-100" : "text-slate-300 hover:bg-white/[0.04]",
                  )}
                >
                  <FileCode2 className="size-3.5 shrink-0 text-slate-500" />
                  <span className="min-w-0 flex-1 truncate">{f.path.split("/").pop()}</span>
                  {f.edited && <Badge tone="amber">edited</Badge>}
                  <Badge tone={KIND_TONE[f.kind]}>{f.kind}</Badge>
                </button>
              ))}
            </div>
          ))}
          {edited.length > 0 && (
            <p className="px-2 pt-2 text-[11px] text-amber-300/80">{edited.length} file(s) edited after generation: see Maintenance.</p>
          )}
        </Card>

        <div className="min-w-0">
          {current && (
            <Card className="mb-3 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm text-slate-100">{current.path}</span>
                <Badge tone="slate">
                  {current.origin} · gen {current.generation}
                </Badge>
                <div className="ml-auto flex gap-2">
                  {draft === null ? (
                    <Button size="sm" onClick={() => setDraft(content)} disabled={state.busy}>
                      <Pencil className="size-3.5" /> Edit
                    </Button>
                  ) : (
                    <>
                      <Button size="sm" variant="primary" onClick={save}>
                        <Save className="size-3.5" /> Save
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>
                        <X className="size-3.5" /> Cancel
                      </Button>
                    </>
                  )}
                </div>
              </div>
              {(current.elements.length > 0 || current.requirement_ids.length > 0) && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                  <span>Implements</span>
                  {current.elements.map((e) => (
                    <RefChip key={e} id={e} onSelect={onSelect} active={selected === e} />
                  ))}
                  {current.requirement_ids.length > 0 && <span className="ml-2">for</span>}
                  {current.requirement_ids.map((r) => (
                    <RefChip key={r} id={r} onSelect={onSelect} active={selected === r} />
                  ))}
                </div>
              )}
              {current.edited && draft === null && (
                <p className="mt-2 text-xs text-amber-300/90">Edited after generation. Saving more changes keeps it flagged until you reconcile in Maintenance.</p>
              )}
            </Card>
          )}
          {fileError && <p className="mb-2 text-sm text-rose-300">{fileError}</p>}
          {draft === null ? (
            <CodeBlock code={content} path={path ?? undefined} className="max-h-[62vh]" />
          ) : (
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              spellCheck={false}
              aria-label={`Edit ${path}`}
              className="h-[62vh] w-full resize-none rounded-xl bg-[var(--code-bg)] p-4 font-mono text-[12.5px] leading-[1.6] text-slate-200 ring-1 ring-indigo-400/40 focus:outline-none"
            />
          )}
          {manifest.deviations.length > 0 && (
            <Card className="mt-4 p-4">
              <SectionTitle>Deviations from the design ({manifest.deviations.length})</SectionTitle>
              <ul className="space-y-1.5 text-sm">
                {manifest.deviations.map((d, i) => (
                  <li key={i} className="flex gap-2">
                    <Badge tone={d.severity === "error" ? "rose" : d.severity === "warning" ? "amber" : "slate"}>{d.severity}</Badge>
                    <span className="font-mono text-slate-400">{d.element}</span>
                    <span className="text-slate-300">{d.message}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
      {gate && (
        <GateDialog
          info={{
            title: `Approve code v${data?.version ?? ""}?`,
            action: "Approve code",
            happens: "The Tester derives tests from the requirements and runs them against this code in the sandbox.",
            changes: [`${files.length} files from design v${manifest.design_version}`],
            verified: [blocking.length ? `${blocking.length} blocking deviation(s) from the design` : "Structure matches the design (AST comparison)"],
            notVerified: ["Behaviour: no tests have run against this version yet", ...(edited.length ? [`${edited.length} file(s) edited by hand`] : [])],
            undo: "Approval can be revisited: editing the code or the design reopens it. Every version stays in the history.",
            blockers: blocking.map((d) => `${d.element}: ${d.message}`),
          }}
          onCancel={() => setGate(false)}
          onConfirm={(reason) => {
            setGate(false);
            void actions.approve("code", reason);
          }}
        />
      )}
    </div>
  );
}
