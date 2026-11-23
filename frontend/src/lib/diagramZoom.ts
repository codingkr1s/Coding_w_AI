// Zoom rules for the UML viewer. Pure functions so they can be tested without a browser.
//
// The default view must stay readable: a huge diagram is not shrunk until it "fits" with 6-pixel text. It is shown at
// a readable size instead, and the developer pans, zooms out, or fits the whole diagram on request.

export interface Size {
  w: number;
  h: number;
}

/** Below this scale PlantUML's 13–14px text gets hard to read (about 9–10px on screen). */
export const READABLE = 0.7;
export const MIN_ZOOM = 0.1;
export const MAX_ZOOM = 4;
const PADDING = 48;

const clamp = (v: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, v));

/** The scale at which the whole diagram fits the viewport (both directions), never enlarged beyond 100%. */
export function fitAll(natural: Size, viewport: Size): number {
  return clamp(Math.min(1, (viewport.w - PADDING) / natural.w, (viewport.h - PADDING) / natural.h));
}

/** The scale at which the width fits, never enlarged beyond 100%. */
export function fitWidth(natural: Size, viewport: Size): number {
  return clamp(Math.min(1, (viewport.w - PADDING) / natural.w));
}

/**
 * The first view: the full width when that is still readable, otherwise a readable size (the developer pans).
 * Small diagrams are shown at 100%.
 */
export function initialZoom(natural: Size, viewport: Size): { scale: number; clipped: boolean } {
  const width = fitWidth(natural, viewport);
  if (width >= READABLE) return { scale: width, clipped: false };
  return { scale: READABLE, clipped: true };
}

/** One zoom step in or out (multiplicative, so steps feel equal at every size). */
export function step(scale: number, direction: 1 | -1): number {
  return clamp(direction > 0 ? scale * 1.25 : scale / 1.25);
}

/**
 * Where to scroll after a zoom so the point under `anchor` (viewport coordinates, e.g. the centre) stays in place.
 */
export function keepAnchor(scroll: { left: number; top: number }, anchor: { x: number; y: number }, from: number, to: number): { left: number; top: number } {
  const ratio = to / from;
  return {
    left: Math.max(0, (scroll.left + anchor.x) * ratio - anchor.x),
    top: Math.max(0, (scroll.top + anchor.y) * ratio - anchor.y),
  };
}

/** Height of the inline viewer: as tall as the diagram needs, capped, so small diagrams have no inner scrollbar. */
export function frameHeight(natural: Size, scale: number, cap: number): number {
  return Math.max(320, Math.min(cap, Math.round(natural.h * scale + PADDING)));
}
