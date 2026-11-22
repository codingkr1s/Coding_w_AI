import { createContext, useContext } from "react";

import type { DisplayStatus, NextAction, Runtime } from "./presentation";
import type { PhaseId, ProjectMeta } from "./types";

export interface PresentationValue {
  meta: ProjectMeta;
  run: Runtime;
  statuses: Record<PhaseId, DisplayStatus>;
  next: NextAction;
  view: string;
}

export const PresentationContext = createContext<PresentationValue | null>(null);

/** The derived presentation state of the open project (computed once per render in Workspace). */
export function usePresentation(): PresentationValue | null {
  return useContext(PresentationContext);
}
