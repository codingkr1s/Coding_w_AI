"""Dependency preflight: can the test environment run the generated application at all? (deterministic, no AI)

Before tests run, Wingman compares three things:

  1. what the code imports (AST of every generated .py file; standard library and the project's own modules are not
     dependencies; imports guarded by `try/except ImportError` are optional),
  2. what the manifest declares (`requirements.txt`, parsed with `packaging`; URLs, paths and pip options are refused),
  3. what the sandbox image really provides (a probe runs `importlib.metadata.packages_distributions()` inside the image
     with `--network none`, so the import name -> distribution mapping comes from the installed packages themselves,
     not from a hand-written list).

Import names and distribution names differ (`yaml` comes from `PyYAML`, `multipart` from `python-multipart`). A mapping
is only used when it is known from an installed distribution (in the image or on this machine) or when the names are
equal after PEP 503 normalisation. Anything else is reported as unresolved, never guessed.

The project environment: the base sandbox image has a fixed set of packages and tests run without network. A project
that declares more dependencies gets a derived image `wingman-sandbox-env:<hash>` built FROM the base image with
exactly the validated declared requirements (`pip install` in the build only; the tests still run with
`--network none`, read-only, non-root). Building it is an explicit developer action.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path, PurePosixPath

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from ..models.testing import PreflightIssue, PreflightReport

ENV_REPO = "wingman-sandbox-env"
MAX_PACKAGES = 40
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

PROBE_SCRIPT = (
    "import importlib.metadata as m, json, sys\n"
    "dists = sorted({(d.metadata['Name'] or '') for d in m.distributions()} - {''})\n"
    "print(json.dumps({'python': sys.version.split()[0], 'modules': m.packages_distributions(), 'dists': dists}))\n"
)


# ------------------------------------------------------------------ requirements

def parse_requirements(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    """(valid requirement strings, [(line, why refused)]). Only plain PEP 508 requirements from the default index."""
    valid: list[str] = []
    refused: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-"):
            refused.append((line, "pip options (-r, -e, --index-url, ...) are not installed by Wingman"))
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement as e:
            refused.append((line, f"not a valid requirement: {e}"))
            continue
        if req.url:
            refused.append((line, "direct URLs and local paths are not installed by Wingman"))
            continue
        if not _NAME.match(req.name):
            refused.append((line, "unusual package name"))
            continue
        valid.append(str(req))
    return valid[:MAX_PACKAGES], refused + [(r, "more than 40 packages") for r in valid[MAX_PACKAGES:]]


def declared_names(requirements: list[str]) -> set[str]:
    return {canonicalize_name(Requirement(r).name) for r in requirements}


# ------------------------------------------------------------------ imports

def local_roots(files: list[str]) -> set[str]:
    """Top-level names the project itself provides (its packages and modules, the tests, conftest)."""
    roots = {"tests", "conftest"}
    for f in files:
        first = PurePosixPath(f).parts[0]
        roots.add(first[:-3] if first.endswith(".py") else first)
    return roots


def test_tree_modules(files: list[str]) -> set[str]:
    """Top-level names the project's own tests folder can provide to its tests: helper modules (tests/helper.py,
    tests/integration/_api.py) and helper packages (tests/helpers/__init__.py). pytest puts a test file's directory on
    sys.path and conftest.py may add more, so such a helper is imported by its bare name. Used only for imports made by
    the tests, and a name that a declared or installed distribution provides is not treated as local (see `analyse`)."""
    names: set[str] = set()
    for f in files:
        parts = PurePosixPath(f).parts
        if parts[0] != "tests" or len(parts) < 2 or not parts[-1].endswith(".py"):
            continue
        if parts[-1] == "__init__.py":
            if len(parts) >= 3:
                names.add(parts[-2])
        else:
            names.add(parts[-1][:-3])
    return names


def imports_of(sources: dict[str, str], local: set[str]) -> dict[str, dict]:
    """Third-party top-level modules imported by the code: {module: {"files": [...], "optional": bool}}."""
    found: dict[str, dict] = {}
    for path, text in sources.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        optional_nodes = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and any(_catches_import_error(h) for h in node.handlers):
                optional_nodes |= {id(n) for b in node.body for n in ast.walk(b)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                root = name.split(".")[0]
                if root in sys.stdlib_module_names or root in local or root == "__future__":
                    continue
                entry = found.setdefault(root, {"files": [], "optional": True})
                if path not in entry["files"]:
                    entry["files"].append(path)
                entry["optional"] = entry["optional"] and id(node) in optional_nodes
    return found


def _catches_import_error(handler: ast.ExceptHandler) -> bool:
    names = [handler.type] if not isinstance(handler.type, ast.Tuple) else list(handler.type.elts)
    return handler.type is None or any(isinstance(n, ast.Name) and n.id in ("ImportError", "ModuleNotFoundError", "Exception")
                                       for n in names)


# ------------------------------------------------------------------ analysis

def analyse(sources: dict[str, str], files: list[str], requirements_text: str | None, probe: dict | None,
            image: str = "", environment: str = "unknown", entrypoint: str = "") -> PreflightReport:
    """Compare imports, declared dependencies and the environment. Pure: the probe result is passed in."""
    report = PreflightReport(checked_at=time.time(), image=image, environment=environment,  # type: ignore[arg-type]
                             python=(probe or {}).get("python", ""))
    valid, refused = parse_requirements(requirements_text or "")
    report.declared = report.installable = valid
    for line, why in refused:
        report.issues.append(PreflightIssue(kind="invalid_requirement", severity="warning", distribution=line,
                                            files=["requirements.txt"], detail=why))
    declared = declared_names(valid)
    imported = imports_of({p: t for p, t in sources.items() if not p.startswith("tests/")}, local_roots(files))
    # A test helper that has the name of a declared or installed distribution stays a third-party import: it must not
    # hide a missing or undeclared dependency.
    provided = set((probe or {}).get("modules", {})) | {m for m in test_tree_modules(files) if canonicalize_name(m) in declared}
    test_imports = imports_of({p: t for p, t in sources.items() if p.startswith("tests/")},
                              local_roots(files) | (test_tree_modules(files) - provided))
    test_only = {m for m in test_imports if m not in imported}   # test tooling (pytest, httpx): not an app dependency
    for module, info in test_imports.items():
        imported.setdefault(module, {"files": [], "optional": info["optional"]})["files"] += info["files"]
    report.third_party = {m: sorted(set(i["files"])) for m, i in sorted(imported.items())}

    in_image: dict[str, list[str]] = (probe or {}).get("modules", {})
    image_dists = {canonicalize_name(d) for d in (probe or {}).get("dists", [])}
    try:
        on_host = metadata.packages_distributions()
    except Exception:  # pragma: no cover - broken metadata on the host must not stop the check
        on_host = {}

    for module, info in sorted(imported.items()):
        # Who provides the module: an installed distribution says so itself (image first, then this machine);
        # otherwise only a declared requirement whose normalised name equals the module name.
        providers = in_image.get(module) or on_host.get(module) or \
            [Requirement(d).name for d in valid if canonicalize_name(Requirement(d).name) == canonicalize_name(module)]
        names = [canonicalize_name(p) for p in providers]
        declared_provider = next((n for n in names if n in declared), "")
        files_ = sorted(set(info["files"]))
        if probe is not None and module in in_image:
            if not declared_provider and not info["optional"] and module not in test_only:
                report.issues.append(PreflightIssue(
                    kind="not_declared", severity="warning", module=module, distribution=names[0] if names else "",
                    files=files_, detail=f"The test sandbox happens to provide '{module}', but requirements.txt does not "
                    "declare it, so the deployment would not install it."))
            continue
        if info["optional"]:
            report.issues.append(PreflightIssue(kind="unresolved" if not names else "not_installed", severity="info",
                                                module=module, distribution=names[0] if names else "", files=files_,
                                                detail="Optional import (guarded by try/except ImportError)."))
            continue
        severity = "blocking" if probe is not None else "warning"
        if declared_provider:
            if probe is not None:
                report.issues.append(PreflightIssue(
                    kind="not_installed", severity="blocking", module=module, distribution=declared_provider, files=files_,
                    detail=f"requirements.txt declares {declared_provider}, but the test environment does not have it."))
        elif names:
            report.issues.append(PreflightIssue(
                kind="not_declared", severity=severity, module=module, distribution=names[0], files=files_,
                detail=f"The code imports '{module}' (from the package {names[0]}), but requirements.txt does not declare it."))
        else:
            report.issues.append(PreflightIssue(
                kind="unresolved", severity=severity, module=module, files=files_,
                detail=f"The code imports '{module}', no declared dependency provides it, and Wingman cannot tell which "
                "package does. Declare the right package yourself; Wingman does not guess."))

    if probe is not None:
        for req in valid:
            name = canonicalize_name(Requirement(req).name)
            if name not in image_dists and not any(i.distribution == name for i in report.issues):
                report.issues.append(PreflightIssue(
                    kind="not_installed", severity="blocking", distribution=name, files=["requirements.txt"],
                    detail=f"requirements.txt declares {name}, but the test environment does not have it."))
    else:
        report.issues.append(PreflightIssue(kind="sandbox_unavailable", severity="warning",
                                            detail="The test environment could not be inspected (Docker unavailable)."))

    if entrypoint:
        module = entrypoint.split(":")[0].replace(".", "/")
        if f"{module}.py" not in files and f"{module}/__init__.py" not in files:
            report.issues.append(PreflightIssue(kind="missing_entrypoint", severity="blocking", files=[entrypoint],
                                                detail=f"The entry point {entrypoint} does not exist in the generated code."))
    report.ok = not report.blocking
    return report


# ------------------------------------------------------------------ environments

def environment_tag(base_image: str, requirements: list[str]) -> str:
    digest = hashlib.sha256((base_image + "\n" + "\n".join(sorted(requirements))).encode()).hexdigest()[:12]
    return f"{ENV_REPO}:{digest}"


def dockerfile(base_image: str, requirements: list[str]) -> str:
    """Exec-form RUN (no shell): every requirement is one argument, so nothing in a line can become a command."""
    for r in requirements:  # defence in depth: only strings that passed parse_requirements
        Requirement(r)
    args = ["pip", "install", "--no-cache-dir", "--disable-pip-version-check", *requirements]
    return (f"FROM {base_image}\n"
            f"LABEL wingman.requirements={json.dumps(';'.join(requirements))}\n"
            f"RUN {json.dumps(args)}\n")


def build_context(base_image: str, requirements: list[str]) -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="wingman-env-")
    (Path(tmp.name) / "Dockerfile").write_text(dockerfile(base_image, requirements), encoding="utf-8")
    return tmp
