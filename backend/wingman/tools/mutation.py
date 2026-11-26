"""Bounded mutation testing with a small AST mutator (no extra dependency, runs in the existing sandbox).

Why not mutmut: the sandbox image has no network and a fixed set of packages, mutmut rewrites files in place and
runs its own test driver. Here each mutant is one small, realistic defect applied to a copy of the application;
the existing sandbox runner (Docker, or the explicitly allowed local runner) executes the tests with a short timeout.

Operators (chosen because they mirror typical LLM/code defects): a validation `raise` becomes `pass`, comparison
operators flip, `and`/`or` swap, a negation in a condition is dropped, an integer constant is shifted by one,
a returned value becomes `None`.
"""

from __future__ import annotations

import ast
import copy
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..models.verification import Mutant

_FLIP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
         ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
_SYMBOL = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.GtE: ">=", ast.Gt: ">", ast.LtE: "<=", ast.In: "in",
           ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not"}
# Order = priority when the sample is smaller than the number of sites: validation and branching defects first.
OPERATOR_ORDER = ["raise -> pass", "comparison", "drop not", "and/or", "return None", "constant +1"]


@dataclass
class Site:
    file: str
    line: int
    operator: str
    index: int          # n-th site of this operator in the file (stable for the same source)
    original: str
    mutated: str


class _Finder(ast.NodeVisitor):
    def __init__(self):
        self.sites: list[tuple[str, ast.AST, str, str]] = []
        self._in_function = 0

    def visit_FunctionDef(self, node):
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Raise(self, node):
        if self._in_function:
            self.sites.append(("raise -> pass", node, ast.unparse(node), "pass"))
        self.generic_visit(node)

    def visit_Compare(self, node):
        if self._in_function and len(node.ops) == 1 and type(node.ops[0]) in _FLIP:
            op = type(node.ops[0])
            mutated = copy.deepcopy(node)
            mutated.ops = [_FLIP[op]()]
            self.sites.append(("comparison", node, ast.unparse(node), ast.unparse(mutated)))
        self.generic_visit(node)

    def visit_If(self, node):
        if self._in_function and isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not):
            self.sites.append(("drop not", node.test, ast.unparse(node.test), ast.unparse(node.test.operand)))
        self.generic_visit(node)

    def visit_BoolOp(self, node):
        if self._in_function:
            other = "or" if isinstance(node.op, ast.And) else "and"
            mutated = copy.deepcopy(node)
            mutated.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            self.sites.append(("and/or", node, ast.unparse(node), ast.unparse(mutated) if other else ""))
        self.generic_visit(node)

    def visit_Return(self, node):
        if self._in_function and node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None):
            self.sites.append(("return None", node, ast.unparse(node), "return None"))
        self.generic_visit(node)

    def visit_Constant(self, node):
        if self._in_function and isinstance(node.value, int) and not isinstance(node.value, bool):
            self.sites.append(("constant +1", node, repr(node.value), repr(node.value + 1)))


def find_sites(path: str, source: str) -> list[Site]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    finder = _Finder()
    finder.visit(tree)
    counters: dict[str, int] = {}
    sites = []
    for operator, node, original, mutated in finder.sites:
        index = counters.get(operator, 0)
        counters[operator] = index + 1
        sites.append(Site(path, getattr(node, "lineno", 0), operator, index, original[:160], mutated[:160]))
    return sites


class _Apply(ast.NodeTransformer):
    """Apply exactly one mutation: the `index`-th site of `operator` (same traversal order as _Finder)."""

    def __init__(self, operator: str, index: int):
        self.operator, self.index, self.seen, self.done = operator, index, -1, False
        self._in_function = 0

    def _hit(self, operator: str) -> bool:
        if self.done or operator != self.operator or not self._in_function:
            return False
        self.seen += 1
        if self.seen == self.index:
            self.done = True
            return True
        return False

    def visit_FunctionDef(self, node):
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Raise(self, node):
        if self._hit("raise -> pass"):
            return ast.copy_location(ast.Pass(), node)
        self.generic_visit(node)
        return node

    def visit_Compare(self, node):
        if len(node.ops) == 1 and type(node.ops[0]) in _FLIP and self._hit("comparison"):
            node.ops = [_FLIP[type(node.ops[0])]()]
            return node
        self.generic_visit(node)
        return node

    def visit_If(self, node):
        if isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not) and self._hit("drop not"):
            node.test = node.test.operand
        self.generic_visit(node)
        return node

    def visit_BoolOp(self, node):
        if self._hit("and/or"):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            return node
        self.generic_visit(node)
        return node

    def visit_Return(self, node):
        if node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None) \
                and self._hit("return None"):
            node.value = ast.Constant(value=None)
            return node
        self.generic_visit(node)
        return node

    def visit_Constant(self, node):
        if isinstance(node.value, int) and not isinstance(node.value, bool) and self._hit("constant +1"):
            return ast.copy_location(ast.Constant(value=node.value + 1), node)
        return node


