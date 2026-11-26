"""Design <-> code comparison and reconciliation (deterministic, AST based).

`compare_design_code` is the single source of truth for "does the code still
match the design?". It is used right after code generation (conformance),
by the maintenance scan (drift) and by the design-from-code update.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ..models.code import CodeManifest, DriftItem, DriftReport
from ..models.design import Attribute, DesignModel, DomainClass, Method, Parameter
from .pyast import ClassSym, ModuleSym, norm_type, parse_module

_SUPPORT_SUFFIXES = ("Error", "Exception", "Base")


def parse_sources(sources: Mapping[str, str]) -> dict[str, ModuleSym]:
    return {path: parse_module(path, text) for path, text in sources.items() if path.endswith(".py")}


def locate_classes(modules: Mapping[str, ModuleSym]) -> dict[str, ClassSym]:
    found: dict[str, ClassSym] = {}
    for module in modules.values():
        for name, sym in module.classes.items():
            found.setdefault(name, sym)
    return found


def compare_design_code(design: DesignModel, modules: Mapping[str, ModuleSym],
                        known_extras: set[str] | None = None) -> list[DriftItem]:
    """Differences between the approved design and the Python sources (structure only)."""
    known_extras = known_extras or set()
    items: list[DriftItem] = []

    def add(kind, element, detail, path="", severity="warning", design_text="", code_text=""):
        items.append(DriftItem(id=f"D-{len(items) + 1}", kind=kind, element=element, path=path, severity=severity,
                               detail=detail, design=design_text, code=code_text))

    for module in modules.values():
        if module.error:
            add("syntax_error", module.path, f"{module.path} does not parse: {module.error}", module.path, "error")

    classes = locate_classes(modules)
    designed = {c.name: c for c in design.classes}
    bases_of: dict[str, list[str]] = {}
    for rel in design.relationships:
        if rel.kind in ("inheritance", "realization"):
            bases_of.setdefault(rel.source, []).append(rel.target)

    for cls in design.classes:
        if cls.kind == "external":
            continue  # adapters for outside systems are implemented, but their shape is the adapter's own
        sym = classes.get(cls.name)
        if sym is None:
            add("missing_class", f"class:{cls.name}", f"The design has class {cls.name}; no such class exists in the code.",
                severity="error", design_text=cls.name)
            continue
        element = f"class:{cls.name}"
        if cls.kind == "enum":
            missing = [v for v in cls.enum_values if v not in sym.enum_values]
            extra = [v for v in sym.enum_values if v not in cls.enum_values]
            if missing or extra:
                add("enum_changed", element, f"Enum {cls.name} differs: missing {missing or '-'}, extra {extra or '-'}.",
                    sym.path, "warning", ", ".join(cls.enum_values), ", ".join(sym.enum_values))
            continue
        for base in bases_of.get(cls.name, []):
            if base in designed and base not in [b.split(".")[-1] for b in sym.bases]:
                add("base_changed", element, f"The design says {cls.name} extends/implements {base}; the code does not.",
                    sym.path, "warning", base, ", ".join(sym.bases))
        for method in cls.methods:
            code_method = sym.methods.get(method.name)
            where = f"{cls.name}.{method.name}"
            if code_method is None:
                add("missing_method", where, f"{where}() is in the design but not in the code.", sym.path,
                    "error", _sig_design(method))
                continue
            design_names = [p.name for p in method.parameters]
            code_names = [p.name for p in code_method.params]
            design_types = [norm_type(p.type) for p in method.parameters]
            code_types = [norm_type(p.annotation) for p in code_method.params]
            if design_names != code_names:
                add("signature_changed", where, f"Parameters of {where}() differ.", sym.path, "error",
                    _sig_design(method), _sig_code(code_method))
            elif any(c and d != c for d, c in zip(design_types, code_types)) or (
                    method.returns and code_method.returns and norm_type(method.returns) != norm_type(code_method.returns)):
                add("signature_changed", where, f"Types in the signature of {where}() differ.", sym.path, "warning",
                    _sig_design(method), _sig_code(code_method))
        designed_methods = {m.name for m in cls.methods}
        for name in sym.methods:
            if name.startswith("_") or name in designed_methods:
                continue
            add("extra_method", f"{cls.name}.{name}", f"{cls.name}.{name}() exists in the code but not in the design.",
                sym.path, "info" if f"{cls.name}.{name}" in known_extras else "warning",
                code_text=_sig_code(sym.methods[name]))

    for name, sym in classes.items():
        if name in designed or name.startswith("_") or sym.path.startswith("tests/"):
            continue
        support = name.endswith(_SUPPORT_SUFFIXES) or f"class:{name}" in known_extras
        add("extra_class", f"class:{name}", f"Class {name} exists in the code but not in the design.",
            sym.path, "info" if support else "warning", code_text=", ".join(sym.methods))

    # Known extras are baseline, not new drift: downgrade them to info.
    for item in items:
        if item.kind in ("extra_class", "extra_method") and item.element in known_extras:
            item.severity = "info"
    return items


def scan(design: DesignModel, manifest: CodeManifest, sources: Mapping[str, str],
         disk_hashes: Mapping[str, str], design_version: int) -> DriftReport:
    """Full drift report: structural differences plus files whose hash changed since generation."""
    import time

    source_only = {p: t for p, t in sources.items() if p in {f.path for f in manifest.files if f.kind == "source"}}
    items = compare_design_code(design, parse_sources(source_only), set(manifest.known_extras))
    edited = [f.path for f in manifest.files if disk_hashes.get(f.path) not in (None, f.sha256)]
    for path in edited:
        items.append(DriftItem(id=f"D-{len(items) + 1}", kind="file_edited", element=path, path=path, severity="info",
                               detail=f"{path} was edited after Wingman generated it."))
    return DriftReport(items=items, edited_files=edited, scanned_at=time.time(), design_version=design_version)


def _sig_design(method: Method) -> str:
    params = ", ".join(f"{p.name}: {p.type}" for p in method.parameters)
    return f"{method.name}({params}) -> {method.returns}"


def _sig_code(method) -> str:
    params = ", ".join(f"{p.name}: {p.annotation}" if p.annotation else p.name for p in method.params)
    return f"{method.name}({params})" + (f" -> {method.returns}" if method.returns else "")


# --- code -> design -----------------------------------------------------------------------------

_SERVICE_HINTS = (("Repository", "repository"), ("Repo", "repository"), ("Service", "service"),
                  ("Controller", "controller"), ("Router", "controller"), ("Client", "external"),
                  ("Adapter", "external"))


def apply_code_to_design(design: DesignModel, modules: Mapping[str, ModuleSym], accept: set[str] | None = None,
                         known_extras: set[str] | None = None) -> tuple[DesignModel, list[str]]:
    """Update the design model from the code for the accepted drift items (or all structural ones).

    Returns the new model and a human-readable list of what changed. Elements the code
    introduced get no requirement ids: the Design Reviewer then flags them so the developer links them.
    `accept` holds DriftItem element ids ("class:X", "X.method"); None accepts everything.
    """
    new = design.model_copy(deep=True)
    classes = locate_classes(modules)
    changes: list[str] = []
    by_name = {c.name: c for c in new.classes}

    def wanted(element: str) -> bool:
        return accept is None or element in accept

    for item in compare_design_code(design, modules, known_extras):   # accepted supporting symbols stay out
        if not wanted(item.element) or item.severity == "info":
            continue
        if item.kind == "extra_class":
            name = item.element.removeprefix("class:")
            sym = classes[name]
            kind = "enum" if sym.is_enum else next((k for hint, k in _SERVICE_HINTS if name.endswith(hint)), "entity")
            new.classes.append(DomainClass(
                name=name, kind=kind, description=f"Added from code ({sym.path}); review and link to requirements.",
                attributes=[Attribute(name=n, type=t or "Any", visibility="private" if n.startswith("_") else "public")
                            for n, t in sym.attrs.items() if kind != "enum"],
                methods=[_method_from_code(m) for n, m in sym.methods.items() if not n.startswith("_")],
                enum_values=list(sym.enum_values) if kind == "enum" else [], requirement_ids=[]))
            changes.append(f"added class {name} to the design")
        elif item.kind == "extra_method":
            cls_name, method = item.element.split(".", 1)
            if cls_name in by_name:
                by_name[cls_name].methods.append(_method_from_code(classes[cls_name].methods[method]))
                changes.append(f"added {item.element}() to the design")
        elif item.kind == "signature_changed":
            cls_name, method = item.element.split(".", 1)
            target = next((m for m in by_name[cls_name].methods if m.name == method), None)
            if target is not None and cls_name in classes:
                code = classes[cls_name].methods[method]
                target.parameters = [Parameter(name=p.name, type=p.annotation or "Any") for p in code.params]
                if code.returns:
                    target.returns = code.returns
                changes.append(f"updated the signature of {item.element}() in the design")
        elif item.kind == "missing_method":
            cls_name, method = item.element.split(".", 1)
            by_name[cls_name].methods = [m for m in by_name[cls_name].methods if m.name != method]
            changes.append(f"removed {item.element}() from the design")
        elif item.kind == "missing_class":
            name = item.element.removeprefix("class:")
            new.classes = [c for c in new.classes if c.name != name]
            for comp in new.components:
                comp.classes = [c for c in comp.classes if c != name]
            new.relationships = [r for r in new.relationships if name not in (r.source, r.target)]
            changes.append(f"removed class {name} from the design")
        elif item.kind == "enum_changed":
            name = item.element.removeprefix("class:")
            by_name[name].enum_values = list(classes[name].enum_values)
            changes.append(f"updated the values of enum {name}")
    return new, changes


def _method_from_code(m) -> Method:
    return Method(name=m.name, parameters=[Parameter(name=p.name, type=p.annotation or "Any") for p in m.params],
                  returns=m.returns or "None", description="Added from code; describe and link to requirements.",
                  requirement_ids=[])


def snake(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()).strip("_")
