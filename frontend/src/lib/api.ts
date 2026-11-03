import type {
  ChatMessage,
  DesignResponse,
  Health,
  HistoryEntry,
  ProjectMeta,
  RequirementsDoc,
  RequirementsResponse,
  Trace,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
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

export const api = {
  health: () => request<Health>("/api/health"),
  projects: () => request<ProjectMeta[]>("/api/projects"),
  createProject: (name: string, description: string) =>
    request<ProjectMeta>("/api/projects", post({ name, description })),
  project: (id: string) =>
    request<{ meta: ProjectMeta; busy: boolean; pending_questions: boolean }>(`/api/projects/${id}`),
  chat: (id: string) => request<ChatMessage[]>(`/api/projects/${id}/chat`),
  sendMessage: (id: string, text: string) => request(`/api/projects/${id}/chat`, post({ text })),
  answers: (id: string, answers: { question_id: string; answer: string }[]) =>
    request(`/api/projects/${id}/answers`, post({ answers })),
  approve: (id: string, phase: string) => request(`/api/projects/${id}/approve`, post({ phase })),
  propagate: (id: string) => request(`/api/projects/${id}/propagate`, post()),
  requirements: (id: string) => request<RequirementsResponse>(`/api/projects/${id}/requirements`),
  saveRequirements: (id: string, doc: RequirementsDoc) =>
    request<{ version: number }>(`/api/projects/${id}/requirements`, { method: "PUT", body: JSON.stringify(doc) }),
  design: (id: string) => request<DesignResponse>(`/api/projects/${id}/design`),
  trace: (id: string) => request<Trace>(`/api/projects/${id}/trace`),
  history: (id: string) => request<HistoryEntry[]>(`/api/projects/${id}/history`),
  activity: (id: string) => request<Record<string, unknown>[]>(`/api/projects/${id}/activity`),
  diagramUrl: (id: string, name: string, version: number) => `/api/projects/${id}/diagrams/${name}.svg?v=${version}`,
};
