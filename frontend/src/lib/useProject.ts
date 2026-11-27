import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError } from "./api";
import { affectsRuntime } from "./runtime";
import type { Alignment } from "./types-v2";
import type {
  AssistAction,
  ChatContextIn,
  ChatMessage,
  DesignResponse,
  HistoryEntry,
  LLMCall,
  OperationEvent,
  ToolEvent,
  ProjectMeta,
  RequirementsDoc,
  RequirementsResponse,
  Trace,
  WingmanEvent,
} from "./types";

export interface Activity {
  agent: string;
  text: string;
  /** the operation (background job) that reported it */
  op?: string;
  ts?: number;
}

export interface ProjectState {
  tick: number;
  /** bumps on every Run & Preview event (launch, ready, command, stop, crash...): the runtime status is reloaded */
  runtimeTick: number;
  meta: ProjectMeta | null;
  busy: boolean;
  busyLabel: string;
  pendingQuestions: boolean;
  /** is the code built from the approved design, is a tracked update pending, is the drift result current */
  alignment: Alignment | null;
  chat: ChatMessage[];
  requirements: RequirementsResponse | null;
  design: DesignResponse | null;
  trace: Trace | null;
  history: HistoryEntry[];
  calls: LLMCall[];
  /** operations (background jobs) and tool executions, oldest first: the Activity inspector groups them by op id */
  ops: (OperationEvent | ToolEvent)[];
  activity: Activity | null;
  /** what the agents reported while working (recent first-to-last), so a screen can list the steps of the running job */
  trail: Activity[];
  connected: boolean;
  error: string | null;
  notFound: boolean;
}

export type ProjectActions = ReturnType<typeof useProject>["actions"];

