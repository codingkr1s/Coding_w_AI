import { FileCode2, PenLine } from "lucide-react";
import { useEffect, useState } from "react";

import type { TestInventory } from "../../lib/testingApi";
import { testingApi } from "../../lib/testingApi";
import { CodeBlock } from "../CodeBlock";
import { Drawer } from "../Drawer";
import { Badge, Button, cn } from "../ui";

/**
 * The test modules that exist, read from the source (AST) without running anything: how many tests each holds and which
 * requirements and criteria they are marked for. Opening a file shows it with the P4 code viewer.
 */
export function TestFiles({ projectId, inventory, outcomes, onEdit }: {
  projectId: string;
  inventory: TestInventory;
  /** test id -> outcome of the latest run, when one exists */
  outcomes: Record<string, string>;
  onEdit: (path: string, content: string, sha: string) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string[]>([]);
  return (
    <div data-test-files>
      <p className="mb-3 text-xs text-slate-500">
        {inventory.files.length} test file{inventory.files.length === 1 ? "" : "s"} · {inventory.total} test{inventory.total === 1 ? "" : "s"}
        {inventory.parametrised > 0 && ` (${inventory.parametrised} parametrised: their variants appear after a run)`} ·
        {" "}{inventory.functional_with_tests}/{inventory.functional} functional requirements have a marked test ·
        {" "}{inventory.criteria_marked}/{inventory.criteria_total} acceptance criteria have a criterion marker. {inventory.note}
      </p>
      <ul className="divide-y divide-[var(--line)] rounded-lg ring-1 ring-inset ring-[var(--line)]">
        {inventory.files.map((m) => {
          const isOpen = expanded.includes(m.path);
          return (
            <li key={m.path} className="px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <button onClick={() => setExpanded(isOpen ? expanded.filter((p) => p !== m.path) : [...expanded, m.path])} aria-expanded={isOpen}
                  className="flex min-w-0 flex-1 items-center gap-2 text-left">
                  <FileCode2 className="size-4 shrink-0 text-slate-500" aria-hidden />
                  <span className="min-w-0 truncate font-mono text-[12.5px] text-slate-200">{m.path}</span>
                </button>
                <Badge tone="slate">{m.category}</Badge>
                {m.origin === "developer-edit" && <Badge tone="violet">added by you</Badge>}
                {m.syntax_error && <Badge tone="rose">does not parse</Badge>}
                <span className="text-xs tabular-nums text-slate-500">{m.count} test{m.count === 1 ? "" : "s"}</span>
                <Button size="sm" variant="ghost" onClick={() => setOpen(m.path)}>Open</Button>
              </div>
              {isOpen && (
                <ul className="mt-2 space-y-1 pl-6 text-xs">
                  {m.tests.map((t) => {
                    const o = outcomes[t.id] ?? Object.entries(outcomes).find(([k]) => k.startsWith(t.id + "["))?.[1];
                    return (
                      <li key={t.id} className="flex flex-wrap items-center gap-1.5">
                        <span className={cn("size-1.5 rounded-full", o === "passed" ? "bg-emerald-400" : o === "failed" || o === "error" ? "bg-rose-400" : "bg-slate-500")} aria-hidden />
                        <span className="font-mono text-slate-300">{t.name}</span>
                        {t.parametrised && <span className="text-slate-500">(parametrised)</span>}
                        {t.requirement_ids.map((r) => <span key={r} className="font-mono text-[11px] text-slate-500">{r}</span>)}
                        {t.criteria.map((c) => <span key={c} className="rounded bg-[var(--surface-2)] px-1 font-mono text-[10.5px] text-slate-400">{c}</span>)}
                        {!t.requirement_ids.length && <span className="tone-warning">no requirement marker</span>}
                      </li>
                    );
                  })}
                  {!m.tests.length && <li className="text-slate-500">No test functions found.</li>}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
      {open && <FileDrawer projectId={projectId} path={open} onClose={() => setOpen(null)} onEdit={onEdit} />}
    </div>
  );
}

function FileDrawer({ projectId, path, onClose, onEdit }: { projectId: string; path: string; onClose: () => void; onEdit: TestFilesEdit }) {
  const [file, setFile] = useState<{ content: string; sha: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    testingApi.file(projectId, path).then(setFile, (e) => setError(e instanceof Error ? e.message : String(e)));
  }, [projectId, path]);
  return (
    <Drawer title={path} description="Test module (read-only view). Edits go through a reviewed diff." onClose={onClose} width={860}
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Close</Button>
          <Button disabled={!file} onClick={() => { onEdit(path, file!.content, file!.sha); onClose(); }}>
            <PenLine className="size-4" aria-hidden /> Edit this file
          </Button>
        </div>
      }>
      {error && <p role="alert" className="text-sm tone-danger">{error}</p>}
      {file ? <CodeBlock code={file.content} path={path} /> : !error && <p className="text-sm text-slate-500">Loading…</p>}
    </Drawer>
  );
}

type TestFilesEdit = (path: string, content: string, sha: string) => void;
