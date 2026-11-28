"""Which server interface does the generated web application speak: ASGI or WSGI? Deterministic, from the code.

Observed defect (Tic-Tac-Toe benchmark, DeepSeek run): the generated application was a Flask app (WSGI), but the
deployment schema only offered "asgi" and "cli", so the DevOps agent had to call it "asgi" and Wingman started it with
uvicorn. Every request then failed with `Flask.__call__() missing 1 required positional argument: 'start_response'`.

The interface is decided by the object the entry point names (`package.module:app`):

- the call that creates it (`app = Flask(__name__)`, `app = FastAPI()`, `app = create_app()` with the factory's body
  creating one of them), else
- the web frameworks the entry module imports.

Only known frameworks decide; anything else is reported as undetermined, never guessed.
"""

from __future__ import annotations

import ast
import re

WSGI_FACTORIES = {"Flask": "Flask", "Bottle": "Bottle", "get_wsgi_application": "Django (WSGI)",
                  "make_wsgi_app": "WSGI", "Pyramid": "Pyramid"}
ASGI_FACTORIES = {"FastAPI": "FastAPI", "Starlette": "Starlette", "Quart": "Quart", "Litestar": "Litestar",
                  "get_asgi_application": "Django (ASGI)", "Sanic": "Sanic"}
WSGI_MODULES = {"flask": "Flask", "bottle": "Bottle", "pyramid": "Pyramid"}
ASGI_MODULES = {"fastapi": "FastAPI", "starlette": "Starlette", "quart": "Quart", "litestar": "Litestar", "sanic": "Sanic"}


def _module_file(module: str, sources: dict[str, str]) -> str | None:
    path = module.replace(".", "/")
    return next((p for p in (f"{path}.py", f"{path}/__init__.py") if p in sources), None)


def _callee(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        f = node.func
        return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
    return ""


def _classify(name: str) -> tuple[str, str] | None:
    if name in WSGI_FACTORIES:
        return "wsgi", WSGI_FACTORIES[name]
    if name in ASGI_FACTORIES:
        return "asgi", ASGI_FACTORIES[name]
    return None


def _factory_kind(tree: ast.Module, name: str) -> tuple[str, str] | None:
    """What a factory function (e.g. create_app) builds: its return annotation (`-> Flask`), else the framework
    constructors called in its body."""
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)
    if fn is None:
        return None
    if fn.returns is not None:
        ann = fn.returns.id if isinstance(fn.returns, ast.Name) else fn.returns.attr if isinstance(fn.returns, ast.Attribute) else ""
        if _classify(ann):
            return _classify(ann)
    found = {_classify(_callee(n)) for n in ast.walk(fn) if isinstance(n, ast.Call)} - {None}
    return found.pop() if len(found) == 1 else None


def _imported_factory(tree: ast.Module, name: str, sources: dict[str, str]) -> tuple[str, str, str] | None:
    """A factory imported from another module of the project (`from pkg.controllers import create_app`): what it
    builds, and where it is defined. One import hop, project modules only."""
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module \
                and any((a.asname or a.name) == name for a in node.names):
            original = next(a.name for a in node.names if (a.asname or a.name) == name)
            path = _module_file(node.module, sources)
            if path is None:
                return None
            try:
                built = _factory_kind(ast.parse(sources[path]), original)
            except SyntaxError:
                return None
            return (built[0], built[1], path) if built else None
    return None


def _imported_frameworks(tree: ast.Module) -> set[tuple[str, str]]:
    found = set()
    for node in ast.walk(tree):
        mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
               [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        for m in mods:
            top = m.split(".")[0]
            if top in WSGI_MODULES:
                found.add(("wsgi", WSGI_MODULES[top]))
            elif top in ASGI_MODULES:
                found.add(("asgi", ASGI_MODULES[top]))
    return found


def detect(entrypoint: str, sources: dict[str, str]) -> tuple[str | None, str]:
    """("asgi" | "wsgi" | None, evidence). None: not a `module:attr` web entry point, or not decidable from the code."""
    if ":" not in entrypoint:
        return None, f"'{entrypoint}' is not a module:object web entry point"
    module, attr = entrypoint.split(":", 1)
    path = _module_file(module, sources)
    if path is None:
        return None, f"the entry module {module} is not in the generated code"
    try:
        tree = ast.parse(sources[path])
    except SyntaxError as e:
        return None, f"{path} does not parse (line {e.lineno})"
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == attr for t in targets) and getattr(node, "value", None) is not None:
            name = _callee(node.value)
            direct = _classify(name)
            if direct:
                return direct[0], f"{path}: `{attr} = {name}(...)` creates a {direct[1]} application ({direct[0].upper()})"
            built = _factory_kind(tree, name) if name else None
            if built:
                return built[0], (f"{path}: `{attr} = {name}()` and {name}() creates a {built[1]} application "
                                  f"({built[0].upper()})")
            imported = _imported_factory(tree, name, sources) if name else None
            if imported:
                return imported[0], (f"{path}: `{attr} = {name}()`, and {name}() in {imported[2]} creates a "
                                     f"{imported[1]} application ({imported[0].upper()})")
    imported = _imported_frameworks(tree)
    kinds = {k for k, _ in imported}
    if len(kinds) == 1:
        kind = kinds.pop()
        names = ", ".join(sorted(n for _, n in imported))
        return kind, f"{path} imports {names} ({kind.upper()})"
    if len(kinds) > 1:
        return None, f"{path} imports both ASGI and WSGI frameworks ({', '.join(sorted(n for _, n in imported))}); ambiguous"
    return None, f"no known web framework found for {entrypoint}"


# Tracebacks that show the server and the application speak different interfaces.
WSGI_UNDER_ASGI = re.compile(r"__call__\(\) missing 1 required positional argument: 'start_response'")
ASGI_UNDER_WSGI = re.compile(r"__call__\(\) missing (1 required positional argument: 'send'|2 required positional "
                             r"arguments: 'receive' and 'send')")
