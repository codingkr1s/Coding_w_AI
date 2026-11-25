// The one next step when the code was built from an older design than the approved one. Shown on Architecture, Code
// and Maintenance with the same words, and it always opens the actual tracked change (never an empty list). Creating
// the update is deterministic (no AI call); the AI call happens only when the developer requests the code proposal.
import { ArrowRight, GitPullRequestArrow } from "lucide-react";
import { useState } from "react";

import { api } from "../lib/api";
import { codeUpdateText } from "../lib/alignment";
import type { Alignment } from "../lib/types-v2";
import { Button } from "./ui";
import { Banner } from "./ViewHeader";

export function openChange(id: string, goto: (view: string) => void) {
  try {
    sessionStorage.setItem("wingman-open-change", id);
  } catch {
    /* ignore: the Change Studio then opens the newest change */
  }
  goto("changes");
}

export function CodeUpdateBanner({ alignment, projectId, busy, goto }: {
  alignment: Alignment | null;
  projectId: string;
  busy: boolean;
  goto: (view: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const text = codeUpdateText(alignment);
  if (!alignment || !text) return null;
  const pending = alignment.pending_change;
  const create = async () => {
    setError(null);
    setCreating(true);
    try {
      const result = await api.continueDesign(projectId);
      if (result.pending_change) openChange(result.pending_change.id, goto);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCreating(false);
    }
  };
  return (
    <Banner tone="amber" icon={<GitPullRequestArrow className="mt-0.5 size-4 shrink-0" aria-hidden />}>
      <div className="font-medium">{text.title}</div>
      <p className="mt-0.5 text-slate-300">{text.detail}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {pending ? (
          <Button size="sm" variant="primary" onClick={() => openChange(pending.id, goto)}>
            {text.action} <ArrowRight className="size-3.5" aria-hidden />
          </Button>
        ) : (
          <Button size="sm" variant="primary" loading={creating} disabled={busy} onClick={() => void create()}>
            {text.action} <ArrowRight className="size-3.5" aria-hidden />
          </Button>
        )}
        <span className="text-xs text-slate-400">{text.note}</span>
      </div>
      {error && <p role="alert" className="mt-2 text-rose-300">{error}</p>}
    </Banner>
  );
}
