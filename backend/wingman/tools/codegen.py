"""Deterministic planning for code generation: which class goes in which module, and the contract the
Developer agent must fulfil. The LLM writes the bodies; the structure is decided here, from the design."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..models.design import DesignModel, DomainClass

# Layered layout: dependencies only point downwards, so generated modules cannot import each other in a cycle.
LAYERS: list[tuple[str, set[str], str]] = [
    ("models", {"entity", "value", "enum", "interface"}, "Domain types. Imports nothing from the other layers."),
    ("repositories", {"repository"}, "Persistence. May import models."),
    ("adapters", {"external"}, "Adapters to outside systems. May import models."),
    ("services", {"service"}, "Business rules. May import models, repositories and adapters."),
    ("controllers", {"controller"}, "HTTP / command-line layer. May import everything above."),
]


@dataclass
class LayerPlan:
    layer: str
    path: str
    classes: list[str]
    rule: str


def package_name(design: DesignModel) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", design.system_name.lower()).strip("_") or "app"
    return name if not name[0].isdigit() else f"app_{name}"


def plan_layers(design: DesignModel) -> list[LayerPlan]:
    pkg = package_name(design)
    plans = []
    for layer, kinds, rule in LAYERS:
        names = [c.name for c in design.classes if c.kind in kinds]
        if names:
            plans.append(LayerPlan(layer, f"{pkg}/{layer}.py", names, rule))
    return plans


def module_map(design: DesignModel) -> dict[str, str]:
    return {name: plan.path for plan in plan_layers(design) for name in plan.classes}


def import_path(path: str) -> str:
    return path.removesuffix(".py").replace("/", ".")


def skeleton(design: DesignModel, class_names: list[str]) -> str:
    """The design of the given classes as a compact text contract (signatures, requirement ids, relationships)."""
    by_name = {c.name: c for c in design.classes}
    lines: list[str] = []
    for name in class_names:
        cls = by_name.get(name)
        if cls is None:  # a class the design no longer has: nothing to contract
            continue
        lines.append(_class_contract(cls))
        for rel in design.relationships:
            if rel.source == name:
                lines.append(f"    relationship: {rel.kind} -> {rel.target} ({rel.label})")
    return "\n".join(lines)


def _class_contract(cls: DomainClass) -> str:
    head = f"class {cls.name}  [{cls.kind}] {' '.join(cls.requirement_ids)}\n    purpose: {cls.description}"
    if cls.kind == "enum":
        return head + f"\n    values: {', '.join(cls.enum_values)}"
    attrs = "".join(f"\n    attribute {a.visibility} {a.name}: {a.type}" for a in cls.attributes)
    methods = "".join(
        f"\n    def {m.name}({', '.join(f'{p.name}: {p.type}' for p in m.parameters)}) -> {m.returns}"
        f"   # {' '.join(m.requirement_ids)} {m.description}" for m in cls.methods)
    return head + attrs + methods


def element_requirements(design: DesignModel, class_names: list[str]) -> dict[str, list[str]]:
    by_name = {c.name: c for c in design.classes}
    result = {}
    for name in class_names:
        cls = by_name.get(name)
        if cls is None:
            continue
        result[f"class:{name}"] = sorted({*cls.requirement_ids, *(r for m in cls.methods for r in m.requirement_ids)})
    return result


def relevant_sequences(design: DesignModel, class_names: list[str]) -> list[dict]:
    wanted = set(class_names)
    out = []
    for seq in design.sequences:
        if wanted & set(seq.participants):
            out.append({"id": seq.id, "title": seq.title, "use_cases": seq.use_case_ids,
                        "steps": [f"{s.kind}: {s.source} -> {s.target}: {s.text}" for s in seq.steps]})
    return out


def sanitize_path(path: str, package: str) -> str | None:
    """Normalise a model-supplied relative path; None if it is unusable."""
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    if not path or path.startswith("/") or ".." in path.split("/") or ":" in path:
        return None
    return path


# Third-party packages installed in the test sandbox image (infra/sandbox/Dockerfile) plus their usual dependencies.
SANDBOX_PACKAGES = {"pytest", "fastapi", "starlette", "httpx", "pydantic", "pydantic_core", "uvicorn", "requests",
                    "anyio", "sniffio", "typing_extensions", "annotated_types", "h11", "idna", "certifi", "urllib3",
                    "charset_normalizer", "click"}


def unavailable_imports(sources: dict[str, str], package: str) -> dict[str, list[str]]:
    """Third-party modules imported by the generated code that the test sandbox does not provide: {module: [files]}.

    Tests run with --network none, so a package missing from the image makes every test fail with ImportError;
    reporting it up front is cheaper than diagnosing it afterwards.
    """
    import ast
    import sys

    own = {package, "tests"}
    missing: dict[str, list[str]] = {}
    for path, text in sources.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else [])
            for name in names:
                root = name.split(".")[0]
                if root in sys.stdlib_module_names or root in own or root in SANDBOX_PACKAGES:
                    continue
                missing.setdefault(root, [])
                if path not in missing[root]:
                    missing[root].append(path)
    return missing