def apply_site(source: str, site: Site) -> str | None:
    """The mutated module source, or None if the site no longer exists."""
    tree = ast.parse(source)
    applier = _Apply(site.operator, site.index)
    tree = applier.visit(tree)
    if not applier.done:
        return None
    ast.fix_missing_locations(tree)
    return ast.unparse(tree) + "\n"


def select_sites(sites: list[Site], limit: int) -> list[Site]:
    """A deterministic, spread-out sample: round-robin over files, operators in OPERATOR_ORDER priority."""
    by_file: dict[str, list[Site]] = {}
    for s in sorted(sites, key=lambda s: (s.file, OPERATOR_ORDER.index(s.operator), s.line, s.index)):
        by_file.setdefault(s.file, []).append(s)
    chosen: list[Site] = []
    while len(chosen) < limit and any(by_file.values()):
        for file in sorted(by_file):
            if by_file[file] and len(chosen) < limit:
                chosen.append(by_file[file].pop(0))
    return chosen


def mutant_workspace(app_dir: Path, site: Site, mutated_source: str) -> Path:
    """A throw-away copy of the application with one mutated file. The caller deletes it."""
    tmp = Path(tempfile.mkdtemp(prefix="wingman-mutant-"))
    work = tmp / "app"
    shutil.copytree(app_dir, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", ".env"))
    (work / site.file).write_text(mutated_source, encoding="utf-8")
    return work


def _is_collection_error(case) -> bool:
    """pytest reports a module it could not import/collect as an `error` case with this message (JUnit)."""
    return case.outcome == "error" and (case.message or "").lower().startswith(("collection failure", "error collecting"))


def classify_run(exit_code: int, timed_out: bool, cases: list, timeout_s: float) -> tuple[str, str, str, list]:
    """(outcome, evidence, detail, detecting cases) for one executed mutant, from the run's exit code and JUnit cases.

    Only a test that actually ran and failed is a detection. A non-zero exit alone is not: pytest also exits non-zero
    when it cannot collect the tests, when it is interrupted, or when the container or runner fails."""
    if timed_out:
        return ("timeout", "timeout",
                f"Execution exceeded {timeout_s:g} seconds. Test detection could not be confirmed.", [])
    if exit_code not in (0, 1, 2):
        # 125 Docker could not start, 137 killed (memory), 3 pytest internal error, 4 usage error, 5 no tests collected
        reason = {125: "Docker could not start the container", 137: "the test process was killed (memory limit)",
                  3: "pytest hit an internal error", 4: "pytest was called incorrectly",
                  5: "no tests were collected"}.get(exit_code, "the test runner failed")
        return "error", "runner", f"{reason[0].upper()}{reason[1:]} (exit {exit_code}); no valid result.", []
    collection = [c for c in cases if _is_collection_error(c)]
    detecting = [c for c in cases if c.outcome == "failed" or (c.outcome == "error" and not _is_collection_error(c))]
    if detecting:
        failed = [c for c in detecting if c.outcome == "failed"]
        first = (failed or detecting)[0]
        how = ("an assertion failed" if "assert" in (first.message or "").lower() else "a test failed") if failed \
            else "a test errored while running against the mutant"
        return ("killed", "test_failure" if failed else "test_error",
                f"Detected: {how} ({first.id}).", detecting)
    if collection or exit_code == 2:
        return ("error", "collection",
                "The tests could not be collected with this mutant (import or collection error); no test ran, "
                "so detection is not confirmed.", [])
    ran = [c for c in cases if c.outcome in ("passed", "failed", "error")]
    if exit_code == 0 and ran:
        return "survived", "tests_passed", f"All {len(ran)} tests that ran still pass with this defect.", []
    if exit_code == 0:
        return ("inconclusive", "no_results",
                "The run finished, but no test result was recorded (no tests ran or all were skipped).", [])
    return ("inconclusive", "contradictory",
            "pytest reported failures (exit 1), but its report names no failing test; the result cannot be confirmed.", [])


def to_mutant(n: int, site: Site) -> Mutant:
    return Mutant(id=f"M{n}", file=site.file, line=site.line, operator=site.operator,
                  original=site.original, mutated=site.mutated)


def now() -> float:
    return time.time()
