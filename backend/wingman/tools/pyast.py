"""Structural facts about Python source, read with the `ast` module (never executed)."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field


@dataclass
class ParamSym:
    name: str
    annotation: str = ""


@dataclass
class MethodSym:
    name: str
    params: list[ParamSym] = field(default_factory=list)   # without self/cls
    returns: str = ""
    lineno: int = 0
    is_async: bool = False


@dataclass
class ClassSym:
    name: str
    bases: list[str] = field(default_factory=list)
    methods: dict[str, MethodSym] = field(default_factory=dict)
    attrs: dict[str, str] = field(default_factory=dict)     # name -> annotation
    enum_values: list[str] = field(default_factory=list)
    lineno: int = 0
    path: str = ""

    @property
    def is_enum(self) -> bool:
        return any(b.split(".")[-1] in ("Enum", "IntEnum", "StrEnum", "Flag") for b in self.bases)


@dataclass
class ModuleSym:
    path: str
    classes: dict[str, ClassSym] = field(default_factory=dict)
    functions: dict[str, MethodSym] = field(default_factory=dict)
    error: str = ""


def parse_module(path: str, source: str) -> ModuleSym:
    module = ModuleSym(path=path)
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        module.error = f"line {e.lineno}: {e.msg}"
        return module
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            module.classes[node.name] = _class(node, path)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            module.functions[node.name] = _method(node, skip_first=False)
    return module


def _unparse(node: ast.AST | None) -> str:
    return ast.unparse(node) if node is not None else ""


def _method(node: ast.FunctionDef | ast.AsyncFunctionDef, skip_first: bool) -> MethodSym:
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    if skip_first and positional and positional[0].arg in ("self", "cls"):
        positional = positional[1:]
    params = [ParamSym(a.arg, _unparse(a.annotation)) for a in positional]
    params += [ParamSym(a.arg, _unparse(a.annotation)) for a in args.kwonlyargs]
    return MethodSym(node.name, params, _unparse(node.returns), node.lineno, isinstance(node, ast.AsyncFunctionDef))


def _class(node: ast.ClassDef, path: str) -> ClassSym:
    sym = ClassSym(node.name, [_unparse(b) for b in node.bases], lineno=node.lineno, path=path)
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            method = _method(item, skip_first=True)
            sym.methods[item.name] = method
            if item.name == "__init__":
                for stmt in ast.walk(item):
                    if (isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Attribute)
                            and isinstance(stmt.target.value, ast.Name) and stmt.target.value.id == "self"):
                        sym.attrs.setdefault(stmt.target.attr, _unparse(stmt.annotation))
                for param in method.params:
                    sym.attrs.setdefault(param.name, param.annotation)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            sym.attrs[item.target.id] = _unparse(item.annotation)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    sym.enum_values.append(target.id)
    return sym


def norm_type(text: str) -> str:
    """Compare annotations loosely: whitespace, quotes and Optional spellings do not matter."""
    text = re.sub(r"\s+", "", text or "").replace("'", "").replace('"', "")
    match = re.fullmatch(r"Optional\[(.+)\]", text)
    if match:
        text = match.group(1) + "|None"
    text = text.replace("typing.", "")
    return re.sub(r"\b(List|Dict|Set|Tuple|Type|FrozenSet)\b", lambda m: m.group(1).lower(), text)


# --- tests --------------------------------------------------------------------------------------

def requirement_markers(source: str) -> dict[str, list[str]]:
    """`@pytest.mark.requirement("REQ-1", ...)` on a test (or `pytestmark = ...`) -> {test name: [REQ ids]}."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}

    def reqs_of(expr: ast.AST) -> list[str]:
        found = []
        for node in ast.walk(expr):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "requirement"):
                found += [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        return found

    module_level: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets):
            module_level += reqs_of(node.value)

    result: dict[str, list[str]] = {}

    def visit(body: list[ast.stmt], prefix: str, inherited: list[str]) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                own = inherited + [r for d in node.decorator_list for r in reqs_of(d)]
                visit(node.body, f"{prefix}{node.name}::", own)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                own = inherited + [r for d in node.decorator_list for r in reqs_of(d)]
                result[f"{prefix}{node.name}"] = sorted(set(own))

    visit(tree.body, "", module_level)
    return result
