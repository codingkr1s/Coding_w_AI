import { Check, Eye } from "lucide-react";
import { useState } from "react";

import type { DraftPreview } from "../../lib/testingApi";
import { testingApi } from "../../lib/testingApi";
import { DiffView } from "../CodeBlock";
import { Drawer } from "../Drawer";
import { Badge, Button } from "../ui";

export interface Draft {
  path: string;
  content: string;
  /** sha of the file as loaded ("" for a new file) */
  baseSha: string;
  isNew: boolean;
}

/**
 * Write or edit one test module by hand. Review is mandatory: "Check and show the diff" validates the module (path under
 * tests/, it parses, it defines tests, its markers name real requirements and criteria) and shows the exact change;
 * only that previewed content can be applied. Application code cannot be written from here.
 */
export function TestDraftDrawer({ projectId, draft, onClose, onApplied, busy }: {
  projectId: string; draft: Draft; onClose: () => void; onApplied: (path: string) => void; busy: boolean;
}) {
  const [path, setPath] = useState(draft.path);
  const [content, setContent] = useState(draft.content);
  const [preview, setPreview] = useState<DraftPreview | null>(null);
  const [previewed, setPreviewed] = useState<{ path: string; content: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const current = previewed && previewed.path === path && previewed.content === content;
  const canApply = !!preview && !!current && preview.errors.length === 0 && !preview.unchanged;

  const check = async () => {
    setError(null);
    setWorking(true);
    try {
      const p = await testingApi.preview(projectId, path.trim(), content);
      setPreview(p);
      setPreviewed({ path, content });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setWorking(false);
    }
  };
  const apply = async () => {
    if (!preview) return;
    setError(null);
    setWorking(true);
    try {
      await testingApi.apply(projectId, path.trim(), content, preview.base_sha);
      onApplied(path.trim());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setWorking(false);
    }
  };

  return (
    <Drawer width={900} onClose={onClose} title={draft.isNew ? "Add a test" : `Edit ${draft.path}`}
      description="A test module under tests/. Mark each test with @pytest.mark.requirement and, for criterion evidence, @pytest.mark.criterion."
      footer={
        <div className="flex flex-wrap items-center justify-end gap-2">
          <span className="mr-auto text-xs text-slate-500">No AI call. Nothing is written until you apply the diff; the earlier results then count as out of date until you run the tests.</span>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={check} loading={working && !canApply}><Eye className="size-4" aria-hidden /> Check and show the diff</Button>
          <Button variant="primary" disabled={!canApply || busy} loading={working && canApply} onClick={apply}>
            <Check className="size-4" aria-hidden /> Apply this diff
          </Button>
        </div>
      }>
      <label className="mb-3 block text-xs text-slate-400">
        File
        <input value={path} onChange={(e) => setPath(e.target.value)} spellCheck={false} disabled={!draft.isNew}
          className="mt-1 h-8 w-full rounded-md bg-[var(--surface-2)] px-2 font-mono text-[12.5px] text-slate-200 ring-1 ring-inset ring-[var(--line)] focus:outline-none focus:ring-[var(--accent)]/50 disabled:opacity-70" />
      </label>
      <textarea value={content} onChange={(e) => setContent(e.target.value)} spellCheck={false} aria-label="Test code"
        className="h-[42vh] w-full resize-y rounded-xl bg-[var(--code-bg)] p-4 font-mono text-[12.5px] leading-[1.6] text-slate-200 ring-1 ring-[var(--accent)]/30 focus:outline-none focus:ring-[var(--accent)]/60" />
      {error && <p role="alert" className="mt-2 text-sm tone-danger">{error}</p>}
      {preview && (
        <div className="mt-3 space-y-2" aria-live="polite">
          {!current && <p className="text-xs tone-warning">The code changed after the check. Check again before applying.</p>}
          {preview.errors.map((e, i) => <p key={i} className="text-sm tone-danger">✕ {e}</p>)}
          {preview.warnings.map((w, i) => <p key={i} className="text-xs tone-warning">! {w}</p>)}
          {preview.errors.length === 0 && (
            <p className="flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
              <Badge tone="emerald">valid</Badge> {preview.module.count} test{preview.module.count === 1 ? "" : "s"}:
              {preview.module.tests.map((t) => <span key={t.id} className="font-mono">{t.name}{t.criteria.length ? ` (${t.criteria.join(", ")})` : ""}</span>)}
              · {preview.exists ? "replaces the existing file" : "new file"}
            </p>
          )}
          {preview.unchanged ? <p className="text-xs text-slate-500">No difference to the file on disk.</p> : preview.diff && <DiffView diff={preview.diff} />}
        </div>
      )}
    </Drawer>
  );
}
