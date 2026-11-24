import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { runView } from "./runtime";
import { runtimeApi, type RuntimeStatus } from "./runtimeApi";

export interface RuntimeValue {
  status: RuntimeStatus | null;
  error: string | null;
  /** reload the status from the backend (the backend owns sessions; this only mirrors them) */
  load: () => Promise<void>;
}

/**
 * The Run & Preview status of one project, kept at workspace level so the sidebar, P6 and the Run & Preview page show
 * the same backend session, and leaving the page neither stops it nor starts a second one.
 *
 * Reloaded on every runtime event from the event stream; polled every second while launching (the stages), and every
 * 15 s while a session runs so a crash or an idle expiry is noticed even without an event. Polling never keeps a session
 * alive: only the open web preview reports activity (see `RunPreviewView`).
 */
export function useRuntime(projectId: string, runtimeTick: number): RuntimeValue {
  const [status, setStatus] = useState<RuntimeStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);

  const load = useCallback(async () => {
    try {
      const next = await runtimeApi.status(projectId);
      if (!alive.current) return;
      setStatus(next);
      setError(null);
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    }
  }, [projectId]);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    void load();
  }, [load, runtimeTick]);

  const view = runView(status).view;
  useEffect(() => {
    if (view !== "launching" && view !== "running" && view !== "outdated") return;
    const timer = setInterval(() => void load(), view === "launching" ? 1000 : 15000);
    return () => clearInterval(timer);
  }, [view, load]);

  return { status, error, load };
}

export const RuntimeContext = createContext<RuntimeValue | null>(null);

export function useRuntimeContext(): RuntimeValue {
  const value = useContext(RuntimeContext);
  if (!value) throw new Error("useRuntimeContext outside a project workspace");
  return value;
}
