"""Where does the generated application show something to the user? Deterministic discovery of the UI surface.

A change the user should SEE (a counter, a label, a new button) is only complete when the code that renders the page
changes too. The design describes classes; the page is often not a class at all:

    embedded    HTML or JavaScript inside a Python string (a route that returns an HTML page, an f-string template)
    template    a template or page file (.html, .j2, .jinja, ...)
    script      a browser script (.js, .ts, ...)

Observed: in two Tic-Tac-Toe runs the whole page lived in a string inside `main.py`, a module with no design class.
The impact analysis followed the classes only, so the move counter was added to the backend and never displayed.

Also deterministic: whether a request asks for something user-visible (`user_visible`), and which Python files serve
HTTP routes (`route_files`). Nothing here calls a model.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

MARKUP_RE = re.compile(r"<!doctype html|<html[\s>]|<body[\s>]|<(?:div|span|button|form|table|main|section|h[1-6]|p|ul|li)"
                       r"[\s>][^<]{0,400}</|<script[\s>]", re.I)
SCRIPT_RE = re.compile(r"document\.(?:getElementById|querySelector(?:All)?|createElement)|\.innerText\b|\.textContent\b"
                       r"|\.innerHTML\b|addEventListener\(")
TEMPLATE_EXT = {".html", ".htm", ".j2", ".jinja", ".jinja2", ".vue", ".svelte"}
SCRIPT_EXT = {".js", ".mjs", ".ts", ".tsx", ".jsx"}
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "route", "api_route", "websocket"}

# Words that say the user should see or operate something. A pure rule ("reject bookings after 18:00") is not one.
VISIBLE_RE = re.compile(
    r"\b(?:visible|visibly|display(?:s|ed|ing)?|show(?:s|n|ing)?|see|seen|appear(?:s|ing)?|render(?:s|ed|ing)?"
    r"|on (?:the )?(?:screen|page|board)|user interface|\bui\b|frontend|front-end|web page|page|screen|button|label"
    r"|banner|indicator|badge|counter|tooltip|heading|highlight\w*|colou?r)\b", re.I)


def user_visible(text: str) -> bool:
    return bool(VISIBLE_RE.search(text or ""))


@dataclass
class Surface:
    path: str
    kind: str                                   # embedded | template | script
    symbols: list[str] = field(default_factory=list)   # functions holding the markup (embedded only)

    def describe(self) -> str:
        if self.kind == "embedded":
            where = f" in {', '.join(self.symbols)}" if self.symbols else ""
            return f"HTML/JavaScript embedded in Python{where}"
        return {"template": "page template", "script": "browser script"}[self.kind]


def _strings(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str))]
    return []


def _is_markup(text: str) -> bool:
    return len(text) >= 40 and bool(MARKUP_RE.search(text) or (SCRIPT_RE.search(text) and "<" in text))


def embedded_markup(source: str) -> list[str] | None:
    """Names of the functions (or "<module>") whose string literals hold HTML/JS; None when the file has none."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    found: list[str] = []

    def visit(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            name = owner
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = child.name if owner == "<module>" else f"{owner}.{child.name}"
            elif isinstance(child, ast.ClassDef):
                name = child.name
            if any(_is_markup(s) for s in _strings(child)) and name not in found:
                found.append(name)
            visit(child, name)

    visit(tree, "<module>")
    return found or None


def route_files(sources: dict[str, str]) -> list[str]:
    """Python files that register HTTP routes (@app.get(...), @router.post(...), @bp.route(...), app.add_url_rule)."""
    result = []
    for path, text in sources.items():
        if not path.endswith(".py") or path.startswith("tests/"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            decorators = node.decorator_list if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else []
            calls = [d.func for d in decorators if isinstance(d, ast.Call)]
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_url_rule":
                calls.append(node.func)
            if any(isinstance(f, ast.Attribute) and (f.attr in ROUTE_METHODS or f.attr == "add_url_rule") for f in calls):
                result.append(path)
                break
    return sorted(result)


def ui_surface(sources: dict[str, str]) -> list[Surface]:
    """Every file of the application that renders what the user sees. Tests and deployment files are never one."""
    result = []
    for path, text in sorted(sources.items()):
        if path.startswith("tests/") or "/tests/" in path:
            continue
        ext = PurePosixPath(path).suffix.lower()
        if ext == ".py":
            symbols = embedded_markup(text)
            if symbols:
                result.append(Surface(path, "embedded", symbols))
        elif ext in TEMPLATE_EXT:
            result.append(Surface(path, "template"))
        elif ext in SCRIPT_EXT:
            result.append(Surface(path, "script"))
    return result
