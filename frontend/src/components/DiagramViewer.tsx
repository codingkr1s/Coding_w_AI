import { Check, Copy, ExternalLink, FileCode2, Loader2, Maximize2, TriangleAlert, ZoomIn, ZoomOut } from "lucide-react";
import { type MouseEvent, useEffect, useRef, useState } from "react";

import { api } from "../lib/api";
import { linkToRef } from "../lib/refs";
import type { DiagramView } from "../lib/types";
import { Button, cn } from "./ui";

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
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const [showSource, setShowSource] = useState(false);
  const [copied, setCopied] = useState(false);
  const [width, setWidth] = useState(0);
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLDivElement>(null);
  const url = api.diagramUrl(projectId, view.name, version);

  useEffect(() => {
    const controller = new AbortController();
    setSvg(null);
    setError(null);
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
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // Highlight the selected element (sequence participants appear twice; both light up).
  useEffect(() => {
    canvas.current?.querySelectorAll("a").forEach((anchor) => {
      const ref = linkToRef(anchor.getAttribute("href") ?? "");
      anchor.setAttribute("data-selected", String(ref !== null && ref === selected));
    });
  }, [svg, selected]);

  const natural = svg ? naturalSize(svg) : null;
  // "fit" shrinks wide diagrams to the panel but never enlarges small ones beyond 100%.
  const scale = natural ? (zoom === "fit" ? Math.min(1, Math.max(0.2, (width - 48) / natural.w)) : zoom) : 1;

  function onClick(event: MouseEvent) {
    const anchor = (event.target as Element).closest("a");
    if (!anchor) return;
    const ref = linkToRef(anchor.getAttribute("href") ?? anchor.getAttribute("xlink:href") ?? "");
    if (ref) {
      event.preventDefault();
      onSelect(ref);
    }
  }

  return (
    <div className="overflow-hidden rounded-xl ring-1 ring-white/[0.08]">
      <div className="flex items-center gap-1 border-b border-white/[0.06] bg-white/[0.02] px-3 py-2">
        <span className="mr-auto truncate text-sm font-medium text-slate-200">{view.title}</span>
        <span className="mr-2 hidden text-[11px] text-slate-500 md:inline">Click an element to trace it</span>
        <Button size="sm" variant="ghost" onClick={() => setZoom(Math.max(0.2, scale - 0.15))} title="Zoom out">
          <ZoomOut className="size-3.5" />
        </Button>
        <span className="w-11 text-center font-mono text-[11px] text-slate-400">{Math.round(scale * 100)}%</span>
        <Button size="sm" variant="ghost" onClick={() => setZoom(Math.min(3, scale + 0.15))} title="Zoom in">
          <ZoomIn className="size-3.5" />
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setZoom("fit")} title="Fit to width">
          <Maximize2 className="size-3.5" />
        </Button>
        <Button
          size="sm"
          variant={showSource ? "secondary" : "ghost"}
          onClick={() => setShowSource(!showSource)}
          title="PlantUML source"
        >
          <FileCode2 className="size-3.5" /> Source
        </Button>
        <a href={url} target="_blank" rel="noreferrer" className="rounded-lg p-1.5 text-slate-400 hover:bg-white/[0.06] hover:text-slate-100" title="Open SVG">
          <ExternalLink className="size-3.5" />
        </a>
      </div>

      {error && (
        <div className="flex items-start gap-2 bg-amber-500/[0.08] px-3 py-2 text-xs text-amber-200">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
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

      <div className="flex">
        <div ref={scroller} className="max-h-[calc(100vh-300px)] min-h-[420px] flex-1 overflow-auto bg-white">
          {!svg && !error && (
            <div className="grid h-[420px] place-items-center">
              <Loader2 className="size-5 animate-spin text-slate-400" />
            </div>
          )}
          {svg && natural && (
            <div className="p-6">
              <div
                ref={canvas}
                onClick={onClick}
                className="diagram-canvas mx-auto [&_svg]:!h-auto [&_svg]:!w-full"
                style={{ width: natural.w * scale }}
                dangerouslySetInnerHTML={{ __html: svg }}
              />
            </div>
          )}
        </div>
        {showSource && (
          <div className="relative w-[44%] shrink-0 border-l border-white/[0.06] bg-[var(--code-bg)]">
            <button
              onClick={() => {
                navigator.clipboard.writeText(view.source);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
              className="absolute right-2 top-2 rounded-md bg-white/[0.06] p-1.5 text-slate-400 hover:text-white"
              title="Copy"
            >
              {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            </button>
            <pre className={cn("max-h-[calc(100vh-300px)] min-h-[420px] overflow-auto p-4 font-mono text-[11px] leading-relaxed text-slate-300")}>
              {view.source.replace(/skinparam [^\n]*\n/g, "")}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}

function naturalSize(svg: string): { w: number; h: number } | null {
  const viewBox = /viewBox="[\d.]+ [\d.]+ ([\d.]+) ([\d.]+)"/.exec(svg);
  if (viewBox) return { w: parseFloat(viewBox[1]), h: parseFloat(viewBox[2]) };
  const size = /width="([\d.]+)px"[^>]*height="([\d.]+)px"/.exec(svg);
  return size ? { w: parseFloat(size[1]), h: parseFloat(size[2]) } : null;
}
