// P5 authoring and inventory endpoints (backend/wingman/tests_authoring.py). Kept apart from api.ts so the Tests
// screen's contracts live in one place.
import { ApiError } from "./api";

export interface InventoryTest {
  name: string;
  id: string;
  requirement_ids: string[];
  /** "REQ-3#2" */
  criteria: string[];
  parametrised: boolean;
}

export interface InventoryModule {
  path: string;
  category: string;
  tests: InventoryTest[];
  count: number;
  syntax_error: string;
  lines: number;
  origin: string;
}

export interface TestInventory {
  files: InventoryModule[];
  total: number;
  parametrised: number;
  requirements: Record<string, number>;
  criteria: Record<string, number>;
  functional_with_tests: number;
  functional: number;
  criteria_marked: number;
  criteria_total: number;
  code_version: number;
  note: string;
}

export interface DraftPreview {
  errors: string[];
  warnings: string[];
  module: InventoryModule;
  path: string;
  exists: boolean;
  base_sha: string;
  diff: string;
  unchanged: boolean;
}

/** tools/evidence.py Currency: is the latest run still evidence for the current code? */
export interface EvidenceCurrency {
  state: "current" | "equivalent" | "stale" | "none";
  evidence_version: number;
  current_version: number;
  reason: string;
  changed: string[];
  ignored: string[];
  comment_only: string[];
  valid: boolean;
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

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const testingApi = {
  inventory: (id: string) => call<TestInventory>(`/api/projects/${id}/tests/inventory`),
  file: (id: string, path: string) => call<{ path: string; content: string; sha: string }>(`/api/projects/${id}/tests/file?path=${encodeURIComponent(path)}`),
  preview: (id: string, path: string, content: string) => call<DraftPreview>(`/api/projects/${id}/tests/draft/preview`, post({ path, content })),
  apply: (id: string, path: string, content: string, baseSha: string) =>
    call<{ version: number; path: string; tests: string[] }>(`/api/projects/${id}/tests/draft/apply`, post({ path, content, base_sha: baseSha })),
  targeted: (id: string, criteria: string[]) => call<{ change_id: string; request: string }>(`/api/projects/${id}/tests/targeted`, post({ criteria })),
};
