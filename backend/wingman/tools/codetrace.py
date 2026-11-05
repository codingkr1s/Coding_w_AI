"""Code and tests in the traceability graph, and change-impact analysis over that graph.

Everything is derived deterministically: code symbols are matched to design elements by name (the design is the
contract for names), tests are linked to requirements through their `requirement` markers.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from ..models.code import CodeManifest
from ..models.design import DesignModel
from .drift import locate_classes, parse_sources
from .pyast import requirement_markers


def add_code_to_trace(trace: dict[str, Any], design: DesignModel | None, manifest: CodeManifest | None,
                      sources: dict[str, str]) -> dict[str, Any]:
    """Extend a trace (nodes, edges, matrix) with files, code symbols, tests and deployment files."""
    if manifest is None:
        return trace
    nodes = {n["id"]: n for n in trace["nodes"]}
    edges: list[dict[str, str]] = trace["edges"]

    def node(ident, kind, label, detail=""):
        nodes[ident] = {"id": ident, "type": kind, "label": label, "detail": detail}

    designed = {c.name: c for c in design.classes} if design else {}
    files = {f.path: f for f in manifest.files}
    req_files: dict[str, set[str]] = defaultdict(set)
    req_tests: dict[str, set[str]] = defaultdict(set)

    source_texts = {p: t for p, t in sources.items() if p in files and files[p].kind == "source"}
    modules = parse_sources(source_texts)
    for path, module in modules.items():
        node(f"file:{path}", "file", path, f"{files[path].origin}, generation {files[path].generation}")
        for name, sym in module.classes.items():
            cls = designed.get(name)
            if cls is None:
                continue
            node(f"code:{name}", "code", f"{name} ({path}:{sym.lineno})", "implements the class of the same name")
            edges += [{"source": f"file:{path}", "target": f"code:{name}", "kind": "contains", "detail": ""},
                      {"source": f"code:{name}", "target": f"class:{name}", "kind": "implements", "detail": ""}]
            for rid in cls.requirement_ids:
                edges.append({"source": f"code:{name}", "target": rid, "kind": "supports", "detail": ""})
                req_files[rid].add(path)
            for method in cls.methods:
                if method.name in sym.methods:
                    ident = f"code:{name}.{method.name}"
                    node(ident, "code", f"{name}.{method.name}() ({path}:{sym.methods[method.name].lineno})")
                    edges.append({"source": ident, "target": f"code:{name}", "kind": "member of", "detail": ""})
                    for rid in method.requirement_ids:
                        edges.append({"source": ident, "target": rid, "kind": "implements", "detail": ""})
                        req_files[rid].add(path)

    for path, f in files.items():
        if f.kind == "test" and path in sources:
            for test_name, rids in requirement_markers(sources[path]).items():
                ident = f"test:{path}::{test_name}"
                node(ident, "test", f"{test_name} ({path})")
                for rid in rids:
                    edges.append({"source": ident, "target": rid, "kind": "verifies", "detail": ""})
                    req_tests[rid].add(ident)
        elif f.kind == "deploy" and design:
            node(f"file:{path}", "file", path, "deployment artefact")
            for dep in design.deployment:
                for comp in dep.components:
                    edges.append({"source": f"file:{path}", "target": f"component:{comp}", "kind": "deploys", "detail": ""})

    for row in trace["matrix"]:
        row["code"] = sorted(req_files.get(row["id"], []))
        row["tests"] = sorted(req_tests.get(row["id"], []))
    trace["nodes"] = list(nodes.values())
    return trace


def impact(trace: dict[str, Any], seeds: list[str], max_depth: int = 4) -> dict[str, Any]:
    """Artefacts reachable from the seeds. Distance 1 = explicit reference (direct); more = inferred through others."""
    adjacency: dict[str, set[str]] = defaultdict(set)
    for e in trace["edges"]:
        adjacency[e["source"]].add(e["target"])
        adjacency[e["target"]].add(e["source"])
    nodes = {n["id"]: n for n in trace["nodes"]}
    seen = {s: 0 for s in seeds}
    queue = deque(seeds)
    while queue:
        current = queue.popleft()
        if seen[current] >= max_depth:
            continue
        for nxt in adjacency.get(current, ()):
            # requirements are hubs: passing through a *different* requirement would drag in unrelated work
            if nxt not in seen and not (nxt in nodes and nodes[nxt]["type"] == "requirement" and nxt not in seeds):
                seen[nxt] = seen[current] + 1
                queue.append(nxt)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ident, dist in sorted(seen.items(), key=lambda kv: (kv[1], kv[0])):
        if ident in seeds or ident not in nodes:
            continue
        n = nodes[ident]
        groups[n["type"]].append({"id": ident, "label": n["label"], "relation": "direct" if dist == 1 else "inferred",
                                  "distance": dist})
    return {"seeds": seeds, "affected": dict(groups), "total": sum(len(v) for v in groups.values()),
            "note": "Direct = referenced explicitly by an id. Inferred = reached through other artefacts; review it, "
                    "it is not certain to need a change."}


def symbol_snapshot(design: DesignModel | None, sources: dict[str, str], manifest: CodeManifest | None,
                    requirement_ids: list[str]) -> dict[str, list[str]]:
    """Identifiers per artefact kind, used for before/after comparison of a change."""
    snap = {"requirements": sorted(requirement_ids), "design": [], "code": [], "tests": []}
    if design:
        snap["design"] = sorted([f"class:{c.name}" for c in design.classes]
                                + [f"{c.name}.{m.name}" for c in design.classes for m in c.methods]
                                + [u.id for u in design.use_cases])
    if manifest:
        src = {p: t for p, t in sources.items() if any(f.path == p and f.kind == "source" for f in manifest.files)}
        classes = locate_classes(parse_sources(src))
        snap["code"] = sorted([f"class:{n}" for n in classes] + [f"{n}.{m}" for n, c in classes.items() for m in c.methods
                                                                  if not m.startswith("_")])
        snap["tests"] = sorted(f"{p}::{t}" for p, text in sources.items() if p.startswith("tests/")
                               for t in requirement_markers(text))
    return snap
