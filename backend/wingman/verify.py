"""Verification Engine: requirement-level evidence, architecture fitness, bounded mutation testing (mixed into the
Orchestrator). No LLM is used here; every figure comes from a recorded execution or a deterministic analysis."""

from __future__ import annotations

import asyncio
import shutil
import time
from typing import Any

from .models.code import CodeManifest, DeployReport, DriftReport, TestReport
from .models.design import DesignModel
from .models.requirements import RequirementsDoc
from .models.verification import MutationReport
from .store import Project
from .tools import evidence as evidence_tools
from .tools import sandbox
from .tools.codewriter import CodeWriter
from .tools.mutation import apply_site, classify_run, find_sites, mutant_workspace, select_sites, to_mutant
from .tools.testquality import affected_requirements, analyze as analyze_tests, enclosing
from .tools.verification import fitness_checks, requirement_rows

MUTATION_LIMIT = 10
MUTATION_TIMEOUT_S = 60


class VerificationMixin:
    def run_mutation(self, project_id: str, limit: int = MUTATION_LIMIT) -> None:
        self._launch(project_id, "running mutation tests", lambda p: self._run_mutation(p, limit), phase="")

    async def _run_mutation(self, project: Project, limit: int) -> None:
        manifest = self._manifest(project)
        report = project.read("testrun", TestReport)
        code_version = project.meta().versions.get("code", 0)
        if manifest is None:
            self._say(project, "system", "There is no generated code to mutate yet.", kind="notice")
            return
        if report is None or not report.ok or not self._currency(project, report).valid:
            self._say(project, "system", "Mutation testing needs a green test run on the current code: a defect can only "
                      "be 'caught' by tests that pass without it. Run the tests first.", kind="notice")
            return
        status = await sandbox.select_runner(self.settings)
        fp, raw = self._fingerprint(project)
        result = MutationReport(ran_at=time.time(), code_version=code_version, runner=status.runner, limit=limit,
                                fingerprint=fp, raw=raw,
                                timeout_s=MUTATION_TIMEOUT_S)
        if not status.available:
            result.error = status.detail
            project.write("mutation", result, agent="tester", summary="not run: " + status.detail[:120])
            self._publish(project, {"type": "artefact", "artefact": "mutation"})
            self._say(project, "tester", f"Mutation testing could not run: {status.detail}", kind="error")
            return
        writer = CodeWriter(project)
        sources = {f.path: writer.read(f.path) or "" for f in manifest.files
                   if f.kind == "source" and f.path.endswith(".py") and not f.path.endswith(("__init__.py", "main.py"))}
        sites = [s for path, text in sorted(sources.items()) for s in find_sites(path, text)]
        result.candidates = len(sites)
        all_sources = self._sources(project)
        design = project.read("design", DesignModel)
        test_text = "\n".join(t for p, t in all_sources.items() if p.startswith("tests/"))
        selected = select_sites(sites, limit)
        result.sampled, result.complete = len(selected), False
        # Persisted before the first mutant and after every one: a run that is cancelled or dies leaves a partial,
        # clearly incomplete report instead of nothing (or an older report that looks current).
        project.write("mutation", result, agent="tester",
                      summary=f"started: {len(selected)} of {len(sites)} mutation sites sampled")
        try:
            for n, site in enumerate(selected, 1):
                mutant = await self._run_one_mutant(project, status, writer, sources, all_sources, design, test_text, n, site)
                result.mutants.append(mutant)
                project.amend("mutation", result)
                self._publish(project, {"type": "activity", "agent": "tester",
                                        "text": f"Mutant {mutant.id} ({mutant.operator}, {mutant.file}:{mutant.line}): {mutant.outcome}"})
                self._publish(project, {"type": "tool", "agent": "tester", "tool": "mutation",
                                        "path": f"{site.file}:{site.line}", "outcome": mutant.outcome})
        except BaseException as e:   # cancelled or failed mid-run: keep what was measured, say it is partial
            result.interrupted = ("cancelled" if isinstance(e, asyncio.CancelledError)
                                  else f"stopped by an error: {type(e).__name__}: {str(e)[:160]}")
            project.write("mutation", result, agent="tester",
                          summary=f"interrupted after {len(result.mutants)} of {len(selected)} mutants")
            self._publish(project, {"type": "artefact", "artefact": "mutation"})
            raise
        result.complete = True
        project.write("mutation", result, agent="tester", summary=result.headline()[:200])
        self._publish(project, {"type": "artefact", "artefact": "mutation"})
        self._say(project, "tester",
                  f"Mutation testing ({status.runner}): {result.headline()} {len(sites)} mutation sites exist; "
                  f"{len(selected)} were sampled, so this measures a sample, not overall correctness. A survivor is a gap "
                  "in the tests or an equivalent change; see the Verification view.", kind="testrun",
                  payload={"artefact": "mutation"})

    async def _run_one_mutant(self, project: Project, status, writer: CodeWriter, sources: dict[str, str],
                              all_sources: dict[str, str], design, test_text: str, n: int, site):
        """Build, execute and classify one mutant. Every outcome rests on recorded execution evidence."""
        mutated = apply_site(sources[site.file], site)
        mutant = to_mutant(n, site)
        mutant.function = enclosing(sources[site.file], site.line)
        mutant.affects = affected_requirements(design, mutant.function) if design else []
        if mutated is None:
            mutant.outcome, mutant.evidence, mutant.detail = "invalid", "not_built", "The mutation site no longer exists; not executed."
            return mutant
        try:
            compile(mutated, site.file, "exec")
        except SyntaxError as e:  # an invalid mutant says nothing about the tests: excluded from every count but "invalid"
            mutant.outcome, mutant.evidence = "invalid", "not_built"
            mutant.detail = f"The mutated file does not compile ({e.msg}); not executed."
            return mutant
        work = mutant_workspace(writer.root, site, mutated)
        started = time.monotonic()
        try:
            image = (await self._environment_image(project))[0] if status.runner == "docker" else None
            raw = await sandbox.run_tests(status, self.settings, work, timeout=MUTATION_TIMEOUT_S, extra_args=("-x",),
                                          image=image)
        except Exception as e:  # a runner failure is an error, never a kill or a survivor
            mutant.outcome, mutant.evidence = "error", "runner"
            mutant.detail = f"The test run could not be started: {str(e)[:180]}"
            return mutant
        finally:
            shutil.rmtree(work.parent, ignore_errors=True)   # also after a timeout or a cancellation
        mutant.seconds = round(time.monotonic() - started, 2)
        mutant.exit_code = None if raw.timed_out else raw.exit_code
        try:
            cases = sandbox.parse_junit(raw.junit, all_sources) if raw.junit else []
        except Exception as e:     # an unreadable report is a runner problem, not a verdict
            mutant.outcome, mutant.evidence = "error", "report"
            mutant.detail = f"The test report could not be read ({str(e)[:150]}); no valid result."
            return mutant
        mutant.tests_run = sum(c.outcome in ("passed", "failed", "error") for c in cases)
        outcome, evidence, detail, detecting = classify_run(raw.exit_code, raw.timed_out, cases, MUTATION_TIMEOUT_S)
        mutant.outcome, mutant.evidence, mutant.detail = outcome, evidence, detail  # type: ignore[assignment]
        if outcome == "killed":
            mutant.killed_by = [c.id for c in detecting][:5]
            mutant.requirement_ids = sorted({r for c in detecting for r in c.requirement_ids})
        elif outcome == "survived":
            mutant.hint = _survivor_hint(site.file, test_text)
        return mutant

    def classify_mutant(self, project_id: str, mutant_id: str, verdict: str, reason: str) -> MutationReport:
        """The developer's review of a surviving mutant. "equivalent" excludes it from the score (shown separately)."""
        from .orchestrator import BusyError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        report = project.read("mutation", MutationReport)
        mutant = next((m for m in report.mutants if m.id == mutant_id), None) if report else None
        if mutant is None:
            raise KeyError(mutant_id)
        if mutant.outcome != "survived":
            raise ValueError("Only a surviving mutant can be reviewed.")
        mutant.verdict, mutant.verdict_reason = verdict, reason.strip()  # type: ignore[assignment]
        project.write("mutation", report, agent="developer", summary=f"{mutant_id} reviewed as {verdict}: {reason}"[:200])
        self._publish(project, {"type": "artefact", "artefact": "mutation"})
        return report

    def test_quality_of(self, project: Project):
        meta = project.meta()
        manifest = project.read("code", CodeManifest)
        sources = self._sources(project) if manifest else {}
        report = project.read("testrun", TestReport)
        return analyze_tests(project.read("requirements", RequirementsDoc), project.read("design", DesignModel), manifest,
                             sources, report, self._evidence_version(project, report, sources),
                             project.read("mutation", MutationReport))

    def verification_of(self, project: Project) -> dict[str, Any]:
        meta = project.meta()
        code_version = meta.versions.get("code", 0)
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        manifest = project.read("code", CodeManifest)
        report = project.read("testrun", TestReport)
        deploy = project.read("deploy", DeployReport)
        drift = project.read("drift", DriftReport)
        mutation = project.read("mutation", MutationReport)
        sources = self._sources(project) if manifest else {}
        currency = self._currency(project, report, sources=sources)
        mutation_currency = self._currency(project, mutation, "mutation run", sources=sources)
        rows = requirement_rows(requirements, manifest, sources, report, self._evidence_version(project, report, sources))
        fitness = fitness_checks(design, manifest, sources, deploy, drift, code_version)
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        risks = []
        if report is None and manifest is not None:
            risks.append("The tests have never run.")
        elif report is not None and not currency.valid:
            risks.append(currency.reason)
        if counts.get("failing"):
            risks.append(f"{counts['failing']} requirement(s) have failing tests.")
        if counts.get("blocked"):
            risks.append(f"{counts['blocked']} requirement(s) could not be verified: their tests did not run "
                         "(environment or test setup). Resolve the cause in the Tests tab.")
        if counts.get("unverified"):
            risks.append(f"{counts['unverified']} functional requirement(s) have no test.")
        thin = [r["id"] for r in rows if r["thin"]]
        if thin:
            risks.append(f"{len(thin)} requirement(s) have fewer tests than acceptance criteria: {', '.join(thin[:6])}.")
        if mutation is None and manifest is not None:
            risks.append("Mutation testing has not run, so test strength is not measured.")
        elif mutation is not None and not mutation_currency.valid:
            risks.append("The mutation result is from an older code version.")
        elif mutation is not None and mutation.survived:
            risks.append(f"{mutation.survived} injected defect(s) survived the tests.")
        failed_fitness = [c.title for c in fitness if c.status == "failed"]
        if failed_fitness:
            risks.append("Architecture checks failed: " + ", ".join(failed_fitness) + ".")
        return {
            "code_version": code_version,
            "requirements": rows,
            "summary": counts,
            "tests": ({"runner": report.runner, "ok": report.ok, "counts": report.counts, "code_version": report.code_version,
                       "current": currency.valid, "currency": evidence_tools.to_dict(currency), "started_at": report.started_at,
                       "duration": report.duration, "error": report.error} if report else None),
            "fitness": [c.model_dump() for c in fitness],
            "mutation": (mutation.model_dump() | mutation.summary() | {"headline": mutation.headline(),
                                                                        "current": mutation_currency.valid,
                                                                        "currency": evidence_tools.to_dict(mutation_currency)}
                         if mutation else None),
            "structure": ({"differences": len([i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]),
                           "edited_files": drift.edited_files, "scanned_at": drift.scanned_at} if drift else None),
            "deploy": ({"verified": deploy.verified, "code_version": deploy.code_version,
                        "current": deploy.verified and deploy.code_version == code_version} if deploy else None),
            "risks": risks,
            "quality": self.test_quality_of(project).model_dump(),
            "legend": "Structural checks compare names and signatures (AST). Behaviour is only evidenced by tests that ran "
                      "and passed on the current code. A linked test is necessary, not sufficient: see 'thin' and mutation.",
        }


def _survivor_hint(path: str, test_text: str) -> str:
    """Why a mutant may have survived, from what the tests reference (heuristic, stated as such)."""
    module = path.removesuffix(".py").replace("/", ".")
    package, _, leaf = module.rpartition(".")
    if leaf == "__main__":
        reached = f"-m {package}" in test_text or f'"-m", "{package}"' in test_text or f"{package}.__main__" in test_text
        return ("the entry point is exercised, but no test asserts the behaviour changed here" if reached else
                "no test runs the program's entry point, so this code never executes under test")
    referenced = module in test_text or f"from {package} import {leaf}" in test_text
    return ("the module is used by the tests, but no test asserts the behaviour changed here" if referenced else
            "no test imports this module, so the change is probably never executed under test")
