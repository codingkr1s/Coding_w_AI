// Run & Preview endpoints (backend/wingman/api_runtime.py). The backend owns the runtime state; the UI only shows it.
import { ApiError } from "./api";

export type RuntimeState = "launching" | "running" | "stopping" | "stopped" | "failed" | "expired";

export interface CommandRun {
  id: string;
  line: string;
  argv: string[];
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration: number;
  timed_out: boolean;
  ts: number;
}

export interface Suggestion {
  command: string;
  label: string;
  kind: "help" | "run" | "template";
  usage?: string;
}

export interface RuntimeSession {
  session_id: string;
  kind: "cli" | "asgi" | "wsgi";
  state: RuntimeState;
  stage: string;
  entrypoint: string;
  image: string;
  image_id: string;
  code_version: number;
  started_at: number;
  last_activity: number;
  url: string;
  exit_code: number | null;
  error: string;
  error_kind: string;
  error_output: string;
  volume: string;
  data_dir: string;
  limits: Record<string, string>;
  reused_image: boolean;
  suggestions: Suggestion[];
  history: CommandRun[];
}

export interface RuntimeEvent {
  id: string;
  ts: number;
  action: string;
  session?: string;
  kind?: string;
  exit_code?: number | null;
  reused?: boolean;
}

export interface RuntimeStatus {
  available: boolean;
  reason: string;
  kind: "cli" | "asgi" | "wsgi" | null;
  entrypoint: string;
  deployment: { verified: boolean; outcome: string };
  session: RuntimeSession | null;
  outdated: boolean;
  volume: string;
  events: RuntimeEvent[];
  limits: Record<string, string>;
}

export interface RuntimeLogs {
  kind: "cli" | "asgi" | "wsgi";
  stdout?: string;
  stderr?: string;
  note?: string;
  commands?: CommandRun[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

const post = (body?: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body ?? {}) });
const base = (id: string) => `/api/projects/${encodeURIComponent(id)}/runtime`;

export const runtimeApi = {
  status: (id: string) => call<RuntimeStatus>(base(id)),
  launch: (id: string) => call<{ session_id: string; state: RuntimeState }>(`${base(id)}/launch`, post()),
  command: (id: string, sid: string, line: string) => call<CommandRun>(`${base(id)}/${sid}/command`, post({ line })),
  stop: (id: string, sid: string) => call<{ state: RuntimeState }>(`${base(id)}/${sid}/stop`, post()),
  restart: (id: string, sid: string) => call<{ session_id: string }>(`${base(id)}/${sid}/restart`, post()),
  logs: (id: string, sid: string) => call<RuntimeLogs>(`${base(id)}/${sid}/logs`),
  touch: (id: string, sid: string) => call<{ ok: boolean }>(`${base(id)}/${sid}/touch`, post()),
  reset: (id: string) => call<{ removed: string }>(`${base(id)}/reset`, post({ confirm: true })),
};
