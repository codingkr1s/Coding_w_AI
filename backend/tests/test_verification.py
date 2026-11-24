"""Verification Engine: mutation operators, requirement evidence, architecture fitness, a real bounded mutation run.

Mocked: LLM answers (TaskFlow fixtures). Real: AST mutation, pytest execution of each mutant (local-unsandboxed runner
explicitly enabled), JUnit parsing, requirement markers, fitness checks over the generated sources.
"""

from __future__ import annotations

import pytest

from wingman.models.verification import MutationReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.mutation import apply_site, find_sites, select_sites
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests
from test_workflow import run

SAMPLE = '''
class Service:
    def add(self, title: str, limit: int = 3) -> str:
        if not title:
            raise ValueError("empty")
        if len(title) > limit and title != "x":
            return title[:limit]
        return title
'''


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


def test_mutation_sites_cover_the_operators_and_apply_one_change_each():
    sites = find_sites("svc.py", SAMPLE)
    operators = {s.operator for s in sites}
    assert {"raise -> pass", "comparison", "drop not", "and/or", "return None"} <= operators
    raise_site = next(s for s in sites if s.operator == "raise -> pass")
    mutated = apply_site(SAMPLE, raise_site)
    assert "raise" not in mutated and "pass" in mutated
    compare = [s for s in sites if s.operator == "comparison"]
    second = apply_site(SAMPLE, compare[1])
    assert "title == 'x'" in second and "len(title) > limit" in second       # only the second comparison flipped
    assert apply_site(SAMPLE, raise_site.__class__(**{**raise_site.__dict__, "index": 9})) is None


def test_site_selection_is_bounded_deterministic_and_spread_over_files():
    sites = find_sites("a.py", SAMPLE) + find_sites("b.py", SAMPLE)
    chosen = select_sites(sites, 4)
    assert len(chosen) == 4 and chosen == select_sites(sites, 4)
    assert {s.file for s in chosen} == {"a.py", "b.py"}
    assert chosen[0].operator == "raise -> pass"                           # validation defects first


async def test_requirement_evidence_comes_from_the_latest_run_on_the_current_code(orch):
    project = await project_with_tests(orch)
    data = orch.verification_of(project)
    rows = {r["id"]: r for r in data["requirements"]}
    assert data["tests"]["ok"] and data["tests"]["current"]
    assert rows["REQ-2"]["status"] == "verified" and rows["REQ-2"]["tests"]
    assert all(r["status"] in ("verified", "unverified", "n/a", "not_run") for r in rows.values())

    # A newer version number alone does not invalidate evidence (it is bound to content, tools/evidence.py) ...
    meta = project.meta()
    meta.versions["code"] += 1
    project.save_meta(meta)
    rows = {r["id"]: r for r in orch.verification_of(project)["requirements"]}
    assert rows["REQ-2"]["status"] == "verified"
    # ... but a change to code the tests depend on does: an old run never vouches for changed code.
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text() + "\n\nCHANGED = True\n")
    rows = {r["id"]: r for r in orch.verification_of(project)["requirements"]}
    assert rows["REQ-2"]["status"] == "stale"


async def test_fitness_checks_pass_on_conformant_code_and_catch_a_layer_violation(orch):
    project = await project_with_tests(orch)
    checks = {c["id"]: c for c in orch.verification_of(project)["fitness"]}
    for cid in ("F1", "F2", "F3", "F6", "F7", "F8"):
        assert checks[cid]["status"] == "passed", checks[cid]
    assert checks["F9"]["status"] == "not_run"                             # no deployment validated

    models = app_file(project, "taskflow/models.py")
    models.write_text("from taskflow.services import TaskService\n" + models.read_text())
    checks = {c["id"]: c for c in orch.verification_of(project)["fitness"]}
    assert checks["F6"]["status"] == "failed" and "higher layer" in checks["F6"]["items"][0]


async def test_bounded_mutation_run_catches_injected_defects(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.run_mutation(project.id, 3))
    report = project.read("mutation", MutationReport)
    assert report is not None and len(report.mutants) == 3 and report.candidates >= 3
    assert report.runner in ("docker", "local-unsandboxed")       # Docker when it runs, else the explicit opt-in
    assert report.killed >= 1 and report.score is not None
    assert any(m.operator == "raise -> pass" for m in report.mutants)
    caught = [m for m in report.mutants if m.outcome == "killed"]
    assert all(m.killed_by or m.detail for m in caught)
    # the real code is untouched afterwards
    assert "raise ValueError" in app_file(project, "taskflow/services.py").read_text()


async def test_mutation_refuses_without_a_green_run_on_the_current_code(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text() + "\n\nCHANGED = True\n")      # the green run is for other code
    await run(orch, project, lambda: orch.run_mutation(project.id, 2))
    assert project.read("mutation", MutationReport) is None
    assert "green test run" in project.chat()[-1]["text"]
