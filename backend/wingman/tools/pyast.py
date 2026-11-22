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


def criterion_markers(source: str) -> dict[str, list[str]]:
    """`@pytest.mark.criterion("REQ-4", 2)` (or `criterion("REQ-4#2")`) -> {test name: ["REQ-4#2", ...]}.

    The number is the 1-based position of the acceptance criterion in the requirement. Tests without the marker
    are not counted as covering any criterion (a requirement link alone is not criterion evidence).
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}

    def crits_of(expr: ast.AST) -> list[str]:
        found = []
        for node in ast.walk(expr):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "criterion":
                args = [a.value for a in node.args if isinstance(a, ast.Constant)]
                if len(args) >= 2 and isinstance(args[0], str) and isinstance(args[1], int):
                    found.append(f"{args[0]}#{args[1]}")
                elif args and isinstance(args[0], str) and re.fullmatch(r"REQ-\d+#\d+", args[0]):
                    found.append(args[0])
        return found

    result: dict[str, list[str]] = {}

    def visit(body: list[ast.stmt], prefix: str, inherited: list[str]) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                visit(node.body, f"{prefix}{node.name}::", inherited + [c for d in node.decorator_list for c in crits_of(d)])
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                own = inherited + [c for d in node.decorator_list for c in crits_of(d)]
                if own:
                    result[f"{prefix}{node.name}"] = sorted(set(own))

    visit(tree.body, "", [])
    return result


@dataclass
class TestFacts:
    """What a test observably does, read from its AST (heuristic, never executed)."""

    __test__ = False
    name: str
    runs_process: bool = False         # subprocess.run / Popen / check_output / call
    runs_module: str = ""              # "-m <module>" argument, if found
    process_runs: int = 0              # number of process launches (>1: e.g. persistence across invocations)
    checks_exit_code: bool = False     # returncode / SystemExit / exit code compared
    checks_output: bool = False        # stdout / stderr / capsys / caplog inspected
    expects_error: bool = False        # pytest.raises, or a non-zero exit asserted
    http_client: bool = False          # TestClient / httpx client used
    checks_status: bool = False        # status_code asserted
    calls_main: bool = False           # calls a function named main(...) directly
    names: set[str] = field(default_factory=set)   # identifiers and attributes it mentions


_PROCESS = {"run", "Popen", "check_output", "check_call", "call"}


def test_facts(source: str) -> dict[str, TestFacts]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    module_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    helpers: dict[str, ast.AST] = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                   and not n.name.startswith("test")}
    result: dict[str, TestFacts] = {}

    def scan(node: ast.AST, facts: TestFacts, depth: int = 0) -> None:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name):
                facts.names.add(sub.id)
                if depth < 2 and sub.id in helpers and helpers[sub.id] is not node:
                    scan(helpers[sub.id], facts, depth + 1)       # follow small local helpers (run_cli(...))
            elif isinstance(sub, ast.Attribute):
                facts.names.add(sub.attr)
                if sub.attr in ("returncode", "exit_code", "code"):
                    facts.checks_exit_code = True
                if sub.attr in ("stdout", "stderr", "out", "err", "output", "text"):
                    facts.checks_output = True
                if sub.attr == "status_code":
                    facts.checks_status = True
            if isinstance(sub, ast.Call):
                func = sub.func
                name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
                if name in _PROCESS and owner == "subprocess":
                    facts.runs_process = True
                    facts.process_runs += 1
                    for arg in ast.walk(sub):
                        if isinstance(arg, (ast.List, ast.Tuple)):
                            values = [e.value for e in arg.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                            if "-m" in values and values.index("-m") + 1 < len(values):
                                facts.runs_module = values[values.index("-m") + 1]
                if name in ("TestClient", "AsyncClient", "Client"):
                    facts.http_client = True
                if name == "main":
                    facts.calls_main = True
                if name == "raises" and owner == "pytest":
                    facts.expects_error = True
                    if any(isinstance(a, ast.Name) and a.id == "SystemExit" for a in sub.args):
                        facts.checks_exit_code = True
                if name == "readouterr":
                    facts.checks_output = True
            if isinstance(sub, ast.Compare):
                for op, right in zip(sub.ops, sub.comparators):
                    if isinstance(right, ast.Constant) and isinstance(right.value, int) and not isinstance(right.value, bool):
                        left = sub.left
                        lname = left.attr if isinstance(left, ast.Attribute) else left.id if isinstance(left, ast.Name) else ""
                        if lname in ("returncode", "code", "exit_code", "status", "rc"):
                            facts.checks_exit_code = True
                            if (isinstance(op, ast.NotEq) and right.value == 0) or (isinstance(op, ast.Eq) and right.value != 0):
                                facts.expects_error = True
                        if lname == "status_code" and right.value >= 400:
                            facts.expects_error = True

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                visit(node.body, f"{prefix}{node.name}::")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                facts = TestFacts(name=f"{prefix}{node.name}")
                scan(node, facts)
                # fixtures that launch processes or clients count for the tests that use them
                params = {a.arg for a in node.args.args}
                for fixture in params & set(helpers):
                    scan(helpers[fixture], facts, 1)
                result[facts.name] = facts

    _ = module_names
    visit(tree.body, "")
    return result