/** Loads a project and keeps it live through the Server-Sent Events stream. */
export function useProject(projectId: string) {
  const [meta, setMeta] = useState<ProjectMeta | null>(null);
  const [tick, setTick] = useState(0);
  const [runtimeTick, setRuntimeTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [pendingQuestions, setPendingQuestions] = useState(false);
  const [alignment, setAlignment] = useState<Alignment | null>(null);
  const [chat, setChat] = useState<ChatMessage[]>([]);
  const [requirements, setRequirements] = useState<RequirementsResponse | null>(null);
  const [design, setDesign] = useState<DesignResponse | null>(null);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [calls, setCalls] = useState<LLMCall[]>([]);
  const [ops, setOps] = useState<(OperationEvent | ToolEvent)[]>([]);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [trail, setTrail] = useState<Activity[]>([]);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const alive = useRef(true);

  const report = useCallback((e: unknown) => {
    if (!alive.current) return;
    setError(e instanceof Error ? e.message : String(e));
  }, []);

  const loadProject = useCallback(async () => {
    let data;
    try {
      data = await api.project(projectId);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404 && alive.current) setNotFound(true);
      throw e;
    }
    setMeta(data.meta);
    setBusy(data.busy);
    if (!data.busy) setBusyLabel("");
    else if (data.meta.job?.label) setBusyLabel(data.meta.job.label);
    setPendingQuestions(data.pending_questions);
    setAlignment(data.alignment ?? null);
  }, [projectId]);

  const loadRequirements = useCallback(async () => setRequirements(await api.requirements(projectId)), [projectId]);
  const loadDesign = useCallback(async () => setDesign(await api.design(projectId)), [projectId]);
  const loadTrace = useCallback(async () => setTrace(await api.trace(projectId)), [projectId]);
  const loadHistory = useCallback(async () => setHistory(await api.history(projectId)), [projectId]);

  useEffect(() => {
    alive.current = true;
    setChat([]);
    setCalls([]);
    setOps([]);
    setTrail([]);
    setNotFound(false);

    Promise.all([
      loadProject(),
      loadRequirements(),
      loadDesign(),
      loadTrace(),
      loadHistory(),
      api.chat(projectId).then(setChat),
      api.activity(projectId).then((events) => {
        setCalls(events.filter((e) => e.type === "llm") as unknown as LLMCall[]);
        setOps(events.filter((e) => e.type === "operation" || e.type === "tool") as unknown as (OperationEvent | ToolEvent)[]);
        // After a reload the running job's steps are still known: they are in the stored event log.
        setTrail((events.filter((e) => e.type === "activity") as unknown as Activity[]).slice(-200));
      }),
    ]).catch(report);

    const source = new EventSource(`/api/projects/${projectId}/events`);
    // (Re)connected, also after a server restart: reload the persisted state, since events were missed meanwhile.
    source.onopen = () => {
      setConnected(true);
      setTick((t) => t + 1);          // views that load on `tick` (Tests, Code, Changes, Deploy, ...) reload too
      setRuntimeTick((t) => t + 1);   // and the Run & Preview status (events may have been missed while disconnected)
      Promise.all([loadProject(), loadHistory(), loadRequirements(), loadDesign(), loadTrace(),
        api.chat(projectId).then(setChat)]).catch(report);
    };
    source.onerror = () => setConnected(false);
    source.onmessage = (message) => {
      const event = JSON.parse(message.data) as WingmanEvent;
      switch (event.type) {
        case "chat":
          setChat((prev) => (prev.some((m) => m.id === event.message.id) ? prev : [...prev, event.message]));
          break;
        case "busy":
          setBusy(event.busy);
          setBusyLabel(event.label ?? "");
          if (!event.busy) setActivity(null);
          // Both edges reload the project: the persisted job (label, phase, op id) is what every screen reads.
          loadProject().catch(report);
          break;
        case "activity":
          setActivity({ agent: event.agent, text: event.text, op: event.op, ts: event.ts });
          setTrail((prev) => [...prev.slice(-199), { agent: event.agent, text: event.text, op: event.op, ts: event.ts }]);
          break;
        case "llm":
          setCalls((prev) => [...prev, event]);
          if (event.status === "ok" && event.total_usd !== undefined) {
            setMeta((m) => (m ? { ...m, cost: { ...m.cost, usd: event.total_usd!, calls: m.cost.calls + 1 } } : m));
          }
          if (event.status === "cached") {
            setMeta((m) => (m ? { ...m, cost: { ...m.cost, cached: (m.cost.cached ?? 0) + 1 } } : m));
          }
          break;
        case "operation":
        case "tool":
          setOps((prev) => [...prev.slice(-400), event]);
          break;
        case "phase":
          setTick((t) => t + 1);
          setMeta((m) =>
            m ? { ...m, phases: { ...m.phases, [event.phase]: { status: event.status, note: event.note, updated_at: Date.now() / 1000 } } } : m,
          );
          break;
        case "runtime":
          setRuntimeTick((t) => t + 1);
          break;
        case "artefact": {
          setTick((t) => t + 1);
          if (affectsRuntime(event.artefact)) setRuntimeTick((t) => t + 1);   // P6 and Run & Preview see the new deployment
          const loads: Promise<unknown>[] = [loadProject(), loadHistory()];
          if (event.artefact === "requirements" || event.artefact === "clarifications" || event.artefact === "suggestions" || event.artefact === "airreview") loads.push(loadRequirements());
          if (event.artefact === "design" || event.artefact === "review") loads.push(loadDesign());
          if (!["clarifications", "suggestions", "airreview", "change", "mutation", "repair_session"].includes(event.artefact)) loads.push(loadTrace());
          Promise.all(loads).catch(report);
          break;
        }
      }
    };

    return () => {
      alive.current = false;
      source.close();
    };
  }, [projectId, loadProject, loadRequirements, loadDesign, loadTrace, loadHistory, report]);

  /** Runs an action; resolves to false (and shows the error) when it failed, so callers can keep the user's input. */
  const run = useCallback(
    async (action: () => Promise<unknown>): Promise<boolean> => {
      try {
        setError(null);
        await action();
        return true;
      } catch (e) {
        report(e);
        return false;
      }
    },
    [report],
  );

  const actions = {
    /** Resolves to true when the server accepted the message; the caller keeps the draft otherwise. */
    sendMessage: async (text: string, context?: ChatContextIn | null): Promise<boolean> => {
      try {
        setError(null);
        await api.sendMessage(projectId, text, context);
        return true;
      } catch (e) {
        report(e);
        return false;
      }
    },
    rereviewDesign: () => run(() => api.rereviewDesign(projectId)),
    resolveDesignProposal: (proposalId: string, decision: "accept" | "reject") =>
      run(() => api.resolveDesignProposal(projectId, proposalId, decision)),
    assist: (action: AssistAction, requirementId: string, text?: string) => run(() => api.assist(projectId, action, requirementId, text)),
    reviewRequirements: () => run(() => api.reviewRequirements(projectId)),
    /** Applies an accepted proposal through the normal edit path (versioning, approval reopening, stale marking). */
    resolveSuggestion: (suggestionId: string, decision: "accept" | "reject") =>
      run(async () => {
        await api.resolveSuggestion(projectId, suggestionId, decision);
        await Promise.all([loadRequirements(), loadProject(), loadTrace(), loadHistory()]);
      }),
    resolveIssue: (issueId: string, decision: "accept" | "dismiss") =>
      run(async () => {
        await api.resolveIssue(projectId, issueId, decision);
        await Promise.all([loadRequirements(), loadProject(), loadTrace(), loadHistory()]);
      }),
    submitAnswers: (answers: { question_id: string; answer: string }[]) => run(() => api.answers(projectId, answers)),
    approve: (phase: string, overrideReason?: string) => run(() => api.approve(projectId, phase, overrideReason)),
    propagate: () => run(() => api.propagate(projectId)),
    /** deterministic design repairs (no AI call) */
    repairDesign: (repairIds: string[]) => run(() => api.repairDesign(projectId, repairIds)),
    /** one targeted Architect revision for the chosen root causes (an AI call) */
    fixDesign: (groupKeys: string[]) => run(() => api.fixDesign(projectId, groupKeys)),
    saveRequirements: (doc: RequirementsDoc) =>
      run(async () => {
        await api.saveRequirements(projectId, doc);
        await Promise.all([loadRequirements(), loadProject(), loadTrace(), loadHistory()]);
      }),
    dismissError: () => setError(null),
    /** Any API call whose failure the user must see (job buttons in Deploy, Maintenance, Run & Preview). */
    call: (fn: () => Promise<unknown>) => run(fn),
  };

  const state: ProjectState = {
    tick,
    runtimeTick,
    meta,
    busy,
    busyLabel,
    pendingQuestions,
    alignment,
    chat,
    requirements,
    design,
    trace,
    history,
    calls,
    ops,
    activity,
    trail,
    connected,
    error,
    notFound,
  };
  return { state, actions };
}
