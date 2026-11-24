import { Copy, ExternalLink, Eraser, Globe, Play, RefreshCw, RotateCcw, ScrollText, Square, Terminal, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { historyStep, eventText, runView, stripAnsi } from "../lib/runtime";
import { runtimeApi, type CommandRun, type RuntimeLogs, type RuntimeStatus, type Suggestion } from "../lib/runtimeApi";
import { Modal } from "./Modal";
import { Badge, Button, Card, cn } from "./ui";

/** P6 Run & Preview: the real generated application, started in an isolated container. No AI call. */
export function RunPreview({ projectId, appName, onRunChecks, busy }: { projectId: string; appName: string; onRunChecks: () => void; busy: boolean }) {
  const [status, setStatus] = useState<RuntimeStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [logs, setLogs] = useState<RuntimeLogs | null>(null);
  const [showLogs, setShowLogs] = useState(false);

  const load = useCallback(async () => {
    try {
      setStatus(await runtimeApi.status(projectId));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const session = status?.session ?? null;
  const view = runView(status);

  // While launching, follow the backend's stages; while a web app runs, keep it from idling out and notice crashes.
  useEffect(() => {
    if (view.view !== "launching" && !(view.view === "running" && session?.kind === "asgi")) return;
    const ms = view.view === "launching" ? 1000 : 15000;
    const timer = setInterval(() => {
      if (view.view === "running" && session) void runtimeApi.touch(projectId, session.session_id).catch(() => undefined);
      void load();
    }, ms);
    return () => clearInterval(timer);
  }, [view.view, session, projectId, load]);

  const act = async (fn: () => Promise<unknown>, after?: string) => {
    setActing(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      if (after) setNotice(after);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setActing(false);
      await load();
    }
  };

  const openLogs = async () => {
    if (!session) return;
    setShowLogs((v) => !v);
    if (!showLogs) setLogs(await runtimeApi.logs(projectId, session.session_id).catch(() => null));
  };

  const kindLabel = status?.kind === "cli" ? "Command-line app" : status?.kind === "asgi" ? "Web app" : "Application";
  const running = view.view === "running" || view.view === "outdated";

  return (
    <Card className="mb-5 p-4" >
      <section aria-labelledby="run-preview-title">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="run-preview-title" className="flex items-center gap-2 text-[15px] font-semibold text-slate-100">
              {status?.kind === "asgi" ? <Globe className="size-4 text-violet-300" /> : <Terminal className="size-4 text-violet-300" />}
              Run &amp; Preview
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              {appName} · {kindLabel}
              {status?.entrypoint ? <> · <span className="font-mono">{status.entrypoint}</span></> : null}
              {" · "}Deployment {status?.deployment.verified ? "verified" : "not verified"}
              {session && running && <> · running code v{session.code_version}{session.reused_image ? " (image reused)" : ""}</>}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={view.tone}>
              <span data-testid="runtime-state">{view.label}</span>
            </Badge>
            {(view.view === "ready" || view.view === "stopped" || view.view === "expired" || view.view === "failed") && (
              <Button variant="primary" disabled={!status?.available || acting || busy} loading={acting} onClick={() => act(() => runtimeApi.launch(projectId))}>
                <Play className="size-4" /> {view.view === "ready" ? "Launch application" : "Launch again"}
              </Button>
            )}
            {running && session && (
              <>
                {session.kind === "asgi" && (
                  <Button size="sm" onClick={() => void openLogs()}>
                    <ScrollText className="size-3.5" /> Logs
                  </Button>
                )}
                <Button size="sm" disabled={acting} onClick={() => act(() => runtimeApi.restart(projectId, session.session_id))}>
                  <RotateCcw className="size-3.5" /> Restart
                </Button>
                <Button size="sm" disabled={acting} onClick={() => act(() => runtimeApi.stop(projectId, session.session_id), "The application was stopped.")}>
                  <Square className="size-3.5" /> Stop
                </Button>
              </>
            )}
            {status?.kind === "cli" && status.available && (
              <Button size="sm" variant="ghost" disabled={acting || view.view === "launching"} onClick={() => setConfirmReset(true)}>
                <Trash2 className="size-3.5" /> Reset preview data
              </Button>
            )}
          </div>
        </div>

        {error && <p role="alert" className="mb-3 rounded-lg bg-tone-danger px-3 py-2 text-sm text-rose-200 ring-1 ring-inset ring-rose-400/25">{error}</p>}
        {notice && <p role="status" className="mb-3 text-sm text-slate-300">{notice}</p>}

        {view.view === "unavailable" && status && (
          <p className="text-sm text-slate-300">{status.reason}</p>
        )}

        {view.view === "ready" && (
          <p className="max-w-3xl text-sm text-slate-300">
            {status?.kind === "cli"
              ? "Launch starts the generated program from its deployment image in an isolated container (no network, non-root, limited memory and CPU). Each command you enter then runs the real program; its data lives in a separate preview volume, never in your project folder."
              : "Launch starts the generated web application from its deployment image in an isolated container, published only on this computer (127.0.0.1). Wingman waits until it really answers, then shows its page here."}{" "}
            No AI call is made.
          </p>
        )}

        {view.view === "launching" && session && (
          <div role="status" className="flex items-center gap-2 text-sm text-slate-300">
            <span className="size-2 animate-pulse rounded-full bg-sky-400" aria-hidden /> {session.stage || "Starting"}…
          </div>
        )}

        {view.view === "outdated" && session && (
          <div className="mb-3 rounded-lg bg-tone-warning px-3 py-2 text-sm text-slate-200 ring-1 ring-inset ring-amber-400/25">
            Your preview is running an older application version (code v{session.code_version}). The files changed since it was launched.
            <Button size="sm" variant="primary" className="ml-3" disabled={acting} onClick={() => act(() => runtimeApi.launch(projectId))}>
              <RefreshCw className="size-3.5" /> Rebuild and relaunch
            </Button>
          </div>
        )}

        {view.view === "failed" && session && (
          <div className="space-y-2">
            <p className="text-sm text-rose-200">
              <b>{session.error}</b>{" "}
              <span className="text-slate-400">({failureKind(session.error_kind)})</span>
            </p>
            {session.error_output && (
              <pre tabIndex={0} role="region" aria-label="Application output" className="max-h-60 overflow-auto rounded-lg bg-[var(--code-bg)] p-3 font-mono text-[12px] text-slate-300 ring-1 ring-white/[0.07]">
                {stripAnsi(session.error_output)}
              </pre>
            )}
            <p className="text-sm text-slate-300">
              Run the deployment checks to get a diagnosis and, where Wingman recognises the problem, a repair you can review.
              <Button size="sm" className="ml-3" disabled={busy} onClick={onRunChecks}>Run deployment checks</Button>
            </p>
          </div>
        )}

        {view.view === "expired" && session && <p className="text-sm text-slate-400">{session.error}</p>}

        {running && session?.kind === "cli" && (
          <CommandConsole projectId={projectId} sessionId={session.session_id} entry={session.entrypoint} suggestions={session.suggestions} initial={session.history} onRan={load} />
        )}
        {running && session?.kind === "asgi" && session.url && <WebPreview url={session.url} appName={appName} />}

        {showLogs && logs && (
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            <LogBlock title="stdout" text={logs.stdout ?? ""} />
            <LogBlock title="stderr" text={logs.stderr ?? ""} tone="rose" />
          </div>
        )}

        {status && status.events.length > 0 && (
          <details className="mt-4 text-xs text-slate-400">
            <summary className="cursor-pointer select-none text-slate-400 hover:text-slate-200">Runtime activity (no AI calls, not part of test evidence)</summary>
            <ul className="mt-2 space-y-0.5">
              {status.events.slice(-12).reverse().map((e) => (
                <li key={e.id}>
                  <span className="font-mono text-slate-500">{new Date(e.ts * 1000).toLocaleTimeString()}</span> {eventText(e)}
                </li>
              ))}
            </ul>
            <p className="mt-2">Limits per container: {status.limits.memory} memory, {status.limits.cpus} CPU, {status.limits.pids} processes; stopped after {status.limits.idle_minutes} min without activity.</p>
          </details>
        )}
      </section>

      {confirmReset && (
        <Modal
          title="Reset the preview data?"
          alert
          onClose={() => setConfirmReset(false)}
          footer={
            <>
              <Button size="sm" variant="ghost" onClick={() => setConfirmReset(false)}>Keep the data</Button>
              <Button size="sm" variant="danger" onClick={() => {
                setConfirmReset(false);
                void act(() => runtimeApi.reset(projectId), "The preview data was reset. The next command starts with an empty database.");
              }}>Reset preview data</Button>
            </>
          }
        >
          <ul className="list-disc space-y-1 pl-5 text-sm">
            <li>Deletes only the preview volume <span className="font-mono">{status?.volume}</span> (everything created through Run &amp; Preview).</li>
            <li>Source code, requirements, design, tests, history and the files in your project folder stay unchanged.</li>
            <li>A running preview is stopped first.</li>
          </ul>
        </Modal>
      )}
    </Card>
  );
}

function failureKind(kind: string): string {
  return { build: "the image did not build", startup: "the application failed at startup", readiness: "no answer in time", crash: "it stopped while running", docker: "Docker error" }[kind] ?? kind;
}

function LogBlock({ title, text, tone }: { title: string; text: string; tone?: "rose" }) {
  return (
    <div>
      <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</div>
      <pre tabIndex={0} className={cn("max-h-56 overflow-auto rounded-lg bg-[var(--code-bg)] p-2 font-mono text-[11.5px] ring-1 ring-white/[0.07]", tone === "rose" ? "text-rose-300" : "text-slate-300")}>
        {stripAnsi(text) || "(empty)"}
      </pre>
    </div>
  );
}

function CommandConsole({ projectId, sessionId, entry, suggestions, initial, onRan }: {
  projectId: string; sessionId: string; entry: string; suggestions: Suggestion[]; initial: CommandRun[]; onRan: () => void;
}) {
  const [runs, setRuns] = useState<CommandRun[]>(initial);
  const [clearedAt, setClearedAt] = useState(0);
  const [line, setLine] = useState("");
  const [cursor, setCursor] = useState<number | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [usage, setUsage] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const history = useMemo(() => runs.map((r) => r.line), [runs]);
  const shown = runs.slice(clearedAt);
  const program = entry.split(".").pop() ?? entry;

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [runs.length]);

  const run = async (text: string) => {
    const command = text.trim();
    if (!command || running) return;
    setRunning(true);
    setError(null);
    try {
      const r = await runtimeApi.command(projectId, sessionId, command);
      setRuns((prev) => [...prev, r]);
      setLine("");
      setUsage("");
      setCursor(null);
      onRan();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
      input.current?.focus();
    }
  };

  const pick = (s: Suggestion) => {
    if (s.kind === "template") {
      setLine(`${s.command} `);
      setUsage(s.usage ?? "");
      input.current?.focus();
    } else {
      void run(s.command);
    }
  };

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400">
        Each command runs <span className="font-mono">python -m {entry}</span> with your arguments in a fresh container; data persists between commands in the preview volume. This is a command runner, not an interactive shell.
      </p>
      {suggestions.length > 0 && (
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">From the program's help</div>
          <div className="flex flex-wrap gap-1.5">
            {suggestions.map((s) => (
              <button
                key={s.command}
                type="button"
                disabled={running}
                title={s.kind === "template" ? `Insert: ${s.command}` : `Run: ${s.command}`}
                onClick={() => pick(s)}
                className="inline-flex min-h-7 items-center rounded-md px-2 font-mono text-xs text-slate-300 ring-1 ring-inset ring-[var(--line)] hover:bg-[var(--surface-2)] disabled:opacity-50"
              >
                {s.kind === "template" ? `${s.label} …` : s.command}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="overflow-hidden rounded-xl bg-[var(--code-bg)] ring-1 ring-white/[0.07]">
        <div className="flex items-center justify-between border-b border-white/[0.06] px-3 py-1.5">
          <span className="font-mono text-[11px] text-slate-500">{program} · preview session</span>
          <button type="button" className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200" onClick={() => setClearedAt(runs.length)}>
            <Eraser className="size-3" /> Clear
          </button>
        </div>
        <div role="log" aria-live="polite" aria-label="Command output" tabIndex={0} className="max-h-[46vh] min-h-40 overflow-auto px-3 py-2 font-mono text-[12.5px] leading-[1.55]">
          {shown.length === 0 && <p className="text-slate-500">Run a command, e.g. one of the suggestions above.</p>}
          {shown.map((r) => (
            <RunBlock key={r.id} run={r} program={program} />
          ))}
          <div ref={end} />
        </div>
        <form
          className="flex items-center gap-2 border-t border-white/[0.06] px-3 py-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run(line);
          }}
        >
          <label htmlFor="cli-input" className="shrink-0 font-mono text-[12.5px] text-violet-300">{program} ›</label>
          <input
            id="cli-input"
            ref={input}
            value={line}
            autoComplete="off"
            spellCheck={false}
            disabled={running}
            placeholder="court list"
            onChange={(e) => {
              setLine(e.target.value);
              setCursor(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                e.preventDefault();
                const next = historyStep(history, cursor, e.key === "ArrowUp" ? "up" : "down");
                setCursor(next.index);
                setLine(next.text);
              }
            }}
            className="min-w-0 flex-1 bg-transparent font-mono text-[12.5px] text-slate-100 placeholder:text-slate-600 focus:outline-none"
            aria-describedby="cli-hint"
          />
          <Button size="sm" variant="primary" type="submit" disabled={running || !line.trim()} loading={running}>Run</Button>
        </form>
      </div>
      {usage && line.trim() && usage.includes(line.trim().split(/\s+/).slice(0, 2).join(" ")) && (
        <p className="font-mono text-[11.5px] text-slate-400" data-testid="usage-hint">usage: {usage}</p>
      )}
      <p id="cli-hint" className="text-[11px] text-slate-500">Enter runs the command · ↑/↓ previous commands · quotes group words ("Court 1"); nothing is passed through a shell.</p>
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
    </div>
  );
}

function RunBlock({ run, program }: { run: CommandRun; program: string }) {
  const ok = run.exit_code === 0;
  const copy = () => void navigator.clipboard?.writeText([run.stdout, run.stderr].filter(Boolean).join("\n"));
  return (
    <div className="group mb-2">
      <div className="flex items-center gap-2">
        <span className="text-violet-300">{program} ›</span>
        <span className="min-w-0 flex-1 break-all text-slate-100">{run.line}</span>
        <span className={cn("shrink-0 rounded px-1.5 text-[10.5px]", ok ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300")}>
          {run.timed_out ? "timed out" : `exit ${run.exit_code}`}
        </span>
        <span className="shrink-0 text-[10.5px] text-slate-500">{run.duration}s</span>
        <button type="button" aria-label="Copy output" onClick={copy} className="shrink-0 text-slate-500 opacity-60 hover:text-slate-200 group-hover:opacity-100">
          <Copy className="size-3" />
        </button>
      </div>
      {run.stdout && <pre className="whitespace-pre-wrap break-words text-slate-300">{stripAnsi(run.stdout).replace(/\n$/, "")}</pre>}
      {run.stderr && <pre className="whitespace-pre-wrap break-words text-rose-300">{stripAnsi(run.stderr).replace(/\n$/, "")}</pre>}
    </div>
  );
}

function WebPreview({ url, appName }: { url: string; appName: string }) {
  const [key, setKey] = useState(0);
  return (
    <div className="overflow-hidden rounded-xl ring-1 ring-[var(--line)]">
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--line)] bg-[var(--surface-2)] px-3 py-1.5">
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-slate-400">{url}</span>
        <Button size="sm" variant="ghost" onClick={() => setKey((k) => k + 1)}>
          <RefreshCw className="size-3.5" /> Refresh
        </Button>
        <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex h-7 items-center gap-1 rounded-lg px-2.5 text-xs text-slate-300 hover:bg-[var(--surface)]">
          <ExternalLink className="size-3.5" /> Open in new tab
        </a>
      </div>
      <iframe
        key={key}
        src={url}
        title={`${appName} (running application)`}
        sandbox="allow-scripts allow-forms allow-same-origin allow-popups"
        referrerPolicy="no-referrer"
        className="h-[60vh] min-h-80 w-full bg-white"
      />
    </div>
  );
}
