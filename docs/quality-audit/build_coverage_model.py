"""Builds docs/quality-audit/coverage-model.json from the real code (read-only):

  - every HTTP route of the FastAPI app (method, path, handler, area),
  - whether the frontend calls it (string match of the path template in frontend/src),
  - which backend test files exercise it (path match in backend/tests),
  - the lifecycle state machine (phase statuses) and the Change Studio transitions (models/change.ALLOWED).

Run from the repository root:  PYTHONPATH=backend python docs/quality-audit/build_coverage_model.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

AREAS = [
    ("assistant", r"/chat|/design/proposals"), ("requirements", r"/requirements|/answers"),
    ("architecture", r"/design|/review|/propagate|/diagram"), ("code", r"/code"),
    ("tests", r"/tests|/proposal|/repairs|/preflight|/environment|/dependencies"), ("deployment", r"/deploy"),
    ("runtime", r"/runtime"), ("maintenance", r"/maintenance|/reconcile|/drift"), ("changes", r"/changes"),
    ("blueprint", r"/blueprint|/trace|/impact|/compare|/history"), ("verification", r"/verification|/mutation|/quality"),
    ("evidence", r"/evidence|/activity|/events|/budget|/calls|/fallback"), ("projects", r"^/api/projects(/\{project_id\})?$"),
    ("system", r"^/api/(health|sandbox|settings|models)"),
]


def area_of(path: str) -> str:
    for name, rx in AREAS:
        if re.search(rx, path):
            return name
    return "other"


def template_regex(path: str) -> re.Pattern:
    # /api/projects/{project_id}/tests/run  ->  matches `/api/projects/${id}/tests/run` in TS sources
    parts = re.split(r"\{[^}]+\}", path)
    return re.compile(r"[^\"'`]*".join(re.escape(p) for p in parts))


def helper_call(path: str, files: list[str]) -> bool:
    """A call through a path helper (e.g. runtimeApi: `${base(id)}/${sid}/command`): the route's first segment after the
    project and its last static segment appear in the same file, with a template expression between them."""
    rest = path.replace("/api/projects/{project_id}/", "")
    parts = [p for p in re.split(r"\{[^}]+\}", rest) if p.strip("/")]
    if len(parts) < 2:
        return False
    head, tail = parts[0].strip("/").split("/")[0], parts[-1].rstrip("/")
    return any(head in f and re.search(r"\}" + re.escape(tail) + r"[`'\"]", f) for f in files)


def main() -> None:
    import os
    os.environ.setdefault("WINGMAN_LLM", "mock")
    from wingman.api import create_app  # noqa: WPS433
    from wingman.models.change import ALLOWED
    from wingman.models.project import PHASES

    app = create_app()
    front_files = [p.read_text(encoding="utf-8") for p in (ROOT / "frontend" / "src").rglob("*.ts*")]
    front = "\n".join(front_files)
    front += "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "frontend" / "scripts").glob("*.mjs"))
    tests = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "backend" / "tests").glob("test_*.py")}
    routes = []
    for r in app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api/"):
            continue
        for method in sorted(getattr(r, "methods", []) - {"HEAD", "OPTIONS"}):
            rx = template_regex(path.replace("/api/projects/{project_id}", ""))
            ui_rx = template_regex(path.replace("/api/projects/{project_id}", "/api/projects/"))
            ui = bool(ui_rx.search(front)) or bool(rx.search(front)) or helper_call(path, front_files)
            covered = sorted(n for n, t in tests.items() if rx.search(t) or ui_rx.search(t))
            routes.append({"method": method, "path": path, "handler": r.endpoint.__name__, "area": area_of(path),
                           "called_by_ui_or_scripts": ui, "backend_tests_by_path": covered})
    model = {
        "generated_from": "backend/wingman (FastAPI routes), frontend/src + frontend/scripts, backend/tests",
        "phases": list(PHASES),
        "phase_statuses": ["locked", "active", "review", "approved", "stale", "failed", "blocked"],
        "change_transitions": {k: sorted(v) for k, v in ALLOWED.items()},
        "routes": routes,
        "summary": {
            "routes": len(routes),
            "not_called_by_ui_or_scripts": [f"{r['method']} {r['path']}" for r in routes if not r["called_by_ui_or_scripts"]],
            "no_backend_test_by_path": [f"{r['method']} {r['path']}" for r in routes if not r["backend_tests_by_path"]],
        },
    }
    out = ROOT / "docs" / "quality-audit" / "coverage-model.json"
    out.write_text(json.dumps(model, indent=1), encoding="utf-8")
    print(f"{len(routes)} routes; not called by UI/scripts: {len(model['summary']['not_called_by_ui_or_scripts'])}; "
          f"no backend test by path: {len(model['summary']['no_backend_test_by_path'])}")


if __name__ == "__main__":
    main()
