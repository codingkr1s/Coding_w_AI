import { Check, Copy, ExternalLink, FileCode2, Loader2, Maximize, Minimize, Scan, TriangleAlert, ZoomIn, ZoomOut } from "lucide-react";
import { type KeyboardEvent, type MouseEvent, type PointerEvent, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { api } from "../lib/api";
import { fitAll, frameHeight, initialZoom, keepAnchor, step, type Size } from "../lib/diagramZoom";
import { linkToRef } from "../lib/refs";
import type { DiagramView } from "../lib/types";
import { Button, cn } from "./ui";

/**
 * One UML diagram as a vector SVG. Opens at a readable size (a huge diagram is not shrunk to tiny text); the developer
 * pans by dragging, zooms around the centre, fits the whole diagram, returns to 100%, or opens an expanded view that
 * covers the screen (also the assistant). Clicking an element traces it; the selected element is scrolled into view.
 */
export function DiagramViewer({
  projectId,
  view,
  version,
  selected,
  onSelect,
}: {
  projectId: string;
  view: DiagramView;
  version: number;
  selected: string | null;
  onSelect: (ref: string) => void;
}) {
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scale, setScale] = useState<number | null>(null);
  const [clipped, setClipped] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [showSource, setShowSource] = useState(false);
  const [copied, setCopied] = useState(false);
  const [viewport, setViewport] = useState<Size>({ w: 0, h: 0 });
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
  const pendingScroll = useRef<{ left: number; top: number } | null>(null);
  const url = api.diagramUrl(projectId, view.name, version);

  useEffect(() => {
    const controller = new AbortController();
    setSvg(null);
    setError(null);
    setScale(null);
    fetch(url, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail ?? response.statusText);
        }
        const problem = response.headers.get("X-Diagram-Error");
        if (problem) setError(`PlantUML reported: ${problem}`);
        setSvg(await response.text());
      })
      .catch((e: Error) => {
        if (e.name !== "AbortError") setError(e.message);
      });
    return () => controller.abort();
  }, [url]);

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setViewport({ w: element.clientWidth, h: element.clientHeight }));
    observer.observe(element);
    return () => observer.disconnect();
  }, [expanded, showSource]);

  const natural = useMemo(() => (svg ? naturalSize(svg) : null), [svg]);
  // The inline frame is as tall as the diagram needs (capped); the expanded view uses the whole screen.
  const cap = typeof window !== "undefined" ? Math.max(420, window.innerHeight - 260) : 700;

  // First view once the SVG and the frame size are known: readable, not "everything at any price".
  useEffect(() => {
    if (!natural || scale !== null || viewport.w === 0) return;
    const first = initialZoom(natural, { w: viewport.w, h: expanded ? viewport.h : cap });
    setScale(first.scale);
    setClipped(first.clipped);
  }, [natural, scale, viewport, expanded, cap]);

  const current = scale ?? 1;

  /** Zoom to `next`, keeping the centre of the visible area where it is. */
  const zoomTo = useCallback((next: number) => {
    const el = scroller.current;
    if (el && scale !== null) {
      pendingScroll.current = keepAnchor({ left: el.scrollLeft, top: el.scrollTop }, { x: el.clientWidth / 2, y: el.clientHeight / 2 }, scale, next);
    }
    setScale(next);
  }, [scale]);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && pendingScroll.current) {
      el.scrollTo(pendingScroll.current);
      pendingScroll.current = null;
    }
  }, [scale]);

  const fitWhole = () => natural && viewport.w && zoomTo(fitAll(natural, viewport));
  const actualSize = () => zoomTo(1);

  // Highlight the selected element (sequence participants appear twice; both light up) and bring it into view.
  useEffect(() => {
    let first: Element | null = null;
    canvas.current?.querySelectorAll("a").forEach((anchor) => {
      const ref = linkToRef(anchor.getAttribute("href") ?? anchor.getAttribute("xlink:href") ?? "");
      const on = ref !== null && ref === selected;
      anchor.setAttribute("data-selected", String(on));
      if (on && !first) first = anchor;
    });
    (first as Element | null)?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [svg, selected, scale]);

  // The expanded view closes with Escape and keeps the page behind it from scrolling.
  useEffect(() => {
    if (!expanded) return;
    const onKey = (e: globalThis.KeyboardEvent) => e.key === "Escape" && setExpanded(false);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [expanded]);

  function onClick(event: MouseEvent) {
    if (drag.current?.moved) return; // the end of a pan is not a click
    const anchor = (event.target as Element).closest("a");
    if (!anchor) return;
    const ref = linkToRef(anchor.getAttribute("href") ?? anchor.getAttribute("xlink:href") ?? "");
    if (ref) {
      event.preventDefault();
      onSelect(ref);
    }
  }

  // Drag to pan (mouse and pen; touch scrolls natively).
  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (e.pointerType === "touch" || e.button !== 0 || !scroller.current) return;
    drag.current = { x: e.clientX, y: e.clientY, left: scroller.current.scrollLeft, top: scroller.current.scrollTop, moved: false };
  }
  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    const el = scroller.current;
    if (!d || !el) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) el.setPointerCapture(e.pointerId);
    d.moved = true;
    el.scrollLeft = d.left - dx;
    el.scrollTop = d.top - dy;
  }
  function onPointerUp() {
    setTimeout(() => (drag.current = null), 0);
  }
  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "+" || e.key === "=") zoomTo(step(current, 1));
    else if (e.key === "-") zoomTo(step(current, -1));
    else if (e.key === "0") actualSize();
    else if (e.key.toLowerCase() === "f") fitWhole();
    else return;
    e.preventDefault();
  }

  const height = natural && !expanded ? frameHeight(natural, current, cap) : undefined;

  const toolbar = (
    <div className="flex flex-wrap items-center gap-1 border-b border-[var(--line)] bg-[var(--surface-2)] px-3 py-2">
      <span className="mr-auto min-w-0 truncate text-sm font-medium text-slate-200">{view.title}</span>
      <span className="mr-2 hidden text-[11px] text-slate-500 lg:inline">Drag to pan · click an element to trace it</span>
      <Button size="sm" variant="ghost" onClick={() => zoomTo(step(current, -1))} aria-label="Zoom out" title="Zoom out (−)">
        <ZoomOut className="size-3.5" aria-hidden />
      </Button>
      <span className="w-11 text-center font-mono text-[11px] text-slate-400" aria-live="polite" aria-label={`Zoom ${Math.round(current * 100)} percent`}>{Math.round(current * 100)}%</span>
      <Button size="sm" variant="ghost" onClick={() => zoomTo(step(current, 1))} aria-label="Zoom in" title="Zoom in (+)">
        <ZoomIn className="size-3.5" aria-hidden />
      </Button>
      <Button size="sm" variant="ghost" onClick={fitWhole} title="Fit the whole diagram (F)">
        <Scan className="size-3.5" aria-hidden /> <span className="max-md:sr-only">Fit</span>
      </Button>
      <Button size="sm" variant="ghost" onClick={actualSize} title="Actual size (0)">100%</Button>
      <Button size="sm" variant={expanded ? "secondary" : "ghost"} onClick={() => { setExpanded(!expanded); setScale(null); }}
        aria-pressed={expanded} title={expanded ? "Close the expanded view (Esc)" : "Expand to the whole screen"}>
        {expanded ? <Minimize className="size-3.5" aria-hidden /> : <Maximize className="size-3.5" aria-hidden />}
        <span className="max-md:sr-only">{expanded ? "Close" : "Expand"}</span>
      </Button>
      <Button size="sm" variant={showSource ? "secondary" : "ghost"} onClick={() => setShowSource(!showSource)} aria-pressed={showSource} title="PlantUML source">
        <FileCode2 className="size-3.5" aria-hidden /> <span className="max-md:sr-only">Source</span>
      </Button>
      <a href={url} target="_blank" rel="noreferrer" className="rounded-lg p-1.5 text-slate-400 hover:bg-[var(--surface)] hover:text-slate-100" title="Open the SVG in a new tab" aria-label="Open the SVG in a new tab">
        <ExternalLink className="size-3.5" aria-hidden />
      </a>
    </div>
  );

  const body = (
    <>
      {error && (
        <div className="flex items-start gap-2 bg-tone-warning px-3 py-2 text-xs tone-warning">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span>
            {error}
            {error.includes("No PlantUML server") && (
              <>
                {" "}Start it with <code className="font-mono">docker compose -f infra/docker-compose.yml up -d</code>.
              </>
            )}
          </span>
        </div>
      )}
      {clipped && scale !== null && !error && (
        <p className="border-b border-[var(--line)] bg-[var(--surface)] px-3 py-1.5 text-[11px] text-slate-500">
          Large diagram: shown at a readable size. Drag to pan, or <button className="font-medium text-[var(--accent)] hover:underline" onClick={fitWhole}>fit the whole diagram</button>.
        </p>
      )}
      <div className={cn("flex min-h-0", expanded && "flex-1")}>
        <div
          ref={scroller}
          tabIndex={0}
          role="region"
          aria-label={`${view.title} diagram. Use plus and minus to zoom, 0 for actual size, F to fit.`}
          onKeyDown={onKeyDown}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          style={{ height }}
          className={cn("min-w-0 flex-1 cursor-grab overflow-auto bg-[#ffffff] outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--accent)] active:cursor-grabbing",
            expanded ? "h-full" : "min-h-[320px]")}
        >
          {!svg && !error && (
            <div className="grid h-full min-h-[320px] place-items-center">
              <Loader2 className="size-5 animate-spin text-slate-400" aria-label="Loading the diagram" />
            </div>
          )}
          {svg && natural && (
            <div className="p-6" style={{ width: Math.max(natural.w * current + 48, 0), minWidth: "100%" }}>
              <div
                ref={canvas}
                onClick={onClick}
                className="diagram-canvas mx-auto select-none [&_svg]:!h-auto [&_svg]:!w-full"
                style={{ width: natural.w * current }}
                dangerouslySetInnerHTML={{ __html: svg }}
              />
            </div>
          )}
        </div>
        {showSource && (
          <div className="relative w-[44%] shrink-0 border-l border-[var(--line)] bg-[var(--code-bg)]">
            <button
              onClick={() => {
                navigator.clipboard.writeText(view.source);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
              className="absolute right-2 top-2 rounded-md bg-white/[0.06] p-1.5 text-slate-400 hover:text-white"
              aria-label="Copy the PlantUML source"
            >
              {copied ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
            </button>
            <pre className="h-full max-h-full overflow-auto p-4 font-mono text-[11px] leading-relaxed text-slate-300" style={{ height }}>
              {view.source.replace(/skinparam [^\n]*\n/g, "")}
            </pre>
          </div>
        )}
      </div>
    </>
  );

  if (expanded) {
    return (
      <>
        <div className="h-24 rounded-xl ring-1 ring-[var(--line)]" aria-hidden />
        <div role="dialog" aria-modal="true" aria-label={`${view.title}, expanded`} className="fixed inset-0 z-50 flex flex-col bg-[var(--surface)]">
          {toolbar}
          {body}
        </div>
      </>
    );
  }
  return (
    <div className="overflow-hidden rounded-xl ring-1 ring-[var(--line)]">
      {toolbar}
      {body}
    </div>
  );
}

function naturalSize(svg: string): Size | null {
  const viewBox = /viewBox="[\d.-]+ [\d.-]+ ([\d.]+) ([\d.]+)"/.exec(svg);
  if (viewBox) return { w: parseFloat(viewBox[1]), h: parseFloat(viewBox[2]) };
  const size = /width="([\d.]+)px"[^>]*height="([\d.]+)px"/.exec(svg);
  return size ? { w: parseFloat(size[1]), h: parseFloat(size[2]) } : null;
}
