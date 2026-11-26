// What the Assistant sends with a message and when a draft may be sent. Pure functions (unit-tested).
import type { ChatContextIn } from "./types";

/** The server accepts at most this many characters; checked before anything is sent or cleared. */
export const MAX_MESSAGE = 8000;

export interface OpenItems {
  file?: string;
  change_id?: string;
}

/** The context sent with a message: exactly what the context bar shows, nothing the page does not display.
 *  A requirement in focus wins over a selected graph element (the Analyst panel is the narrower context). */
export function chatContextOf(view: string, focusId: string | null, selected: string | null, open: OpenItems): ChatContextIn {
  const ctx: ChatContextIn = { view };
  if (focusId) ctx.requirement_id = focusId;
  if (selected && !focusId && /^[\w:./ -]{1,200}$/.test(selected)) ctx.element = selected;
  if (open.file) ctx.file = open.file;
  if (open.change_id) ctx.change_id = open.change_id;
  return ctx;
}

/** Why a draft cannot be sent yet, or null. The draft itself is never touched. */
export function draftProblem(text: string, busy: boolean, sending: boolean): string | null {
  const body = text.trim();
  if (!body) return "empty";
  if (busy || sending) return "busy";
  if (body.length > MAX_MESSAGE) return `The message has ${body.length} characters; the limit is ${MAX_MESSAGE}. Shorten it; your text is kept.`;
  return null;
}

/** Does a requirement focus survive moving to another page? Only on P1, or when the developer kept it. */
export function keepsRequirementFocus(view: string, pinned: boolean): boolean {
  return view === "requirements" || pinned;
}
