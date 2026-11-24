"""P5 read model and authoring: what tests exist (before any run), and adding tests by hand.

Inventory (deterministic, no AI, no run): every test module of the manifest, the tests in it found by AST (a
parametrised test counts once; its variants are only known after a run), the requirement and acceptance-criterion
markers, and a category from the path. This is what the Tests screen shows right after generation.

Manual test: the developer writes or edits a module under tests/. `preview` validates it (path, syntax, at least one
test function, markers that name existing requirements and criteria) and returns the exact diff; nothing is written.
`apply` writes it through the guarded writer only when the file on disk is still the one previewed (sha), records the
change, and marks earlier results as out of date. The explicit apply after the diff is the approval; the developer
then runs the tests. Application code can never be written through this path.

AI-assisted tests go through the existing Change Studio "tests" change (changes.py, `_analyze_tests`), restricted to
the criteria the developer selected; there is no second generation pipeline.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .models.code import CodeManifest
from .models.requirements import RequirementsDoc
from .tools.codewriter import CodeWriter, UnsafePathError, sha
from .tools.pyast import criterion_markers, requirement_markers

TEST_PATH = re.compile(r"^tests/(?:[A-Za-z0-9_]+/)*test_[A-Za-z0-9_]+\.py$")


def _category(path: str) -> str:
    parts = path.split("/")
    return parts[1] if len(parts) > 2 else "tests"


def _parametrised(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                "parametrize" in ast.unparse(d) for d in node.decorator_list):
            names.add(node.name)
    return names


def describe_module(path: str, source: str) -> dict[str, Any]:
    reqs = requirement_markers(source)
    crits = criterion_markers(source)
    param = _parametrised(source)
    try:
        ast.parse(source)
        syntax = ""
    except SyntaxError as e:
        syntax = f"line {e.lineno}: {e.msg}"
    tests = [{"name": name, "id": f"{path}::{name}", "requirement_ids": rids, "criteria": crits.get(name, []),
              "parametrised": name.split("::")[-1] in param} for name, rids in reqs.items()]
    return {"path": path, "category": _category(path), "tests": tests, "count": len(tests), "syntax_error": syntax,
            "lines": source.count("\n") + 1}


def inventory(orch: Any, project: Any) -> dict[str, Any]:
    manifest = project.read("code", CodeManifest)
    requirements = project.read("requirements", RequirementsDoc)
    if manifest is None:
        return {"files": [], "total": 0, "requirements": {}, "criteria": {}, "parametrised": 0}
    writer = CodeWriter(project)
    files = []
    for f in sorted(manifest.files, key=lambda f: f.path):
        if f.kind != "test" or not f.path.endswith(".py") or f.path.endswith(("__init__.py", "conftest.py")):
            continue
        text = writer.read(f.path)
        if text is None:
            continue
        files.append(describe_module(f.path, text) | {"origin": f.origin})
    # modules the developer added by hand under tests/ but that are not in the manifest are still listed
    known = {f["path"] for f in files}
    for path in writer.list_files():
        if TEST_PATH.match(path) and path not in known:
            text = writer.read(path) or ""
            files.append(describe_module(path, text) | {"origin": "unrecorded"})
    by_req: dict[str, int] = {}
    by_crit: dict[str, int] = {}
    for module in files:
        for t in module["tests"]:
            for r in t["requirement_ids"]:
                by_req[r] = by_req.get(r, 0) + 1
            for c in t["criteria"]:
                by_crit[c] = by_crit.get(c, 0) + 1
    functional = [r for r in (requirements.requirements if requirements else []) if r.type == "functional"]
    all_criteria = [f"{r.id}#{i}" for r in (requirements.requirements if requirements else [])
                    for i in range(1, len(r.acceptance_criteria) + 1)]
    return {
        "files": files,
        "total": sum(m["count"] for m in files),
        "parametrised": sum(t["parametrised"] for m in files for t in m["tests"]),
        "requirements": by_req,
        "criteria": by_crit,
        "functional_with_tests": sum(1 for r in functional if by_req.get(r.id)),
        "functional": len(functional),
        "criteria_marked": sum(1 for c in all_criteria if by_crit.get(c)),
        "criteria_total": len(all_criteria),
        "code_version": project.meta().versions.get("code", 0),
        "note": "Counted from the source (AST) without running anything; a parametrised test counts once.",
    }


def validate(project: Any, path: str, content: str) -> dict[str, Any]:
    """Problems that block writing (errors) and that the developer should know (warnings)."""
    errors, warnings = [], []
    if not TEST_PATH.match(path):
        errors.append("The file must be a test module under tests/, named test_<name>.py (letters, digits, _).")
    try:
        CodeWriter(project).resolve(path)
    except UnsafePathError as e:
        errors.append(str(e))
    info = describe_module(path, content)
    if info["syntax_error"]:
        errors.append(f"The module does not parse ({info['syntax_error']}).")
    elif not info["tests"]:
        errors.append("The module defines no test (a function or method whose name starts with test).")
    requirements = project.read("requirements", RequirementsDoc)
    known = {r.id: len(r.acceptance_criteria) for r in (requirements.requirements if requirements else [])}
    for t in info["tests"]:
        unknown = [r for r in t["requirement_ids"] if r not in known]
        if unknown:
            errors.append(f"{t['name']} names unknown requirement(s): {', '.join(unknown)}.")
        for c in t["criteria"]:
            rid, _, n = c.partition("#")
            if rid not in known or not n.isdigit() or not 1 <= int(n) <= known[rid]:
                errors.append(f"{t['name']} marks criterion {c}, which does not exist.")
            elif rid not in t["requirement_ids"]:
                warnings.append(f"{t['name']} marks {c} but not @pytest.mark.requirement(\"{rid}\").")
        if not t["requirement_ids"]:
            warnings.append(f"{t['name']} has no @pytest.mark.requirement marker, so it is not evidence for any requirement.")
    if "import pytest" not in content and ("pytest.mark" in content or "pytest.raises" in content):
        errors.append("The module uses pytest but does not import it.")
    return {"errors": errors, "warnings": warnings, "module": info}


class TestDraftIn(BaseModel):
    __test__ = False
    path: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=200_000)
    base_sha: str = ""          # sha of the file the diff was shown against ("" = the file must not exist)


def preview(orch: Any, project: Any, path: str, content: str) -> dict[str, Any]:
    writer = CodeWriter(project)
    checks = validate(project, path, content)
    current = writer.read(path) if not checks["errors"] or TEST_PATH.match(path) else None
    return checks | {"path": path, "exists": current is not None, "base_sha": sha(current) if current is not None else "",
                     "diff": writer.preview(path, content) if TEST_PATH.match(path) else "",
                     "unchanged": current is not None and sha(current) == sha(content)}


def apply(orch: Any, project: Any, body: TestDraftIn) -> dict[str, Any]:
    from .orchestrator import BusyError
    if orch.is_busy(project.id):
        raise BusyError("The agents are still working; try again in a moment.")
    checks = validate(project, body.path, body.content)
    if checks["errors"]:
        raise ValueError(" ".join(checks["errors"]))
    writer = CodeWriter(project)
    current = writer.read(body.path)
    if (sha(current) if current is not None else "") != body.base_sha:
        raise FileExistsError("The file changed since the diff was shown; preview it again.")
    manifest = orch._manifest(project) or CodeManifest()
    rids = sorted({r for t in checks["module"]["tests"] for r in t["requirement_ids"]})
    infos = {body.path: {"kind": "test", "layer": "tests", "elements": [], "requirement_ids": rids}}
    files = {body.path: body.content}
    for pkg_dir in sorted({"/".join(body.path.split("/")[:i]) for i in range(1, body.path.count("/") + 1)}):
        init = f"{pkg_dir}/__init__.py"
        if writer.read(init) is None:
            files[init] = ""
            infos[init] = {"kind": "test", "layer": "tests", "elements": [], "requirement_ids": []}
    before = orch._snapshot(project)
    manifest, notes = orch._store_files(project, files, infos, overwrite=True, origin="developer-edit", manifest=manifest)
    for f in manifest.files:
        if f.path == body.path:
            f.origin = "developer-edit"
    version = orch._save_manifest(project, manifest, "developer", f"Test {'edited' if current is not None else 'added'}: {body.path}")
    names = [t["name"] for t in checks["module"]["tests"]]
    orch._record_change(project, "test_added" if current is None else "test_edited",
                        f"{'Added' if current is None else 'Edited'} {body.path} ({len(names)} test(s): {', '.join(names[:5])})",
                        before, orch._snapshot(project), [body.path])
    orch._mark_stale(project, ["tests"], f"Tests changed ({body.path}); run them to get evidence")
    orch._say(project, "developer", f"{'Added' if current is None else 'Edited'} `{body.path}` with {len(names)} test(s). "
              "Run the tests to turn them into evidence.", kind="edit", payload={"artefact": "code", "path": body.path})
    return {"version": version, "path": body.path, "tests": names, "notes": notes}


class TargetedTestsIn(BaseModel):
    criteria: list[str] = Field(default=[], max_length=20)       # "REQ-3#2"
    requirements: list[str] = Field(default=[], max_length=20)   # whole requirements without criterion markers


def targeted_request(project: Any, body: TargetedTestsIn) -> str:
    """The Change Studio request text for tests that close exactly these gaps (parsed back by `selected_gaps`)."""
    requirements = project.read("requirements", RequirementsDoc)
    known = {r.id: r for r in (requirements.requirements if requirements else [])}
    crits = []
    for c in body.criteria:
        rid, _, n = c.partition("#")
        if rid in known and n.isdigit() and 1 <= int(n) <= len(known[rid].acceptance_criteria):
            crits.append(c)
    reqs = [r for r in body.requirements if r in known]
    if not crits and not reqs:
        raise ValueError("Select at least one existing requirement or acceptance criterion.")
    parts = [f"{c.split('#')[0]} criterion {c.split('#')[1]} ({c})" for c in crits] + reqs
    return "Write tests only for: " + ", ".join(parts) + ". Do not change application code."


def selected_gaps(request: str) -> tuple[set[tuple[str, int]], set[str]]:
    """Criteria (REQ-3#2) and bare requirement ids named in a targeted test request."""
    crits = {(m.group(1), int(m.group(2))) for m in re.finditer(r"\b(REQ-\d+)#(\d+)\b", request)}
    named = set(re.findall(r"\bREQ-\d+\b", re.sub(r"\bREQ-\d+#\d+\b|\bREQ-\d+ criterion \d+", "", request)))
    return crits, named


def register(app: FastAPI, orchestrator: Any, project_or_404: Any) -> None:
    @app.get("/api/projects/{project_id}/tests/inventory")
    async def tests_inventory(project_id: str) -> dict:
        return inventory(orchestrator, project_or_404(project_id))

    @app.get("/api/projects/{project_id}/tests/file")
    async def tests_file(project_id: str, path: str) -> dict:
        project = project_or_404(project_id)
        if not path.startswith("tests/"):
            raise HTTPException(status_code=400, detail="Only files under tests/ are served here.")
        text = CodeWriter(project).read(path)
        if text is None:
            raise HTTPException(status_code=404, detail="No such test file")
        return {"path": path, "content": text, "sha": sha(text)}

    @app.post("/api/projects/{project_id}/tests/draft/preview")
    async def tests_draft_preview(project_id: str, body: TestDraftIn) -> dict:
        return preview(orchestrator, project_or_404(project_id), body.path, body.content)

    @app.post("/api/projects/{project_id}/tests/draft/apply")
    async def tests_draft_apply(project_id: str, body: TestDraftIn) -> dict:
        project = project_or_404(project_id)
        try:
            return apply(orchestrator, project, body)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        except FileExistsError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None

    @app.post("/api/projects/{project_id}/tests/targeted", status_code=202)
    async def tests_targeted(project_id: str, body: TargetedTestsIn) -> dict:
        project = project_or_404(project_id)
        try:
            text = targeted_request(project, body)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        plan = orchestrator.create_change(project_id, "tests", text)
        return {"change_id": plan.id, "request": text}
