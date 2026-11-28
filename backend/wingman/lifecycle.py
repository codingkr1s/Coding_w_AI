"""P4-P7 workflow steps, mixed into the Orchestrator.

Same principles as P1-P3: agents never call each other, they read and write artefacts through the project
store; the developer approves every gate; deterministic tools (AST comparison, guarded writer, sandbox,
trace graph) do everything that must be reliable.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .agents import AgentContext
from .agents.developer import Developer
from .agents.devops import DevOps
from .agents.tester import Tester
from .config import Settings
from .models.code import (
    is_collection_error, RepairValidation,
    CodeFile, CodeManifest, Deviation, DeployReport, Diagnosis, DriftReport, Proposal, SmokeCheck, TestReport,
)
from .models.design import DesignModel
from .models.requirements import RequirementsDoc
from .store import Project
from .tools import repair_validation as repair_tools
from .tools import sandbox
from .tools.codegen import module_map, package_name, plan_layers, sanitize_path
from .tools.codetrace import add_code_to_trace, impact, symbol_snapshot
from .tools.codewriter import CodeWriter, sha
from .tools.deploy import docker_checks, image_tag, probe_image, render_files, static_checks
from .tools import deploy_diagnosis
from .tools.drift import apply_code_to_design, compare_design_code, parse_sources, scan
from .tools.pyast import requirement_markers
from .tools.trace import build_trace
from .tools import evidence as evidence_tools
from .tools import patching
from .tools import failures as failure_tools
from .tools import preflight as preflight_tools
from .tools import smoke as smoke_tools
from .tools import wiring as wiring_tools
from .store.project_store import APP_DIR
from .models.testing import PreflightReport, TestAnalysis

MAX_REPAIR_ATTEMPTS = 3


def _source_hashes(manifest) -> dict[str, str]:
    """Content hashes of the application source files (not tests, deployment files or docs) of a manifest."""
    return {f.path: f.sha256 for f in manifest.files if f.kind == "source"}
ALLOWED_ROOT_FILES = {"requirements.txt", "README.md"}

CONFTEST = '''"""Registers the `requirement` marker and puts the application root on sys.path (written by Wingman)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def pytest_configure(config):
    config.addinivalue_line("markers", "requirement(*ids): the requirement ids this test verifies")
    config.addinivalue_line("markers", "criterion(req_id, n): the n-th acceptance criterion (1-based) this test checks")
'''


def legacy_deploy_report(report: DeployReport) -> DeployReport:
    """Reports written before validation outcomes existed: a recorded docker build means a validation was attempted."""
    if not report.validated and any(c.name == "docker build" and c.status != "unavailable" for c in report.checks):
        report.validated = True
    if report.validated and not report.outcome:
        report.outcome = deploy_diagnosis.outcome_line(report.checks)
    return report


def _coverage_comparison(before: dict[str, str], after: dict[str, str], functional: list[str],
                         kept: list[str]) -> dict[str, Any]:
    """Tests per requirement before and after a suite regeneration (requirement markers), and kept change tests whose
    requirements the new suite covers as well (probable duplicates: shown, never deleted)."""
    def per_requirement(sources: dict[str, str], skip: frozenset[str] = frozenset()) -> dict[str, int]:
        counts: dict[str, int] = {}
        for path, text in sources.items():
            if path.startswith("tests/") and path.endswith(".py") and path not in skip:
                for ids in requirement_markers(text).values():
                    for rid in ids:
                        counts[rid] = counts.get(rid, 0) + 1
        return counts
    old, new = per_requirement(before), per_requirement(after)
    suite = per_requirement(after, frozenset(kept))
    duplicates = []
    for path in kept:
        if re.search(r"(^|/)test_ch_\d+\.py$", path) and path in after:
            ids = {r for v in requirement_markers(after[path]).values() for r in v}
            if ids and all(suite.get(r, 0) for r in ids):
                duplicates.append(path)
    return {
        "per_requirement": {r: {"before": old.get(r, 0), "after": new.get(r, 0)}
                            for r in sorted(set(old) | set(new) | set(functional))},
        "fewer": sorted(r for r in old if new.get(r, 0) < old[r]),
        "lost": sorted(r for r in old if old[r] and not new.get(r, 0)),
        "duplicates": sorted(duplicates),
    }


def _smoke_sentence(smoke: SmokeCheck) -> str:
    if smoke.status == "passed":
        return f"Start check passed ({smoke.command}). "
    if smoke.status == "failed":
        return f"**The application does not start:** {smoke.detail} "
    if smoke.status in ("environment", "inconclusive"):
        return f"Start check inconclusive: {smoke.detail} "
    return f"Start check not run: {smoke.detail} " if smoke.detail else ""


def _text(writer: CodeWriter, path: str) -> str | None:
    try:
        return writer.read(path)
    except UnicodeDecodeError:
        return None  # binary file: not part of the structural analysis



@dataclass
class Candidate:
    """A repair candidate built from a diagnosis (files only; nothing is written)."""

    scope: str = ""
    note: str = ""
    files: dict[str, str] = field(default_factory=dict)
    diffs: dict[str, str] = field(default_factory=dict)
    base: dict[str, str] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

class LifecycleMixin:
    settings: Settings

    # ------------------------------------------------------------------ helpers

    def _sources(self, project: Project) -> dict[str, str]:
        writer = CodeWriter(project)
        return {p: t for p in writer.list_files() if (t := _text(writer, p)) is not None}

    def _manifest(self, project: Project) -> CodeManifest | None:
        return project.read("code", CodeManifest)

    def _fingerprint(self, project: Project, sources: dict[str, str] | None = None) -> tuple[dict[str, str], dict[str, str]]:
        sources = self._sources(project) if sources is None else sources
        manifest = self._manifest(project)
        kinds = {f.path: f.kind for f in manifest.files} if manifest else {}
        fp = evidence_tools.fingerprint(sources, kinds)
        return fp, evidence_tools.raw_hashes(sources)

    def _currency(self, project: Project, evidence: Any, what: str = "test run",
                  sources: dict[str, str] | None = None) -> evidence_tools.Currency:
        """Is this evidence (a TestReport or MutationReport) still valid for the current code? By content, not number."""
        current_version = project.meta().versions.get("code", 0)
        if evidence is None:
            return evidence_tools.Currency(state="none", current_version=current_version, reason=f"No {what} yet.")
        sources = self._sources(project) if sources is None else sources
        manifest = self._manifest(project)
        if evidence.code_version == current_version and not evidence.fingerprint:
            # Recorded before fingerprints, same version: the recorded manifest is what ran; a file edited outside
            # Wingman since then (disk differs from the manifest) makes the run stale.
            if manifest is not None:
                fp, _ = evidence_tools.manifest_fingerprint(manifest)
                disk = {p: "sha:" + h for p, h in evidence_tools.raw_hashes({p: sources[p] for p in fp if p in sources}).items()}
                disk.update({p: "sha:missing" for p in fp if p not in sources})
                return evidence_tools.compare(current_version, current_version, old=fp, new=disk, what=what)
            return evidence_tools.compare(current_version, current_version, old=None, new={}, what=what)
        kinds = {f.path: f.kind for f in manifest.files} if manifest else {}
        new_fp = evidence_tools.fingerprint(sources, kinds)
        deploy_now = {p for p in sources if evidence_tools.is_deploy_file(p, kinds.get(p))}
        if evidence.fingerprint:
            new_raw = evidence_tools.raw_hashes(sources)
            deploy_changed = {p for p in deploy_now | {q for q in evidence.raw if evidence_tools.is_deploy_file(q)}
                              if evidence.raw.get(p) != new_raw.get(p)}
            return evidence_tools.compare(evidence.code_version, current_version, old=evidence.fingerprint, new=new_fp,
                                          old_raw=evidence.raw, new_raw=new_raw, ignored_paths=deploy_changed, what=what)
        # Recorded before fingerprints: compare the recorded manifests (exact content; comment-only edits stay stale).
        old_manifest = project.version("code", evidence.code_version, CodeManifest) if evidence.code_version else None
        if old_manifest is None or manifest is None:
            return evidence_tools.compare(evidence.code_version, current_version, old=None, new={}, what=what)
        old_fp, old_deploy = evidence_tools.manifest_fingerprint(old_manifest)
        cur_fp, cur_deploy = evidence_tools.manifest_fingerprint(manifest)
        disk = evidence_tools.raw_hashes({p: sources[p] for p in cur_fp if p in sources})
        if any(disk.get(p) != h.removeprefix("sha:") for p, h in cur_fp.items()):
            cur_fp = {p: "sha:" + disk.get(p, "missing") for p in cur_fp}   # edited outside Wingman: compare the disk
        old_sha = {f.path: f.sha256 for f in old_manifest.files}
        deploy_changed = {p for p in cur_deploy | old_deploy
                          if old_sha.get(p) != next((f.sha256 for f in manifest.files if f.path == p), None)}
        return evidence_tools.compare(evidence.code_version, current_version, old=old_fp, new=cur_fp,
                                      ignored_paths=deploy_changed, what=what)

    def _evidence_version(self, project: Project, evidence: Any, sources: dict[str, str] | None = None) -> int:
        """The code version to compare evidence with: the current one if the evidence is still valid by content, so
        deterministic tools that compare version numbers treat reused evidence as current."""
        current_version = project.meta().versions.get("code", 0)
        if evidence is None:
            return current_version
        if self._currency(project, evidence, sources=sources).valid:
            return evidence.code_version
        return current_version if current_version != evidence.code_version else evidence.code_version + 1

    def _inputs(self, project: Project) -> tuple[DesignModel, RequirementsDoc]:
        return project.read("design", DesignModel), project.read("requirements", RequirementsDoc)

    def _gate(self, project: Project, phase: str, label: str, override: str | None = None) -> bool:
        """Is `phase` approved? An override needs a reason and is recorded in the change history."""
        if project.meta().phases[phase].status == "approved":
            return True
        if override:
            self._record_change(project, "override", f"Proceeded without an approved {label}: {override}")
            return True
        self._say(project, "system", f"The {label} is not approved yet. Approve it first, or proceed with an explicit "
                  "override reason (recorded in the change history).", kind="notice")
        return False

    def _record_change(self, project: Project, kind: str, summary: str, before: dict | None = None,
                       after: dict | None = None, artefacts: list[str] | None = None) -> None:
        project._append_jsonl("changes.jsonl", {"id": uuid.uuid4().hex[:8], "ts": time.time(), "kind": kind,
                                                "summary": summary, "before": before, "after": after,
                                                "artefacts": artefacts or []})
        self._publish(project, {"type": "artefact", "artefact": "changes"})

    def _snapshot(self, project: Project) -> dict[str, list[str]]:
        design = project.read("design", DesignModel)
        reqs = project.read("requirements", RequirementsDoc)
        return symbol_snapshot(design, self._sources(project), self._manifest(project),
                               [r.id for r in reqs.requirements] if reqs else [])

    def _mark_stale(self, project: Project, phases: list[str], note: str) -> None:
        meta = project.meta()
        for phase in phases:
            if meta.phases[phase].status in ("review", "approved", "failed"):
                self._phase(project, phase, "stale", note)

    def _store_files(self, project: Project, files: dict[str, str], infos: dict[str, dict[str, Any]], *,
                     overwrite: bool, origin: str, manifest: CodeManifest | None) -> tuple[CodeManifest, list[str]]:
        """Write through the guarded writer and update the code manifest. Returns (manifest, rejected/conflict notes)."""
        writer = CodeWriter(project)
        manifest = manifest or CodeManifest()
        recorded = {f.path: f.sha256 for f in manifest.files}
        result = writer.write_many(files, recorded, overwrite=overwrite)
        by_path = {f.path: f for f in manifest.files}
        for path in [*result.written, *result.unchanged]:
            info = infos.get(path, {})
            old = by_path.get(path)
            by_path[path] = CodeFile(
                path=path, kind=info.get("kind", old.kind if old else "source"), layer=info.get("layer", old.layer if old else ""),
                sha256=sha(files[path]), elements=info.get("elements", old.elements if old else []),
                requirement_ids=info.get("requirement_ids", old.requirement_ids if old else []),
                origin=origin, generation=(old.generation + 1) if old and path in result.written else (old.generation if old else 1))
        manifest.files = sorted(by_path.values(), key=lambda f: f.path)
        manifest.conflicts = sorted(set(result.conflicts))
        notes = [f"{p}: {why}" for p, why in result.rejected.items()]
        notes += [f"{p}: edited by hand, not overwritten" for p in result.conflicts]
        return manifest, notes

    def _save_manifest(self, project: Project, manifest: CodeManifest, agent: str, summary: str,
                       implements_design: bool = False) -> int:
        """New code version. `implements_design`: the operation made the code implement the CURRENT design and
        requirements (generation, an applied design/requirement/reconciliation change, "keep the code"). Only then do
        the design and requirements versions the code is built from move forward; a test fix, a deployment repair or
        new test files leave that provenance unchanged (otherwise code that does not implement a newer design would
        count as current, and the requirements baseline for test planning would be lost)."""
        meta = project.meta()
        if implements_design or not manifest.design_version:
            manifest.design_version = meta.versions.get("design", 0)
            manifest.requirements_version = meta.versions.get("requirements", 0)
        previous = self._manifest(project)
        previous_version = meta.versions.get("code", 0)
        approval_follows = (previous is not None and meta.phases["code"].status == "approved"
                            and meta.approved_versions.get("code", 0) == previous_version and not implements_design
                            and _source_hashes(previous) == _source_hashes(manifest))
        version = project.write("code", manifest, agent=agent, summary=summary)
        if approval_follows:
            # Only tests, deployment files or requirements.txt changed: the approved application code is the same, so
            # the approval refers to the new version (otherwise every test or deploy file would "unapprove" the code).
            meta = project.meta()
            meta.approved_versions["code"] = version
            project.save_meta(meta)
        self._publish(project, {"type": "artefact", "artefact": "code", "version": version, "agent": agent})
        # Every code version gets a drift result of its own (deterministic, cheap): Maintenance never shows a scan of
        # an older version as current.
        self._scan_drift(project, quiet=True)
        return version

    # ------------------------------------------------------------------ P4: code generation

    def _repaired_files(self, project: Project, manifest: CodeManifest | None) -> list[str]:
        """Files whose current content is an accepted repair (written by the Tester's diagnosis or a bug fix, approved by
        the developer) and is still on disk unchanged. A regeneration from the design would silently undo it."""
        if manifest is None:
            return []
        disk = CodeWriter(project).disk_hashes()
        return sorted(f.path for f in manifest.files if f.origin == "tester" and f.kind in ("source", "config")
                      and disk.get(f.path) == f.sha256)

    def regeneration_preview(self, project: Project) -> dict[str, Any]:
        """What a full regeneration of the code would do, before any AI call (deterministic; shown in the confirmation)."""
        design = project.read("design", DesignModel)
        manifest = self._manifest(project)
        meta = project.meta()
        if design is None:
            return {"available": False, "reason": "There is no design yet."}
        plans = plan_layers(design)
        disk = CodeWriter(project).disk_hashes()
        repaired = set(self._repaired_files(project, manifest))
        files = []
        for f in (manifest.files if manifest else []):
            if f.kind not in ("source", "config", "doc"):
                continue
            edited = disk.get(f.path) not in (None, f.sha256)
            files.append({"path": f.path, "origin": f.origin, "generation": f.generation, "kind": f.kind,
                          "fate": "hand_edited" if edited else "repaired" if f.path in repaired else "regenerated"})
        tests = [f.path for f in (manifest.files if manifest else []) if f.kind == "test" and not f.path.endswith("__init__.py")]
        pending = self.pending_code_update(project)
        return {
            "available": True,
            "design_version": meta.versions.get("design", 0),
            "approved_design_version": meta.approved_versions.get("design", 0),
            "code_design_version": manifest.design_version if manifest else 0,
            "code_version": meta.versions.get("code", 0),
            "layers": [p.path for p in plans],
            # one call per layer and one for the entry point; up to one repair call per layer that does not match the
            # design and one for inconsistent wiring (each call can be retried on a malformed answer)
            "model_calls": {"min": len(plans) + 1, "max": 2 * len(plans) + 2},
            "files": files,
            "repaired": sorted(repaired),
            "hand_edited": sorted(f["path"] for f in files if f["fate"] == "hand_edited"),
            "tests": tests,
            "deploy": project.read("deploy", DeployReport) is not None,
            "pending_change": pending,
        }

    async def _generate_code(self, project: Project, overwrite: bool = False, override: str | None = None,
                             replace_repaired: bool = False) -> None:
        if not self._gate(project, "design", "design", override):
            return
        meta = project.meta()
        if meta.phases["design"].status == "stale":
            self._say(project, "system", "The design is stale; carry the requirement changes into it first.", kind="notice")
            return
        design, requirements = self._inputs(project)
        previous = self._manifest(project)
        protected = [] if replace_repaired else self._repaired_files(project, previous)
        self._phase(project, "code", "active", "The Developer is implementing the design")
        dev = Developer(self._context(project))
        pkg = package_name(design)
        plans = plan_layers(design)
        designed = {c.name for c in design.classes}
        files: dict[str, str] = {}
        infos: dict[str, dict[str, Any]] = {}
        deviations: list[Deviation] = []
        problems: list[str] = []

        def collect(output, layer: str, plan_classes: list[str]) -> None:
            deviations.extend(output.deviations)
            for f in output.files:
                path = sanitize_path(f.path, pkg)
                if path is None or not (path.startswith(f"{pkg}/") or path in ALLOWED_ROOT_FILES):
                    problems.append(f"{f.path}: path outside the application package, ignored")
                    continue
                files[path] = f.content
                infos[path] = {"kind": "doc" if path.endswith(".md") else "config" if path.endswith(".txt") else "source",
                               "layer": layer, "elements": _implemented_elements(path, f.content, designed)}

        for plan in plans:
            collect(await dev.write_layer(design, requirements, plan), plan.layer, plan.classes)
            self._publish(project, {"type": "activity", "agent": "engineer", "text": f"Wrote {plan.path}"})
        files.setdefault(f"{pkg}/__init__.py", f'"""{design.system_name} (generated by Wingman)."""\n')
        infos.setdefault(f"{pkg}/__init__.py", {"kind": "source", "layer": "package", "elements": []})

        # Conformance: the code must match the design. One repair round, then the remainder is recorded.
        findings = self._conformance(design, files)
        errors = [f for f in findings if f.severity == "error"]
        if errors:
            by_path: dict[str, list] = {}
            for item in errors:
                by_path.setdefault(item.path or module_map(design).get(item.element.split(".")[0].removeprefix("class:"), ""),
                                   []).append(item)
            for path, items in by_path.items():
                if path in files:
                    fix = await dev.revise(design, requirements, {path: files[path]},
                                           "The code does not match the design:\n" + "\n".join(f"- {i.detail}" for i in items),
                                           [c.name for c in design.classes])
                    collect(fix, infos[path]["layer"], [])
            findings = self._conformance(design, files)

        # The entry point is written against what the layers really contain (constructors, public functions), not only
        # the design skeleton, which does not say how a class is constructed.
        writer = CodeWriter(project)
        kept = {p: writer.read(p) or "" for p in protected}
        layer_sources = {p: t for p, t in {**files, **kept}.items() if p.endswith(".py")}
        notes_text = "\n".join(f"- {d.element}: {d.message}" for d in deviations if d.severity == "info")[:4000]
        entry = await dev.write_entrypoint(design, requirements, plans, wiring_tools.interface_summary(layer_sources),
                                           notes_text)
        collect(entry, "entrypoint", [])

        # Accepted repairs stay as they are (they are not in the design, so a regeneration would undo them silently).
        preserved = [p for p in protected if p in files and files[p] != kept[p]]
        for path in preserved:
            del files[path]
        final = {**files, **{p: kept[p] for p in preserved}}

        # Do the modules fit together? Calls checked against the generated signatures; one targeted repair round for
        # the generated files, then whatever remains blocks approval (it would crash at the first start).
        wiring = wiring_tools.check_calls({p: t for p, t in final.items() if p.endswith(".py")})
        fixable = sorted({i.path for i in wiring if i.path in files})
        for path in fixable:
            items = [i for i in wiring if i.path == path]
            fix = await dev.revise(design, requirements, {path: files[path]},
                                   "The calls below do not fit the code that was actually generated. Change the calls (not "
                                   "the other modules) so they match these signatures exactly:\n"
                                   + "\n".join(f"- {i.detail}" for i in items)
                                   + "\n\nGenerated interfaces:\n" + wiring_tools.interface_summary(
                                       {p: t for p, t in final.items() if p.endswith(".py")}, limit=6000),
                                   [c.name for c in design.classes])
            collect(fix, infos.get(path, {}).get("layer", "entrypoint"), [])
            for kept_path in preserved:           # a repair answer never replaces a protected file
                files.pop(kept_path, None)
            final = {**files, **{p: kept[p] for p in preserved}}
        if fixable:
            wiring = wiring_tools.check_calls({p: t for p, t in final.items() if p.endswith(".py")})
        for issue in wiring:
            kept_note = (" The calling file was kept because it holds an accepted repair; regenerate it on purpose "
                         "(replace repaired files) or fix the call." if issue.path in preserved else "")
            deviations.append(Deviation(element=f"wiring:{issue.path}:{issue.line}", severity="error",
                                        message="The modules do not fit together: " + issue.detail + kept_note))

        for item in self._conformance(design, final):
            deviations.append(Deviation(element=item.element, severity=item.severity, message=item.detail))
        deviations.extend(Deviation(element="files", severity="warning", message=p) for p in problems)
        # One manifest for tests and deployment: every third-party import must be declared in requirements.txt (the
        # project test environment and the deployment image both install exactly that file).
        static = preflight_tools.analyse(final, list(final), final.get("requirements.txt", ""), None)
        for issue in static.issues:
            if issue.kind in ("not_declared", "unresolved", "invalid_requirement"):
                deviations.append(Deviation(element="dependencies", severity="warning", message=issue.detail))

        manifest = self._manifest(project)
        manifest, notes = self._store_files(project, files, infos, overwrite=overwrite, origin="developer", manifest=manifest)
        sources = {p: final[p] for p in final if p.endswith(".py")}
        extras = [i.element for i in compare_design_code(design, parse_sources(sources)) if i.kind.startswith("extra_")]
        manifest.known_extras = sorted(set(extras))
        manifest.module_map = module_map(design)
        manifest.entrypoint = f"{pkg}.main:app" if f"{pkg}/main.py" in final else f"{pkg}"
        manifest.deviations = deviations
        manifest.preserved = preserved
        version = self._save_manifest(project, manifest, "engineer", f"Generated {len(files)} files from design v{meta.versions['design']}",
                                     implements_design=True)
        smoke = await self._smoke(project)
        if smoke.status == "failed":
            manifest = self._manifest(project)
            manifest.deviations.append(Deviation(element="smoke", severity="error", message=smoke.detail))
            project.amend("code", manifest)
        meta = project.meta()
        meta.basis["code"] = meta.versions.get("design", 0)
        project.save_meta(meta)
        self._mark_stale(project, ["tests", "deploy"], "The code was regenerated")
        manifest = self._manifest(project)
        errs = sum(d.severity == "error" for d in manifest.deviations)
        self._phase(project, "code", "review", f"{len(manifest.files)} files, {errs} unresolved design deviations")
        self._say(project, "engineer",
                  f"I generated **{len(files)} files** from design v{meta.versions['design']} "
                  f"({len(plans)} layers). Deviations from the design: **{len(manifest.deviations)}** ({errs} blocking). "
                  + (f"Not overwritten (edited by hand): {', '.join(manifest.conflicts)}. " if manifest.conflicts else "")
                  + (f"Kept because they hold an accepted repair: {', '.join(preserved)}. " if preserved else "")
                  + _smoke_sentence(smoke)
                  + "Review the code in the **Code** tab and approve it to continue with the tests.",
                  kind="artefact", payload={"artefact": "code", "version": version, "notes": notes, "preserved": preserved,
                                            "smoke": smoke.model_dump()})
        self._scan_drift(project, quiet=True)
        self._close_continuations(project, f"code v{version} was regenerated from design v{meta.versions['design']}")

    async def _smoke(self, project: Project) -> SmokeCheck:
        """Start the application once in the sandbox (tools/smoke.py) and record the result on the code manifest."""
        manifest = self._manifest(project)
        if manifest is None:
            return SmokeCheck()
        writer = CodeWriter(project)
        files = writer.list_files()
        image = None
        status = await sandbox.select_runner(self.settings)
        if status.runner == "docker":
            image, _ = await self._environment_image(project)
        result = await smoke_tools.run(self.settings, project.dir / APP_DIR, manifest.entrypoint, files,
                                       preflight_tools.local_roots(files), project.meta().versions.get("code", 0), image)
        manifest = self._manifest(project)
        manifest.smoke = result
        project.amend("code", manifest)
        self._publish(project, {"type": "tool", "tool": "smoke", "status": result.status, "detail": result.detail[:300]})
        return result

    def _entry_note(self, design: DesignModel, manifest: CodeManifest, sources: dict[str, str]) -> str:
        """How the application is started and what it reads from the environment (deterministic, from the code)."""
        from .tools.testquality import entry_facts
        facts = entry_facts(design, manifest, sources)
        app = {p: t for p, t in sources.items() if p.endswith(".py") and not p.startswith("tests/")}
        interface = wiring_tools.interface_summary(app, limit=8000) if app else ""
        return (f"Interface: {facts.interface}. Entry point: {manifest.entrypoint or '(none recorded)'}. "
                f"Start it like a user: {facts.run_command}. "
                + (f"Environment variables it reads: {', '.join(facts.env_vars)}." if facts.env_vars else
                   "It reads no environment variables.")
                + ("\n\nThe generated public interface (constructors and public functions/methods exactly as they "
                   "exist in the code; construct objects and call functions with exactly these parameters):\n"
                   + interface if interface else ""))

    def _conformance(self, design: DesignModel, files: dict[str, str]):
        return compare_design_code(design, parse_sources({p: t for p, t in files.items() if p.endswith(".py")}))

    def _approve_code(self, project: Project, override: str | None) -> None:
        manifest = self._manifest(project)
        if manifest is None:
            self._say(project, "system", "There is no code to approve yet.", kind="notice")
            return
        meta = project.meta()
        approved_design = meta.approved_versions.get("design", 0)
        behind = (meta.phases["design"].status != "approved" or meta.phases["code"].status == "stale"
                  or (manifest.design_version and approved_design and manifest.design_version != approved_design))
        if behind and not override:
            # Approving code that does not implement the approved design would let tests and deployment build on it.
            self._say(project, "system", "The code cannot be approved yet: "
                      + ("the design is not approved (it changed or was never approved). Approve the design first."
                         if meta.phases["design"].status != "approved" else
                         f"it was built from design v{manifest.design_version}, the approved design is v{approved_design}. "
                         "Update the code first (Code tab or Change Studio)."
                         if manifest.design_version != approved_design else
                         "it is marked out of date (" + (meta.phases["code"].note or "stale") + "). Re-run the drift scan "
                         "or update the code first.")
                      + " Or approve with an explicit override reason (recorded).", kind="notice")
            return
        if behind:
            self._record_change(project, "override", f"Approved code that does not implement the approved design: {override}")
        blocking = [d for d in manifest.deviations if d.severity == "error"]
        if blocking and not override:
            self._say(project, "system", f"{len(blocking)} blocking deviation(s) from the design are unresolved "
                      "(see the Code tab). Fix them, or approve with an explicit override reason.", kind="notice",
                      payload={"deviations": [d.model_dump() for d in blocking]})
            return
        if blocking:
            self._record_change(project, "override", f"Approved code with {len(blocking)} blocking deviations: {override}")
        meta = project.meta()
        meta.approved_versions["code"] = meta.versions.get("code", 0)
        project.save_meta(meta)
        self._phase(project, "code", "approved", f"Version {meta.versions['code']} approved")
        if meta.phases["tests"].status == "locked":  # never reset a phase that already has results
            self._phase(project, "tests", "active", "Ready to generate tests")
        self._say(project, "system", f"Code v{meta.versions['code']} approved. The Tester can derive tests now.", kind="approval")

    def save_code_file(self, project_id: str, path: str, content: str) -> None:
        """A direct edit by the developer: written without updating the recorded hash, so it shows up as drift."""
        if self.is_busy(project_id):
            from .orchestrator import BusyError
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        writer = CodeWriter(project)
        target = writer.resolve(path)
        if not target.exists():
            raise FileNotFoundError(path)
        target.write_text(content, encoding="utf-8")
        self._say(project, "developer", f"Edited `{path}` directly.", kind="edit", payload={"artefact": "code", "path": path})
        manifest = self._manifest(project)
        kind = next((f.kind for f in manifest.files if f.path == path), None) if manifest else None
        if evidence_tools.is_deploy_file(path, kind):
            self._mark_stale(project, ["deploy"], f"{path} was edited; validate the deployment again")
        else:
            self._mark_stale(project, ["tests", "deploy"], "Code was edited by hand")
        if project.meta().phases["code"].status == "approved":
            self._phase(project, "code", "review", "Edited after approval; reconcile or approve again")
        self._scan_drift(project)

    # ------------------------------------------------------------------ P5: tests

    async def _generate_tests(self, project: Project, overwrite: bool = False, override: str | None = None) -> None:
        if not self._gate(project, "code", "code", override):
            return
        design, requirements = self._inputs(project)
        manifest = self._manifest(project)
        self._phase(project, "tests", "active", "The Tester is writing tests")
        tester = Tester(self._context(project))
        entry = self._entry_note(design, manifest, self._sources(project))
        suite = await tester.write_tests(design, requirements, entry)
        functional = [r.id for r in requirements.requirements if r.type == "functional"]

        def covered(s) -> set[str]:
            return {r for f in s.files for ids in requirement_markers(f.content).values() for r in ids}

        missing = [r for r in functional if r not in covered(suite)]
        if missing:
            retry = await tester.write_tests(design, requirements, entry, missing)
            if len(covered(retry)) >= len(covered(suite)):
                suite = retry
        # Do the tests call the application that exists? Imports and constructor/function calls are checked against
        # the generated code (static, no run). A test that guessed a signature would report an application "failure"
        # that is really its own mistake. One targeted regeneration; it is kept only if it is better and covers as much.
        app_sources = {p: t for p, t in self._sources(project).items() if p.endswith(".py") and not p.startswith("tests/")}

        def api_issues(s) -> list[str]:
            return [i.detail for i in wiring_tools.check_test_calls(
                {**app_sources, **{sanitize_path(f.path, "") or f.path: f.content for f in s.files}})]

        issues = api_issues(suite)
        if issues:
            self._publish(project, {"type": "activity", "agent": "tester",
                                    "text": f"{len(issues)} test call(s) do not match the generated code; rewriting"})
            retry = await tester.write_tests(design, requirements, entry, fix=issues)
            if len(api_issues(retry)) < len(issues) and len(covered(retry)) >= len(covered(suite)):
                suite = retry
            left = api_issues(suite)
            if left:
                suite.notes = (suite.notes + " " if suite.notes else "") + (
                    "Calls that do not match the generated code (checked statically): " + "; ".join(left[:6]))
                self._say(project, "tester", f"{len(left)} test call(s) still do not match the generated code; their "
                          "failures are test mistakes, not application defects: " + "; ".join(left[:4]),
                          kind="notice")
        files, infos = {}, {}
        for f in suite.files:
            path = sanitize_path(f.path, "")
            if path and path.startswith("tests/") and path.endswith(".py") and not path.endswith("conftest.py"):
                files[path] = f.content
                infos[path] = {"kind": "test", "layer": "tests", "elements": [],
                               "requirement_ids": sorted({r for ids in requirement_markers(f.content).values() for r in ids})}
        files["tests/conftest.py"] = CONFTEST
        infos["tests/conftest.py"] = {"kind": "test", "layer": "tests", "elements": [], "requirement_ids": []}
        for pkg_dir in sorted({"tests", *("/".join(p.split("/")[:-1]) for p in files if "/" in p)}):
            files.setdefault(f"{pkg_dir}/__init__.py", "")
            infos.setdefault(f"{pkg_dir}/__init__.py", {"kind": "test", "layer": "tests", "elements": [], "requirement_ids": []})

        # Replacement semantics: the new suite replaces the previous GENERATED suite. Generated files it no longer
        # contains are retired (moved out of the test folder, restorable), so two suites never run side by side.
        # Hand-edited files and tests added by tracked changes stay; nothing the developer wrote is deleted.
        before_sources = self._sources(project)
        fate = self._test_fates(project, manifest)
        retired = [p for p, f in fate.items() if f == "generated" and p not in files]
        kept = sorted(p for p, f in fate.items() if f in ("hand_edited", "change_test"))
        code_version = project.meta().versions.get("code", 0)
        writer = CodeWriter(project)
        for path in retired:
            content = writer.read(path)
            if content is not None:
                project.write_file(f"maintenance/retired-tests/code-v{code_version}/{path}", content)
                project.remove_file(writer.project_relative(path))
                target = writer.resolve(path)
                if target.exists():
                    target.unlink()
        if retired and manifest is not None:
            manifest.files = [f for f in manifest.files if f.path not in retired]
        replaced = sorted(p for p in files if fate.get(p) == "generated" and not p.endswith("__init__.py")
                          and p != "tests/conftest.py")
        added = sorted(p for p in files if p not in fate and not p.endswith("__init__.py") and p != "tests/conftest.py")
        manifest, notes = self._store_files(project, files, infos, overwrite=overwrite, origin="tester", manifest=manifest)
        after_sources = self._sources(project)
        comparison = _coverage_comparison(before_sources, after_sources, functional, kept)
        still_missing = [r for r in functional if r not in {x for i in infos.values() for x in i["requirement_ids"]}]
        self._save_manifest(project, manifest, "tester", f"Generated {len(files)} test files")
        meta = project.meta()
        meta.basis["tests"] = meta.versions.get("code", 0)
        meta.repair_attempts = 0
        project.save_meta(meta)
        self._phase(project, "tests", "review", f"{len(files)} files written; not run yet")
        summary = {"added": added, "replaced": replaced, "retained": kept, "retired": retired,
                   "retired_to": f"maintenance/retired-tests/code-v{code_version}" if retired else "", **comparison}
        tester.say(f"I wrote **{len(files)} test files** from the acceptance criteria"
                   + (f"; no test for: {', '.join(still_missing)}" if still_missing else "; every functional requirement has a test")
                   + (f". Not overwritten: {', '.join(manifest.conflicts)}" if manifest.conflicts else "")
                   + f". Replaced {len(replaced)}, added {len(added)}"
                   + (f", retired {len(retired)} earlier generated file(s) (kept in {summary['retired_to']})" if retired else "")
                   + (f", kept {len(kept)} ({', '.join(kept[:4])})" if kept else "")
                   + (f". Probable duplicates of the new suite (kept, review them): {', '.join(comparison['duplicates'])}"
                      if comparison["duplicates"] else "")
                   + (f". Fewer tests than before for: {', '.join(comparison['fewer'])}" if comparison["fewer"] else "")
                   + ". Run them in the **Tests** tab.", kind="artefact",
                   payload={"artefact": "tests", "notes": notes + [suite.notes], "regeneration": summary})

    def _test_fates(self, project: Project, manifest: CodeManifest | None) -> dict[str, str]:
        """Every recorded test file: generated (by a full suite) | hand_edited | change_test (written by a tracked
        change for specific requirements or gaps). conftest and package markers are infrastructure."""
        if manifest is None:
            return {}
        disk = CodeWriter(project).disk_hashes()
        fates: dict[str, str] = {}
        for f in manifest.files:
            if f.kind != "test" or f.path.endswith("__init__.py") or f.path == "tests/conftest.py":
                continue
            if f.path not in disk:
                continue
            if disk[f.path] != f.sha256 or f.origin == "developer-edit":
                fates[f.path] = "hand_edited"
            elif re.search(r"(^|/)test_ch_\d+\.py$", f.path) or f.path in manifest.change_tests:
                fates[f.path] = "change_test"
            else:
                fates[f.path] = "generated"
        return fates

    def test_regeneration_preview(self, project: Project) -> dict[str, Any]:
        """What 'Regenerate tests' would do with the current files (deterministic; shown before the AI call)."""
        manifest = self._manifest(project)
        fates = self._test_fates(project, manifest)
        report = project.read("testrun", TestReport)
        failing = [c.id for c in (report.cases if report else []) if c.outcome in ("failed", "error")]
        return {
            "files": [{"path": p, "fate": f} for p, f in sorted(fates.items())],
            "generated": sorted(p for p, f in fates.items() if f == "generated"),
            "kept": sorted(p for p, f in fates.items() if f != "generated"),
            "last_run_failing": len(failing),
            "last_run_total": len(report.cases) if report else 0,
        }

    async def sandbox_status(self) -> dict[str, Any]:
        status = await sandbox.select_runner(self.settings)
        return {"runner": status.runner, "available": status.available, "detail": status.detail}

    # ------------------------------------------------------------------ preflight and test environment

    def _requirements_text(self, project: Project) -> str:
        return CodeWriter(project).read("requirements.txt") or ""

    async def _environment_image(self, project: Project) -> tuple[str, str]:
        """(image, "project" | "base"): the project environment when it has been prepared for the declared
        requirements, else the base sandbox image."""
        declared, _ = preflight_tools.parse_requirements(self._requirements_text(project))
        tag = preflight_tools.environment_tag(self.settings.sandbox_image, declared)
        if declared and await sandbox.image_exists(tag):
            return tag, "project"
        return self.settings.sandbox_image, "base"

    async def _preflight(self, project: Project, status: "sandbox.RunnerStatus | None" = None) -> PreflightReport:
        """Imports vs declared dependencies vs what the test environment really provides (deterministic)."""
        status = status or await sandbox.select_runner(self.settings)
        image, environment = await self._environment_image(project) if status.runner == "docker" else ("local", "base")
        cache = self.__dict__.setdefault("_probes", {})
        probe = None
        if status.runner == "docker":
            probe = cache.get(image) or await sandbox.probe_image(image)
        elif status.runner == "local-unsandboxed":
            probe = cache.get("local") or await sandbox.probe_local()
        if probe is not None:
            cache[image] = probe
        writer = CodeWriter(project)
        files = writer.list_files()
        manifest = self._manifest(project)
        report = preflight_tools.analyse(self._sources(project), files, self._requirements_text(project), probe,
                                         image=image, environment=environment,
                                         entrypoint=manifest.entrypoint if manifest and ":" in manifest.entrypoint else "")
        project.write("preflight", report, agent="system", summary="ok" if report.ok else
                      f"{len(report.blocking)} blocking: " + ", ".join(i.module or i.distribution for i in report.blocking))
        self._publish(project, {"type": "artefact", "artefact": "preflight"})
        self._publish(project, {"type": "tool", "tool": "preflight", "status": "ok" if report.ok else "failed",
                                "detail": f"{len(report.blocking)} blocking issue(s)"})
        return report

    def test_analysis(self, project: Project) -> TestAnalysis | None:
        report = project.read("testrun", TestReport)
        if report is None:
            return None
        requirements = project.read("requirements", RequirementsDoc)
        sources = self._sources(project)
        currency = self._currency(project, report, sources=sources)
        analysis = failure_tools.analyse(report, list(sources), project.read("preflight", PreflightReport),
                                         self._evidence_version(project, report, sources),
                                         [r.id for r in requirements.requirements] if requirements else [],
                                         previous=self._previous_collected(project) if any(
                                             is_collection_error(c) for c in report.cases) else None)
        analysis.currency = evidence_tools.to_dict(currency)
        return analysis

    def _previous_collected(self, project: Project, limit: int = 30) -> tuple[int, int] | None:
        """(tests collected, version) of the latest earlier test run that collected tests (history, not current)."""
        latest = project.meta().versions.get("testrun", 0)
        for version in range(latest - 1, max(0, latest - 1 - limit), -1):
            old = project.version("testrun", version, TestReport)
            if old is not None:
                collected = [c for c in old.cases if not is_collection_error(c)]
                if collected:
                    return len(collected), version
        return None

    def run_preflight(self, project_id: str) -> None:
        self._launch(project_id, "checking the test environment", self._preflight_job, phase="")

    async def _preflight_job(self, project: Project) -> None:
        report = await self._preflight(project)
        self._say(project, "system", "Preflight: the test environment can run the application." if report.ok else
                  "Preflight: " + "; ".join(i.detail for i in report.blocking[:3]), kind="notice")

    def prepare_environment(self, project_id: str) -> None:
        self._launch(project_id, "preparing the test environment", self._prepare_environment, phase="tests")

    async def _prepare_environment(self, project: Project) -> None:
        """Build the project test environment with exactly the validated declared requirements (no AI, no file change)."""
        status = await sandbox.select_runner(self.settings)
        if status.runner != "docker":
            self._say(project, "system", "A project test environment needs Docker: " + status.detail, kind="error")
            return
        declared, refused = preflight_tools.parse_requirements(self._requirements_text(project))
        if not declared:
            self._say(project, "system", "requirements.txt declares nothing Wingman can install.", kind="notice")
            return
        tag = preflight_tools.environment_tag(self.settings.sandbox_image, declared)
        self._publish(project, {"type": "activity", "agent": "devops", "text": f"Building the test environment ({', '.join(declared)})"})
        ok, log = await sandbox.build_environment(self.settings.sandbox_image, tag, declared)
        self._publish(project, {"type": "tool", "tool": "docker build", "status": "ok" if ok else "failed", "detail": tag})
        if not ok:
            self._record_change(project, "environment", f"Test environment build failed ({tag})")
            self._say(project, "system", "The test environment could not be built; nothing changed. Build output:\n```\n"
                      + log[-1500:] + "\n```", kind="error", payload={"environment": tag})
            return
        self._record_change(project, "environment", f"Prepared the test environment {tag}: {', '.join(declared)}",
                            artefacts=["requirements.txt"])
        report = await self._preflight(project, status)
        self._say(project, "system", f"Prepared the test environment with {', '.join(declared)}"
                  + (f" (not installed: {', '.join(l for l, _ in refused)})" if refused else "") + ". "
                  + ("Preflight passes now; run the tests to see what they say about the behaviour."
                     if report.ok else "Preflight still reports: " + "; ".join(i.detail for i in report.blocking[:3])),
                  kind="notice", payload={"environment": tag})

    def declare_dependency(self, project_id: str, distribution: str, code_version: int) -> None:
        """Add a dependency the preflight identified (import -> installed distribution) to requirements.txt."""
        project = self.store.get(project_id)
        report = project.read("preflight", PreflightReport)
        issue = next((i for i in (report.issues if report else []) if i.kind == "not_declared" and i.distribution == distribution), None)
        if issue is None:
            raise KeyError(f"No preflight finding proposes declaring '{distribution}'.")
        if project.meta().versions.get("code", 0) != code_version:
            raise ValueError("The code changed since this proposal was made; run the preflight again.")
        self._launch(project_id, f"declaring {distribution}", lambda p: self._declare_dependency(p, distribution))

    async def _declare_dependency(self, project: Project, distribution: str) -> None:
        text = self._requirements_text(project)
        declared, _ = preflight_tools.parse_requirements(text)
        if distribution in preflight_tools.declared_names(declared):
            self._say(project, "system", f"{distribution} is already declared.", kind="notice")
            return
        new = text + ("" if not text or text.endswith("\n") else "\n") + distribution + "\n"
        manifest = self._manifest(project)
        existing = {f.path: f for f in manifest.files} if manifest else {}
        info = existing.get("requirements.txt")
        infos = {"requirements.txt": {"kind": info.kind if info else "config", "layer": info.layer if info else "entrypoint",
                                      "elements": [], "requirement_ids": []}}
        manifest, notes = self._store_files(project, {"requirements.txt": new}, infos, overwrite=True,
                                            origin="maintainer", manifest=manifest)
        version = self._save_manifest(project, manifest, "maintainer", f"Declared the dependency {distribution}")
        self._record_change(project, "dependency", f"Declared {distribution} in requirements.txt", artefacts=["requirements.txt"])
        self._mark_stale(project, ["tests", "deploy"], f"requirements.txt changed (code v{version})")
        await self._preflight(project)
        self._say(project, "system", f"Declared **{distribution}** in requirements.txt (code v{version}). Prepare the test "
                  "environment so it is installed, then run the tests.", kind="notice")

    async def _run_tests(self, project: Project, force: bool = False) -> TestReport:
        design, requirements = self._inputs(project)
        manifest = self._manifest(project)
        meta = project.meta()
        status = await sandbox.select_runner(self.settings)
        fp, raw = self._fingerprint(project)
        report = TestReport(runner=status.runner, started_at=time.time(), code_version=meta.versions.get("code", 0),
                            attempt=meta.repair_attempts + 1, fingerprint=fp, raw=raw)
        if not status.available or manifest is None:
            report.error = status.detail if not status.available else "There is no generated code to test."
            self._save_report(project, report, requirements)
            self._phase(project, "tests", "blocked", "No sandbox available" if not status.available else "No code")
            self._say(project, "tester", f"I cannot run the tests: {report.error}", kind="error")
            return report
        preflight = await self._preflight(project, status)
        if preflight.blocking and not force:
            # Running would only reproduce the same import errors in every test: say what is missing instead.
            report.error = "Tests not run: the test environment cannot run the application. " + "; ".join(
                i.detail for i in preflight.blocking[:4])
            self._phase(project, "tests", "blocked", "Preflight: " + ", ".join(
                i.module or i.distribution for i in preflight.blocking[:4]) + " unavailable")
            self._say(project, "tester", report.error + " Prepare the test environment in the **Tests** tab (no AI call).",
                      kind="notice", payload={"artefact": "preflight"})
            return report
        image = preflight.image if status.runner == "docker" else None
        report.image = image or preflight.image or ""
        self._publish(project, {"type": "activity", "agent": "tester", "text": f"Running tests ({status.runner}"
                                + (", project environment" if preflight.environment == "project" else "") + ")"})
        sources = self._sources(project)
        try:
            raw = await sandbox.run_tests(status, self.settings, CodeWriter(project).root, image=image)
        except Exception as e:  # sandbox failure must never look like a pass
            report.error = f"The test run failed to start: {e}"
            self._save_report(project, report, requirements)
            self._phase(project, "tests", "failed", "Test run did not start")
            return report
        report.duration = round(raw.duration, 2)
        report.output_tail = raw.output[-4000:]
        if raw.timed_out:
            report.error = f"Timed out after {sandbox.TEST_TIMEOUT_S}s (killed)."
        try:
            report.cases = sandbox.parse_junit(raw.junit, sources)
        except Exception as e:
            report.error = report.error or f"Could not read the test report: {e}"
        if raw.timed_out and not report.cases:
            # No junit report when the run is killed: the runner's progress log still has the finished tests and the
            # test that was running. The run stays failed (report.error is set); tests that never started have no result.
            report.cases = sandbox.cases_from_progress(raw, sources)
            running = [c.id for c in report.cases if sandbox.RUN_TIMEOUT_MARK in c.message]
            if running:
                report.error += f" Still running when it was killed: {', '.join(running)}."
        if not report.cases and not report.error:
            report.error = sandbox.explain_exit(raw.exit_code, raw.timed_out) or                 "No tests were collected (collection error or no tests). See the output."
        counts = report.counts
        if report.cases and not report.error and raw.exit_code not in (0, 1) and not counts["failed"] and not counts["error"]:
            # e.g. pytest.exit() or an internal error after some tests passed: the remaining tests never ran
            report.error = f"pytest stopped with exit code {raw.exit_code} before the run was complete. See the output."
        if report.cases and not counts["passed"] and counts["skipped"] == len(report.cases) and not report.error:
            report.error = "Every test was skipped, so nothing was verified."
        report.ok = bool(report.cases) and not counts["failed"] and not counts["error"] and not report.error
        self._save_report(project, report, requirements)
        if report.ok:
            meta = project.meta()
            meta.repair_attempts = 0
            project.save_meta(meta)
            self._phase(project, "tests", "review", f"{counts['passed']} passed")
        else:
            self._phase(project, "tests", "failed", f"{counts['failed'] + counts['error']} failing" if report.cases else "Run failed")
        self._say(project, "tester",
                  (f"All **{counts['passed']}** tests passed" if report.ok else
                   f"**{counts['failed'] + counts['error']}** of {len(report.cases)} tests failed" if report.cases else
                   "The test run produced no results")
                  + f" ({status.runner}, {report.duration}s)."
                  + (f" Uncovered requirements: {', '.join(report.uncovered)}." if report.uncovered else "")
                  + ("" if report.ok else " Open the **Tests** tab to diagnose."),
                  kind="testrun", payload={"artefact": "testrun"})
        return report

    def _save_report(self, project: Project, report: TestReport, requirements: RequirementsDoc) -> None:
        functional = [r.id for r in requirements.requirements if r.type == "functional"]
        for rid in [r.id for r in requirements.requirements]:
            cases = [c for c in report.cases if rid in c.requirement_ids]
            if cases:
                report.coverage[rid] = {"tests": len(cases), "passed": sum(c.outcome == "passed" for c in cases)}
        report.uncovered = [r for r in functional if r not in report.coverage]
        version = project.write("testrun", report, agent="tester", summary=f"{report.runner}: ok={report.ok}")
        self._publish(project, {"type": "artefact", "artefact": "testrun", "version": version})

    async def _diagnose(self, project: Project, group_keys: list[str] | None = None) -> None:
        """One Tester diagnosis for the failing tests that really ran, or (group_keys) for the chosen failure groups only.

        Several independent causes are investigated one group at a time: a diagnosis of the whole run that returns
        `multiple_causes` proposes at most one kind of change (code OR tests) and names the groups it leaves open."""
        report = project.read("testrun", TestReport)
        meta = project.meta()
        if report is None or not any(c.outcome in ("failed", "error") for c in report.cases):
            self._say(project, "system", "There are no failing tests to diagnose.", kind="notice")
            return
        if meta.repair_attempts >= MAX_REPAIR_ATTEMPTS:
            self._say(project, "system", f"The repair loop stopped after {MAX_REPAIR_ATTEMPTS} attempts without green tests. "
                      "Please look at the failures yourself or change the design.", kind="notice")
            return
        design, requirements = self._inputs(project)
        analysis = self.test_analysis(project)
        blockers = [g for g in analysis.groups if g.category in ("environment", "infrastructure")]
        semantic = [g for g in analysis.groups if g.category in ("application", "assertion", "test_quality", "unknown")]
        if group_keys:
            chosen = [g for g in semantic if g.key in set(group_keys)]
            if not chosen:
                self._say(project, "system", "The chosen failure group is not part of the current test run (or the "
                          "Tester cannot diagnose it: it did not run). Re-run the tests, then pick a group again.",
                          kind="notice")
                return
            semantic, blockers = chosen, []
        if blockers:
            self._say(project, "tester", "Deterministic analysis (no AI): " + "; ".join(
                f"**{g.title}** ({len(g.test_ids)} test{'s' if len(g.test_ids) != 1 else ''})" for g in blockers)
                + ". These tests could not run; fixing the application code would not help. "
                + ("Resolve this first in the **Tests** tab." if not semantic else
                   f"The AI diagnosis below covers only the {sum(len(g.test_ids) for g in semantic)} test(s) that ran and failed."),
                kind="notice", payload={"artefact": "testrun", "groups": [g.key for g in blockers]})
        if not semantic:
            return
        keys = sorted(g.key for g in semantic)
        code_version = meta.versions.get("code", 0)
        repeat = self._repeated_diagnosis(project, keys, code_version)
        if repeat is not None:
            self._say(project, "system", repeat, kind="notice",
                      payload={"artefact": "proposal", "groups": keys if len(keys) > 1 else []})
            return
        failing_ids = {t for g in semantic for t in g.test_ids}
        focused = report.model_copy(update={"cases": [c for c in report.cases if c.outcome == "passed" or c.id in failing_ids]})
        tester = Tester(self._context(project))
        tools = self._toolbox(project, "tester")
        manifest = self._manifest(project)
        source_paths = {f.path for f in manifest.files if f.kind == "source" and f.path.endswith(".py")} if manifest else set()
        all_sources = self._sources(project)
        shown = {p: t for p, t in all_sources.items() if p in source_paths}
        failing_files = sorted({c.file for c in focused.cases if c.id in failing_ids and c.file})
        test_sources = {p: all_sources[p] for p in failing_files if p in all_sources}
        evidence = "\n".join(
            f"- {g.key} [{g.category}, {len(g.test_ids)} test(s), {g.certainty}]: {g.title}"
            + "".join(f"\n    hint: {h}" for h in g.hints)
            + "".join(f"\n    {l['role']}: {l['path']}{(' (' + l['symbol'] + ')') if l.get('symbol') else ''}" for l in g.locations)
            for g in semantic)
        failing = [c for c in focused.cases if c.id in failing_ids]
        context = patching.repair_context(all_sources, failing, [l for g in semantic for l in g.locations])
        feedback, _ = self._prior_attempts(project, keys, code_version)
        diag: Diagnosis = await tester.diagnose(design, requirements, focused, tools, shown, test_sources=test_sources,
                                                analysis=evidence, context=context, feedback=feedback)
        cand = self._candidate(project, diag)
        scope, note, files, diffs, base, dropped = cand.scope, cand.note, cand.files, cand.diffs, cand.base, cand.dropped
        targeted = failing_ids
        if files and diag.classification == "multiple_causes":
            # Validate against the tests the chosen kind of cause explains; the other groups stay open.
            targeted = repair_tools.cause_tests(diag.causes, scope, failing) or failing_ids
        open_groups = ([g.key for g in semantic if not set(g.test_ids) & targeted] if files else
                       keys if len(keys) > 1 else [])
        if not files and cand.problems:
            note = "The proposed change could not be applied safely: " + " ".join(cand.problems[:3])
        if not files and not note:
            note = ("The Tester classified this as a code or test defect but proposed no applicable file change"
                    + (" (the files it returned were outside the scope or do not exist)." if dropped else ".")
                    + (" Diagnose one failure group at a time." if len(keys) > 1 else
                       " The evidence for this group is unchanged; change the test, the code or the requirement, then "
                       "run the tests again."))
        previous_open = project.read("proposal", Proposal)
        if previous_open is not None and previous_open.kind == "test_fix" and previous_open.status in ("proposed", "validated"):
            previous_open.status = "superseded"
            project.write("proposal", previous_open, agent="tester", summary="superseded by a new diagnosis")
        proposal = Proposal(id=uuid.uuid4().hex[:8], kind="test_fix", summary=diag.fix_summary, explanation=diag.explanation,
                            classification=diag.classification, files=files, diffs=diffs, created_at=time.time(),
                            group_keys=keys, code_version=code_version, base_hashes=base,
                            scope=repair_tools.scope_of(list(files)), dropped=dropped, causes=diag.causes,  # type: ignore[arg-type]
                            confidence=diag.confidence, note=note, open_groups=open_groups,
                            strategy="retry with earlier candidates as feedback" if feedback else "first")
        project.write("proposal", proposal, agent="tester", summary=f"{diag.classification}: {diag.fix_summary}"[:200])
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        label = {"code": "Proposed code repair", "tests": "Proposed TEST correction (the test, not the code, is changed)"}.get(scope, "")
        tester.say(f"**{diag.classification.replace('_', ' ')}** ({diag.confidence} confidence). {diag.explanation}\n\n"
                   + (f"{label}: {diag.fix_summary} ({len(files)} file(s)). Wingman now runs it on an isolated copy; "
                      "your project is unchanged." if files else "No file change is proposed.")
                   + (f" {note}" if note else "")
                   + (f" Not part of the proposal (outside its scope): {', '.join(dropped)}." if dropped else "")
                   + (f" {len(open_groups)} failure group(s) are not addressed; investigate them one at a time in the "
                      "**Tests** tab." if open_groups else ""),
                   kind="diagnosis", payload={"artefact": "proposal", "tools": tools.log})
        if files:
            await self._validate_proposal(project, proposal, targeted)

    def _repeated_diagnosis(self, project: Project, keys: list[str], code_version: int) -> str | None:
        """Why asking the Tester again would only duplicate an open proposal (None: a new diagnosis is useful).

        Only an open proposal with files for exactly these groups and this code version blocks (it is shown
        instead): proposed, being validated, or validated as an improvement. After a rejected, empty, regressing or
        otherwise unsafe candidate a new diagnosis is allowed: it receives those candidates as feedback
        (`_prior_attempts`), so it is a different question, not the same AI call repeated."""
        current = project.read("proposal", Proposal)
        if (current is None or current.kind != "test_fix" or current.applied or current.group_keys != keys
                or current.code_version != code_version or not current.files):
            return None
        if current.status in ("proposed", "validating") or (current.status == "validated" and current.validation
                                                               and current.validation.safe):
            return ("These failures were already diagnosed for this code version; the proposal is in the **Tests** "
                    "tab. Apply or reject it first.")
        return None

    def _prior_attempts(self, project: Project, keys: list[str], code_version: int) -> tuple[str, set[str]]:
        """What earlier candidates for these failure groups on this code version did, as feedback for the next
        diagnosis, and the hashes of those candidates (never validated twice)."""
        seen: dict[str, Proposal] = {}
        for version in range(project.meta().versions.get("proposal", 0), 0, -1):
            p = project.version("proposal", version, Proposal)
            if (p is None or p.kind != "test_fix" or p.id in seen or p.code_version != code_version
                    or not set(p.group_keys) & set(keys) or p.applied):
                continue
            seen[p.id] = p
        lines, hashes = [], set()
        for p in list(seen.values())[:6]:
            if p.files:
                hashes.add(patching.candidate_hash(p.files))
                v = p.validation
                verdict = (f"validated: {v.outcome.replace('_', ' ')}. {v.summary}" if v else "not validated")
                regressed = (v.delta.regressed if v else [])[:10]
                diff = "\n".join(d[:1200] for d in list(p.diffs.values())[:2])
                lines.append(f"- {p.classification} changing {', '.join(sorted(p.files))}: {verdict}"
                             + (f" Regressed: {', '.join(regressed)}." if regressed else "")
                             + (f" Rejected: {p.rejected_reason}" if p.rejected_reason else "")
                             + (f"\n  Its diff (do not propose it again):\n{diff}" if diff else ""))
            else:
                lines.append(f"- {p.classification} with no change: {p.explanation[:400]}"
                             + (f" ({p.note})" if p.note else "")
                             + " Reconsider with the complete source shown; if it is truly ambiguous, say so.")
        return "\n".join(lines), hashes

    def _candidate(self, project: Project, diag: Diagnosis) -> "Candidate":
        """The repair a diagnosis proposes, as files, checked before anything runs.

        Edits are applied deterministically (an excerpt must occur exactly once). A whole-file replacement of an
        existing file is accepted only when it is complete (no lost definitions, not truncated). A code repair
        changes source files only, a test correction test files only; anything else is set aside and listed. With
        several causes, one kind per proposal (`diagnosis_scope`)."""
        writer = CodeWriter(project)
        paths = [sanitize_path(e.path, "") or e.path for e in diag.edits] + \
                [sanitize_path(f.path, "") or f.path for f in diag.files]
        scope, note = repair_tools.diagnosis_scope(diag.classification, diag.causes, paths)
        cand = Candidate(scope=scope, note=note)
        current: dict[str, str] = {}
        in_scope_edits = []
        for e in diag.edits:
            path = sanitize_path(e.path, "")
            text = writer.read(path) if path and scope else None
            if text is None or (scope == "code") == repair_tools.is_test_path(path):
                if (path or e.path) not in cand.dropped:
                    cand.dropped.append(path or e.path)
                continue
            current[path] = text
            in_scope_edits.append(e.model_copy(update={"path": path}))
        edited, cand.problems = patching.apply_edits(current, in_scope_edits)
        new_files = dict(edited)
        for f in diag.files:
            path = sanitize_path(f.path, "")
            text = writer.read(path) if path and scope else None
            if text is None or (scope == "code") == repair_tools.is_test_path(path) or path in new_files:
                if (path or f.path) not in cand.dropped:
                    cand.dropped.append(path or f.path)
                continue
            incomplete = patching.completeness_problems(path, text, f.content)
            if incomplete:
                cand.problems.extend(incomplete)
                continue
            current[path] = text
            new_files[path] = f.content
        for path, content in new_files.items():
            if content.replace("\r\n", "\n") == current[path].replace("\r\n", "\n"):
                continue                                  # an edit that changes nothing
            cand.files[path] = content
            cand.diffs[path] = writer.preview(path, content)
            cand.base[path] = repair_tools.sha(current[path])
        return cand

    def _repair_baseline(self, project: Project) -> tuple[TestReport | None, int]:
        """The latest test run, only if it is evidence for the current code (by content); else no baseline."""
        report = project.read("testrun", TestReport)
        if report is None or not report.cases or not self._currency(project, report).valid:
            return None, 0
        preflight = project.read("preflight", PreflightReport)
        if report.image and preflight is not None and preflight.image and report.image != preflight.image:
            return None, 0          # the environment changed since: a fixed test may be the environment, not the repair
        return report, project.meta().versions.get("testrun", 0)

    async def _validate_proposal(self, project: Project, proposal: Proposal, targeted: set[str] | None = None) -> None:
        """Run the proposed repair on an isolated copy and compare with the baseline. The project is not written."""
        proposal.status = "validating"
        project.write("proposal", proposal, agent="tester", summary="validating")
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        self._publish(project, {"type": "activity", "agent": "tester", "text": "Validating the proposed repair on an isolated copy"})
        try:
            await self._validate_proposal_run(project, proposal, targeted)
        except Exception:
            # Never leave a stored "validating" behind: the UI would wait for it forever.
            proposal.status = "proposed"
            project.write("proposal", proposal, agent="tester", summary="validation failed to run")
            self._publish(project, {"type": "artefact", "artefact": "proposal"})
            raise

    async def _validate_proposal_run(self, project: Project, proposal: Proposal, targeted: set[str] | None) -> None:
        writer = CodeWriter(project)
        sources = self._sources(project)
        before = {p: sources[p] for p in proposal.files if p in sources}
        baseline, baseline_version = self._repair_baseline(project)
        if targeted is None:
            analysis = self.test_analysis(project)
            targeted = {t for g in (analysis.groups if analysis else []) if g.key in proposal.group_keys for t in g.test_ids}
        status = await sandbox.select_runner(self.settings)
        preflight = project.read("preflight", PreflightReport)
        image = preflight.image if preflight and status.runner == "docker" and preflight.image else None
        fp, _ = self._fingerprint(project, sources)
        result = await repair_tools.validate(self.settings, writer.root, proposal.files, before, sources, baseline,
                                             baseline_version, project.meta().versions.get("code", 0), fp, targeted,
                                             scope=proposal.scope, image=image, status=status)
        proposal.validation = result
        proposal.status = "validated"
        if result.outcome in ("regression", "collection_failed"):
            proposal.status = "rejected"
            proposal.rejected_reason = "Rejected automatically as unsafe: " + result.summary
        project.write("proposal", proposal, agent="tester", summary=f"validation: {result.outcome}")
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        verdict = {"improvement": "Validated improvement", "no_improvement": "No demonstrated improvement",
                   "regression": "Regression detected", "collection_failed": "Tests cannot be collected",
                   "blocked": "Validation blocked", "not_comparable": "Evidence not comparable"}[result.outcome]
        self._say(project, "tester", f"**{verdict}.** {result.summary} Your project was not changed."
                  + (" You can apply it in the **Tests** tab." if result.safe else
                     " Wingman rejected it as unsafe; **Fix failing tests with AI** retries with a narrower change."
                     if proposal.status == "rejected" else
                     " It cannot be applied through the normal path; reject it, ask for another proposal, or apply it "
                     "only with a recorded override." ),
                  kind="notice", payload={"artefact": "proposal", "validation": result.outcome})

    def revalidate_proposal(self, project_id: str) -> None:
        project = self.store.get(project_id)
        proposal = project.read("proposal", Proposal)
        if proposal is None or proposal.kind != "test_fix" or not proposal.files or proposal.status in ("applied", "rejected", "superseded"):
            raise ValueError("There is no open repair proposal to validate.")
        self._launch(project_id, "validating the repair", lambda p: self._validate_proposal(p, proposal), phase="tests")

    def reject_proposal(self, project_id: str) -> None:
        from .orchestrator import BusyError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        proposal = project.read("proposal", Proposal)
        if proposal is None or proposal.applied or proposal.status in ("rejected", "superseded"):
            raise ValueError("There is no open proposal to reject.")
        proposal.status = "rejected"
        proposal.rejected_reason = "Rejected by the developer."
        project.write("proposal", proposal, agent="developer", summary="rejected")
        if proposal.session_id:
            self._repair_rejected(project, proposal)
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        self._say(project, "system", f"Rejected the proposed repair ({proposal.summary}). Nothing was changed.", kind="notice")

    def repair_history(self, project: Project) -> list[dict]:
        """Every repair proposal with its latest state (newest first), without file contents."""
        seen: dict[str, dict] = {}
        for version in range(project.meta().versions.get("proposal", 0), 0, -1):
            p = project.version("proposal", version, Proposal)
            if p is None or p.kind != "test_fix" or p.id in seen:
                continue
            seen[p.id] = p.model_dump(exclude={"files", "before", "diffs"}) | {"files": sorted(p.files), "version": version}
        return list(seen.values())

    def restore_repair(self, project_id: str, proposal_id: str) -> None:
        self._launch(project_id, "restoring the files before a repair", lambda p: self._restore_repair(p, proposal_id))

    async def _restore_repair(self, project: Project, proposal_id: str) -> None:
        """Put back the files an applied repair replaced, only if nobody changed them since (else: say which)."""
        found = None
        for version in range(project.meta().versions.get("proposal", 0), 0, -1):
            p = project.version("proposal", version, Proposal)
            if p is not None and p.id == proposal_id:
                found = p
                break
        if found is None or not found.applied or not found.before:
            self._say(project, "system", "This repair was not applied by Wingman with a recorded 'before' state, so it "
                      "cannot be restored here. Use the file history in P4 or the Change Studio.", kind="notice")
            return
        if found.restored:
            self._say(project, "system", "This repair was already restored.", kind="notice")
            return
        sources = self._sources(project)
        changed = [p for p, h in found.applied_hashes.items() if repair_tools.sha(sources.get(p, "")) != h]
        if changed:
            self._say(project, "system", "Not restored: " + ", ".join(changed) + " changed after the repair was applied. "
                      "Restoring would overwrite that newer work; compare the versions in P4 instead.", kind="notice")
            return
        manifest = self._manifest(project) or CodeManifest()
        existing = {f.path: f for f in manifest.files}
        infos = {p: {"kind": existing[p].kind, "layer": existing[p].layer, "elements": existing[p].elements,
                     "requirement_ids": existing[p].requirement_ids} for p in found.before if p in existing}
        snapshot = self._snapshot(project)
        manifest, _ = self._store_files(project, found.before, infos, overwrite=True, origin="developer", manifest=manifest)
        version = self._save_manifest(project, manifest, "developer", f"Restored the files before repair {found.id}")
        found.restored = True
        current = project.read("proposal", Proposal)
        project.write("proposal", found, agent="developer", summary="restored")
        if current is not None and current.id != found.id:
            project.write("proposal", current, agent="developer", summary="current proposal kept after a restore")
        self._record_change(project, "restore", f"Restored the files before repair {found.id}: {found.summary}"[:200],
                            snapshot, self._snapshot(project), list(found.before))
        self._mark_stale(project, ["tests", "deploy"], f"Repair {found.id} restored (code v{version}); re-run the tests")
        self._scan_drift(project, quiet=True)
        self._say(project, "system", f"Restored {', '.join(found.before)} to the state before repair {found.id} (code "
                  f"v{version}). The test evidence is out of date: run the tests again.", kind="approval")

    def _repair_blocker(self, project: Project, proposal: Proposal, override: str | None) -> str:
        """Why a repair proposal may not be applied now ("" = it may). Validation evidence must belong to the files
        as they are now; anything but a validated improvement needs a recorded override."""
        if proposal.status in ("rejected", "superseded"):
            return f"This proposal was {proposal.status}."
        sources = self._sources(project)
        moved = [p for p, h in proposal.base_hashes.items() if repair_tools.sha(sources.get(p, "")) != h]
        if moved:
            return ("The files changed after this repair was proposed (" + ", ".join(moved) + "); applying it would "
                    "overwrite newer work. Diagnose again for a current proposal.")
        v = proposal.validation
        if v is None:
            return "" if override else "The repair has not been validated yet. Validate it first (no AI call)."
        if v.base_code_version != project.meta().versions.get("code", 0):
            return "The validation belongs to an older code version. Validate the repair again."
        if v.base_fingerprint:
            now, _ = self._fingerprint(project, sources)
            if now != v.base_fingerprint:
                changed = sorted(p for p in set(now) | set(v.base_fingerprint) if now.get(p) != v.base_fingerprint.get(p))
                return ("Files changed after the validation (" + ", ".join(changed[:5]) + "), so its result no longer "
                        "applies. Validate the repair again.")
        if not v.safe and not override:
            return (f"The validation did not show a safe improvement ({v.outcome.replace('_', ' ')}): {v.summary} "
                    "Reject it, or apply it with an explicit override reason (recorded; the tests stay unverified).")
        return ""

    async def _apply_proposal(self, project: Project, override: str | None = None) -> None:
        """Apply the pending proposal. A repair (test_fix) only after its isolated validation showed an improvement on
        the current files, or with a recorded override; the files before it are kept for a restore."""
        proposal = project.read("proposal", Proposal)
        if proposal is None or proposal.applied or not proposal.files:
            self._say(project, "system", "There is no pending change to apply.", kind="notice")
            return
        if proposal.kind == "sync_code" and proposal.base_hashes:
            current = self._sources(project)
            moved = [p for p, h in proposal.base_hashes.items() if repair_tools.sha(current.get(p, "")) != h]
            if moved:
                self._say(project, "system", "Not applied: " + ", ".join(moved) + " changed after this update was proposed; "
                          "applying it would overwrite that work. Create the update again.", kind="notice",
                          payload={"artefact": "proposal"})
                return
        if proposal.kind == "test_fix":
            blocker = self._repair_blocker(project, proposal, override)
            if blocker:
                self._say(project, "system", "Not applied. " + blocker, kind="notice", payload={"artefact": "proposal"})
                return
            current = self._sources(project)
            proposal.before = {p: current[p] for p in proposal.files if p in current}
            if override:
                proposal.override_reason = override[:500]
                self._record_change(project, "override", f"Applied repair {proposal.id} without a validated improvement "
                                    f"({proposal.validation.outcome if proposal.validation else 'not validated'}): {override}")
        manifest = self._manifest(project) or CodeManifest()
        existing = {f.path: f for f in manifest.files}
        infos = {p: {"kind": existing[p].kind, "layer": existing[p].layer, "elements": existing[p].elements,
                     "requirement_ids": existing[p].requirement_ids} for p in proposal.files if p in existing}
        before = self._snapshot(project)
        origin = "tester" if proposal.kind == "test_fix" else "maintainer"
        manifest, notes = self._store_files(project, proposal.files, infos, overwrite=True, origin=origin, manifest=manifest)
        # A direct "update code from design" makes the code implement the current design only when no structural
        # difference remains; otherwise the code keeps the design version it was built from (still out of date).
        design = project.read("design", DesignModel)
        remaining = [i for i in self._conformance(design, {p: t for p, t in self._sources(project).items()
                                                           if not p.startswith("tests/")}) if i.severity == "error"]             if design is not None and proposal.kind == "sync_code" else []
        version = self._save_manifest(project, manifest, origin, f"Applied: {proposal.summary}"[:200],
                                      implements_design=proposal.kind == "sync_code" and not remaining)
        proposal.applied = True
        proposal.status = "applied"
        proposal.applied_at = time.time()
        proposal.applied_code_version = version
        if proposal.kind == "test_fix":
            now = self._sources(project)
            proposal.applied_hashes = {p: repair_tools.sha(now.get(p, "")) for p in proposal.files}
        project.write("proposal", proposal, agent=origin, summary="applied")
        after = self._snapshot(project)
        self._record_change(project, proposal.kind, proposal.summary, before, after, list(proposal.files))
        meta = project.meta()
        if proposal.kind == "test_fix":
            meta.repair_attempts += 1
            project.save_meta(meta)
        self._say(project, "system", f"Applied: {proposal.summary} ({', '.join(proposal.files)}).", kind="approval", payload={"notes": notes})
        self._scan_drift(project, quiet=True)
        if proposal.kind == "sync_code":
            # The same design -> code step may be open as a tracked continuation: resolved here, not left actionable.
            self._close_continuations(project, f"Resolved through Maintenance (direct reconciliation, untracked): "
                                               f"code v{version} implements design v{project.meta().versions.get('design', 0)}",
                                      require_structure=True)
        if proposal.kind == "test_fix":
            await self._run_tests(project)  # re-run after the fix
            if proposal.session_id:
                await self._continue_repair(project, proposal)   # the "fix failing tests" session goes on
        else:
            self._mark_stale(project, ["tests", "deploy"], "Code changed; re-run the tests")
            report = project.read("drift", DriftReport)
            left = [i for i in report.items if i.severity != "info" and i.kind != "file_edited"] if report else []
            self._say(project, "maintainer", "After the update, " + (f"**{len(left)}** structural difference(s) between design and "
                      "code remain: " + ", ".join(i.element for i in left) if left else "the code matches the design again (structure)")
                      + ". Re-run the tests.", kind="drift" if left else "notice", payload={"artefact": "drift"})

    def _approve_tests(self, project: Project, override: str | None) -> None:
        report = project.read("testrun", TestReport)
        if report is None or (not report.ok and not override):
            self._say(project, "system", "Tests can be approved once a run is green. Run them, or approve with an explicit "
                      "override reason.", kind="notice")
            return
        currency = self._currency(project, report)
        if not currency.valid and not override:
            self._say(project, "system", f"The green run is not evidence for the current code: {currency.reason} "
                      "Run the tests again, or approve with an explicit override reason.", kind="notice")
            return
        if not currency.valid:
            self._record_change(project, "override", f"Approved tests from a run for other code: {override}")
        if not report.ok:
            self._record_change(project, "override", f"Approved tests that are not green: {override}")
        meta = project.meta()
        meta.approved_versions["tests"] = meta.versions.get("testrun", 0)
        project.save_meta(meta)
        self._phase(project, "tests", "approved", f"{report.counts['passed']} tests passed")
        if meta.phases["deploy"].status == "locked":
            self._phase(project, "deploy", "active", "Ready to generate deployment files")
        self._say(project, "system", "Tests approved. The DevOps agent can prepare the deployment.", kind="approval")

    # ------------------------------------------------------------------ P6: deployment

    async def _generate_deploy(self, project: Project, override: str | None = None) -> None:
        if not self._gate(project, "tests", "tests", override):
            return
        design, _ = self._inputs(project)
        manifest = self._manifest(project)
        self._phase(project, "deploy", "active", "The DevOps agent is preparing deployment files")
        sources = self._sources(project)
        spec = await DevOps(self._context(project)).plan(
            design, {p: t for p, t in sources.items() if p.endswith((".py", ".txt")) and not p.startswith("tests/")})
        # The server interface is decided by the code, not by the plan: a Flask app is WSGI whatever the plan says.
        # A correction is never silent: it is said here and stays visible as the "server matches" check.
        from .tools.web_runtime import detect as detect_server
        runtime_note = ""
        if spec.kind in ("asgi", "wsgi"):
            detected, evidence = detect_server(spec.entrypoint, sources)
            if detected is not None and detected != spec.kind:
                runtime_note = (f" The plan said {spec.kind.upper()}, but {evidence}; the files serve it as "
                                f"{detected.upper()}.")
                spec = spec.model_copy(update={"kind": detected})
        files = render_files(spec, package_name(design), project.meta().name)
        infos = {p: {"kind": "deploy", "layer": "deploy", "elements": [], "requirement_ids": []} for p in files}
        manifest, notes = self._store_files(project, files, infos, overwrite=False, origin="devops", manifest=manifest)
        self._save_manifest(project, manifest, "devops", f"Generated {len(files)} deployment files")
        report = DeployReport(spec=spec, files=sorted(files), checks=static_checks(spec, sources, files),
                              code_version=project.meta().versions.get("code", 0),
                              commands=["docker compose up --build   # from the app/ folder",
                                        "./run.sh   (macOS/Linux)   or   .\\run.ps1   (Windows PowerShell)"])
        project.write("deploy", report, agent="devops", summary="Generated deployment files")
        self._publish(project, {"type": "artefact", "artefact": "deploy"})
        failed = [c for c in report.checks if c.status == "failed"]
        self._phase(project, "deploy", "review", f"{len(files)} files; {len(failed)} static check(s) failed; not built yet")
        self._say(project, "devops", f"I generated {', '.join(sorted(files))} in `app/`. Static checks: "
                  f"{len(report.checks) - len(failed)} passed, {len(failed)} failed.{runtime_note} Validate with a real "
                  "build in the **Deployment** tab.", kind="artefact", payload={"artefact": "deploy", "notes": notes})

    async def _validate_deploy(self, project: Project) -> None:
        report = project.read("deploy", DeployReport)
        if report is None or report.spec is None:
            self._say(project, "system", "Generate the deployment files first.", kind="notice")
            return
        self._phase(project, "deploy", "active", "Building and starting the container")
        design, _ = self._inputs(project)
        writer = CodeWriter(project)
        # Static checks are recomputed against the CURRENT code and deployment files, never carried over.
        sources = self._sources(project)
        deploy_files = {p: sources[p] for p in report.files if p in sources}
        if "Dockerfile" in deploy_files:
            static = static_checks(report.spec, sources, deploy_files)
        else:
            static = [c for c in report.checks if c.name not in ("docker build", "container starts and answers")]
        dynamic = await docker_checks(report.spec, writer.root, project.meta().name, self.settings.sandbox_image)
        report.checks = static + dynamic
        report.verified = bool(dynamic) and all(c.status in ("passed", "skipped") for c in dynamic) and any(
            c.name == "container starts and answers" and c.status == "passed" for c in dynamic)
        report.code_version = project.meta().versions.get("code", 0)
        report.validated, report.validated_at = True, time.time()
        report.outcome = deploy_diagnosis.outcome_line(report.checks)
        report.raw = evidence_tools.raw_hashes(self._sources(project))
        report.diagnosis = None
        if not report.verified and not any(c.status == "unavailable" for c in dynamic):
            built = any(c.name == "docker build" and c.status == "passed" for c in dynamic)
            probe = None
            if built:   # runtime facts of the image: evidence for the diagnosis, not a guess
                probe_text = await probe_image(image_tag(project.meta().name), report.spec.data_dir)
                probe = deploy_diagnosis.parse_probe(probe_text) if probe_text else None
            files = {p: sources[p] for p in report.files if p in sources}
            diagnosis = deploy_diagnosis.diagnose(report.spec, report.checks, files, probe)
            report.diagnosis = diagnosis.model_dump() if diagnosis else None
        project.write("deploy", report, agent="devops", summary=f"validated: {report.outcome}"[:200])
        self._publish(project, {"type": "artefact", "artefact": "deploy"})
        unavailable = any(c.status == "unavailable" for c in dynamic)
        failed = any(c.status == "failed" for c in report.checks)
        self._phase(project, "deploy", "blocked" if unavailable else "failed" if failed else "review",
                    "Docker unavailable" if unavailable else report.outcome)
        diagnosis = report.diagnosis or {}
        self._say(project, "devops",
                  "Deployment **verified**: " + report.outcome if report.verified else
                  f"**{report.outcome}** " + (f"Cause ({diagnosis.get('confidence')}): {diagnosis.get('title')}." if diagnosis else "")
                  + (" A repair is proposed in the **Deployment** tab; nothing changes until you apply it."
                     if diagnosis.get("repair") else ""),
                  kind="deploy", payload={"artefact": "deploy"})

    async def _apply_deploy_repair(self, project: Project, repair_id: str) -> None:
        """Apply the proposed deployment repair (the developer asking is the approval), then rebuild and verify."""
        report = project.read("deploy", DeployReport)
        repair = ((report.diagnosis or {}).get("repair") if report else None) or {}
        if not repair or repair.get("id") != repair_id or not repair.get("files"):
            self._say(project, "system", "There is no pending deployment repair to apply.", kind="notice")
            return
        manifest = self._manifest(project) or CodeManifest()
        before = {p: (CodeWriter(project).read(p) if CodeWriter(project).resolve(p).exists() else "") for p in repair["files"]}
        infos = {p: {"kind": "deploy", "layer": "deploy", "elements": [], "requirement_ids": []} for p in repair["files"]}
        manifest, notes = self._store_files(project, repair["files"], infos, overwrite=True, origin="devops", manifest=manifest)
        self._save_manifest(project, manifest, "devops", f"Deployment repair: {repair['title']}"[:200])
        self._record_change(project, "deploy_repair", repair["title"], {"files": list(before)}, {"files": list(repair["files"])},
                            list(repair["files"]))
        report = project.read("deploy", DeployReport)
        if repair.get("spec_kind") and report.spec is not None and report.spec.kind != repair["spec_kind"]:
            # The runtime type is part of the evidence: the static checks, Run & Preview and the next renders read it.
            report.spec = report.spec.model_copy(update={"kind": repair["spec_kind"]})
        report.repair_history.append({"id": repair_id, "title": repair["title"], "files": list(repair["files"]),
                                      "ts": time.time(), "previous": before, "spec_kind": repair.get("spec_kind", "")})
        project.write("deploy", report, agent="devops", summary=f"repair applied: {repair['title']}"[:200])
        self._say(project, "devops", f"Applied: {repair['title']} ({', '.join(repair['files'])}). Rebuilding and verifying "
                  "again.", kind="approval", payload={"notes": notes})
        await self._validate_deploy(project)

    def deploy_status(self, project: Project) -> dict[str, Any]:
        """Deployment lifecycle and evidence currency, derived from the stored report (one source for the UI)."""
        report = project.read("deploy", DeployReport)
        phase = project.meta().phases["deploy"]
        if report is None:
            return {"stage": "none", "label": "No deployment files", "current": False, "reason": "", "verified": False,
                    "approved": False}
        legacy_deploy_report(report)
        changed: list[str] = []
        if report.validated and report.raw:
            now = evidence_tools.raw_hashes(self._sources(project))
            changed = sorted(p for p in set(now) | set(report.raw) if now.get(p) != report.raw.get(p))
        current = report.validated and not changed and (bool(report.raw) or report.code_version == project.meta().versions.get("code", 0))
        if phase.status == "active" and phase.note.startswith("Building"):
            stage, label = "validating", "Building and starting the container"
        elif not report.validated:
            failed = [c for c in report.checks if c.status == "failed"]
            stage, label = ("static_failed", "Static checks failed") if failed else ("files_ready", "Files ready; not built yet")
        elif not current:
            stage, label = "stale", "Verification is out of date"
        elif report.verified:
            stage, label = "verified", "Deployment verified"
        elif any(c.status == "unavailable" for c in report.checks):
            stage, label = "unavailable", "Docker is not available"
        else:
            stage, label = "failed", report.outcome or "Deployment failed"
        reason = ""
        if report.validated and changed:
            reason = (f"Validated on {time.strftime('%d %b %H:%M', time.localtime(report.validated_at))}" if report.validated_at else
                      f"Validated for code v{report.code_version}") + f"; since then changed: {', '.join(changed[:5])}. "                      "Build and start the container again."
        return {"stage": stage, "label": label, "current": current, "reason": reason, "changed": changed,
                "outcome": report.outcome, "verified": bool(report.verified and current),
                "approved": phase.status == "approved"}

    def _approve_deploy(self, project: Project) -> None:
        report = project.read("deploy", DeployReport)
        if report is None:
            self._say(project, "system", "There are no deployment files to approve yet.", kind="notice")
            return
        meta = project.meta()
        meta.approved_versions["deploy"] = meta.versions.get("deploy", 0)
        project.save_meta(meta)
        # Approving the configuration is the developer's decision; "verified" is evidence (built, started, answered, for
        # the current files). The approval never claims the evidence it does not have.
        status = self.deploy_status(project)
        verified = status["verified"]
        note = ("Configuration approved; deployment verified for the current code" if verified else
                f"Configuration approved; NOT verified ({status['label'].rstrip('.')}). Run the deployment checks")
        self._phase(project, "deploy", "approved", note)
        if meta.phases["maintenance"].status == "locked":
            self._phase(project, "maintenance", "active", "Watching for drift and changes")
        self._say(project, "system", ("Deployment approved and verified: the container was built, started and answered. "
                                      if verified else
                                      f"Deployment configuration approved, but the deployment is **not verified** "
                                      f"({status['label'].rstrip('.')}). Run the deployment checks in P6 to verify it. ")
                  + "Maintenance is active: edit code or request a change.", kind="approval")

    # ------------------------------------------------------------------ P7: maintenance

    def _scan_drift(self, project: Project, quiet: bool = False) -> DriftReport | None:
        manifest = self._manifest(project)
        design = project.read("design", DesignModel)
        if manifest is None or design is None:
            return None
        writer = CodeWriter(project)
        report = scan(design, manifest, self._sources(project), writer.disk_hashes(), project.meta().versions.get("design", 0))
        report.code_version = project.meta().versions.get("code", 0)
        # One source of truth for "does the code match the design": the manifest's structural deviations are replaced by
        # the current scan (developer notes and file/dependency warnings from generation stay). No new version is made.
        kept = [d for d in manifest.deviations if d.severity == "info" or d.element in ("files", "dependencies")]
        current = [Deviation(element=i.element, severity=i.severity, message=i.detail) for i in report.items
                   if i.kind != "file_edited" and i.severity != "info"]
        # Cross-module wiring is recomputed from the current files (a later fix clears it); a failed start check stays
        # only while it belongs to the current code version.
        sources = self._sources(project)
        source_paths = {f.path for f in manifest.files if f.kind == "source"}
        for issue in wiring_tools.check_calls({p: t for p, t in sources.items() if p in source_paths}):
            current.append(Deviation(element=f"wiring:{issue.path}:{issue.line}", severity="error",
                                     message="The modules do not fit together: " + issue.detail
                                     + (" The calling file was kept because it holds an accepted repair."
                                        if issue.path in manifest.preserved else "")))
        if manifest.smoke and manifest.smoke.status == "failed" and \
                manifest.smoke.code_version == project.meta().versions.get("code", 0):
            current.append(Deviation(element="smoke", severity="error", message=manifest.smoke.detail))
        if [d.model_dump() for d in manifest.deviations] != [d.model_dump() for d in kept + current]:
            manifest.deviations = kept + current
            project.amend("code", manifest)
        project.write("drift", report, agent="maintainer", summary=f"{len(report.items)} items")
        self._publish(project, {"type": "artefact", "artefact": "drift"})
        actionable = [i for i in report.items if i.severity != "info" and i.kind != "file_edited"]
        meta = project.meta()
        # Structure is only half of "in sync": code built from an older design version may match it structurally and
        # still not implement what the newer version decided (behaviour described in methods, decisions).
        behind = bool(manifest.design_version) and manifest.design_version != meta.versions.get("design", 0)
        if actionable or report.edited_files:
            self._phase(project, "maintenance", "review",
                        f"{len(actionable)} structural difference(s), {len(report.edited_files)} edited file(s)"
                        + (f"; the code was built from design v{manifest.design_version}" if behind else ""))
        elif behind and meta.phases["maintenance"].status != "locked":
            self._phase(project, "maintenance", "review",
                        f"The code was built from design v{manifest.design_version}; the design is now "
                        f"v{meta.versions.get('design', 0)} (structure matches)")
        elif meta.phases["maintenance"].status != "locked":
            self._phase(project, "maintenance", "approved", "Code and design are in sync (structure)")
        if not quiet:
            self._say(project, "maintainer", f"Drift scan: **{len(actionable)}** structural difference(s) between design and code, "
                      f"{len(report.edited_files)} hand-edited file(s). {report.note}", kind="drift", payload={"artefact": "drift"})
        return report

    async def _reconcile(self, project: Project, direction: str, accept: list[str] | None) -> None:
        design, requirements = self._inputs(project)
        manifest = self._manifest(project)
        report = self._scan_drift(project, quiet=True)
        if manifest is None or report is None:
            self._say(project, "system", "There is no generated code to reconcile.", kind="notice")
            return
        if direction == "defer":
            self._record_change(project, "defer", "Developer deferred reconciliation of "
                                f"{len(report.structural)} difference(s).")
            self._say(project, "maintainer", "Deferred. The differences stay listed; nothing was changed.", kind="notice")
            return
        sources = self._sources(project)
        src_py = {p: t for p, t in sources.items() if any(f.path == p and f.kind == "source" for f in manifest.files)}
        if direction == "code_to_design":
            before = self._snapshot(project)
            new_design, changes = apply_code_to_design(design, parse_sources(src_py), set(accept) if accept else None,
                                                       set(manifest.known_extras))
            if not changes:
                self._say(project, "maintainer", "Nothing to take over from the code into the design.", kind="notice")
                return
            await self._save_design(project, new_design, agent="maintainer", summary="Updated from code: " + "; ".join(changes)[:180])
            # The code is now the accepted truth: re-baseline hashes so hand edits stop counting as drift.
            for f in manifest.files:
                disk = CodeWriter(project).read(f.path)
                if disk is not None:
                    f.sha256 = sha(disk)
            extras = [i.element for i in compare_design_code(new_design, parse_sources(src_py)) if i.kind.startswith("extra_")]
            manifest.known_extras = sorted(set(extras))
            self._save_manifest(project, manifest, "maintainer", "Re-baselined after code-to-design update", implements_design=True)
            # Nothing is approved here: the design taken from the code waits for the developer's review and approval
            # (Architecture), and the code waits with it. Tests and deployment cannot proceed before both are approved.
            self._phase(project, "design", "review", "Updated from the code; review and approve")
            self._phase(project, "refinement", "review", "Updated from the code; review and approve")
            if project.meta().phases["code"].status in ("review", "approved", "stale"):
                # the code IS what the new design describes: it is no longer stale, it waits for approval
                self._phase(project, "code", "review", "Implements the design taken from the code; approve it after the design")
            await self._review(project, auto_fix=False, semantic=False)   # rule checks only: no AI call, as announced
            self._record_change(project, "code_to_design", "; ".join(changes), before, self._snapshot(project), ["design"])
            self._say(project, "maintainer", "I updated the design from the code (design v"
                      + str(project.meta().versions.get("design", 0)) + "):\n" + "\n".join(f"- {c}" for c in changes)
                      + "\n\nNothing was approved. Review the design in Architecture and approve it; then approve the "
                      "code. New elements have no requirement links yet; the rule checks list them (the AI review was not "
                      "run; re-run it in Review & refine if you want one).",
                      kind="changes", payload={"artefact": "design"})
            self._scan_drift(project, quiet=True)
        elif direction == "design_to_code":
            items = [i for i in report.structural if i.severity != "info" and (not accept or i.element in accept)]
            if not items:
                self._say(project, "maintainer", "The code already matches the design.", kind="notice")
                return
            dev = Developer(self._context(project))
            mapping = module_map(design)
            paths = sorted({(i.path or mapping.get(i.element.split(".")[0].removeprefix("class:"), "")) for i in items} - {""})
            files = {p: sources.get(p, "") for p in paths}
            instruction = ("Make the code match the design for these differences (the design is right; remove code the design "
                           "does not have, add what is missing):\n" + "\n".join(f"- {i.detail}" for i in items))
            out = await dev.revise(design, requirements, files, instruction, [c.name for c in design.classes])
            writer = CodeWriter(project)
            new_files = {sanitize_path(f.path, "") or "": f.content for f in out.files}
            new_files.pop("", None)
            proposal = Proposal(id=uuid.uuid4().hex[:8], kind="sync_code", summary=f"Update {len(new_files)} file(s) from the design",
                                explanation="\n".join(f"- {i.detail}" for i in items), files=new_files,
                                diffs={p: writer.preview(p, c) for p, c in new_files.items()}, deviations=out.deviations,
                                created_at=time.time(), code_version=project.meta().versions.get("code", 0),
                                base_hashes={p: repair_tools.sha(sources.get(p, "")) for p in new_files})
            project.write("proposal", proposal, agent="maintainer", summary=proposal.summary)
            self._publish(project, {"type": "artefact", "artefact": "proposal"})
            if not new_files:
                self._say(project, "maintainer", f"The Developer returned **no file changes** for the {len(items)} difference(s), so "
                          "nothing can be applied and the differences remain. Try again, change the design, or update the design "
                          "from the code instead.", kind="error")
                return
            hand = [p for p in new_files if p in manifest.conflicts or (writer.disk_hashes().get(p) not in (None, next((f.sha256 for f in manifest.files if f.path == p), None)))]
            self._say(project, "maintainer", f"I prepared a change to {len(new_files)} file(s) so the code follows the design. "
                      + (f"**Note:** {', '.join(hand)} contain hand edits that applying will overwrite. " if hand else "")
                      + "Review the diff in the **Maintenance** tab and apply it.", kind="diagnosis", payload={"artefact": "proposal"})
        else:
            self._say(project, "system", f"Unknown reconciliation direction '{direction}'.", kind="notice")

    def impact_of(self, project: Project, seeds: list[str]) -> dict[str, Any]:
        return impact(self.trace_of(project), seeds)

    def trace_of(self, project: Project) -> dict[str, Any]:
        reqs = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        trace = build_trace(reqs, design)
        return add_code_to_trace(trace, design, self._manifest(project), self._sources(project))

    async def _change_request(self, project: Project, text: str) -> None:
        """A maintenance change request: revise the requirements, show the impact, and lead through the chain."""
        reqs = project.read("requirements", RequirementsDoc)
        if reqs is None:
            self._say(project, "system", "There are no requirements to change yet.", kind="notice")
            return
        before = self._snapshot(project)
        self._say(project, "developer", text)
        await self._revise_requirements(project, text)
        new = project.read("requirements", RequirementsDoc)
        from .tools.docs import requirements_diff
        diff = requirements_diff(reqs, new)
        changed = diff["added"] + diff["changed"] + diff["removed"]
        existing = [i for i in changed if i in {r.id for r in reqs.requirements}]
        result = self.impact_of(project, existing) if existing else {"seeds": [], "affected": {}, "total": 0}
        result["new_requirements"] = diff["added"]
        self._record_change(project, "requirement_change", text[:200], before, self._snapshot(project), changed)
        self._say(project, "maintainer",
                  f"Requirement change recorded ({', '.join(changed) or 'no id changed'}). "
                  + (f"New: {', '.join(diff['added'])} (nothing in the design, code or tests covers it yet). " if diff["added"] else "")
                  + f"Existing artefacts affected: **{result['total']}** (see the Maintenance tab). Next: approve the "
                  "requirements to update the design and approve the design; Wingman then opens a tracked code update "
                  "in Changes (a focused diff you approve). The existing tests run again; new tests are only written "
                  "for what is new.",
                  kind="notice", payload={"impact": result})
        self._mark_stale(project, ["code", "tests", "deploy"], "Requirements changed")


def _implemented_elements(path: str, content: str, designed: set[str]) -> list[str]:
    """Design classes a file really defines (AST), never what the model claims or what the plan expected."""
    if not path.endswith(".py"):
        return []
    from .tools.pyast import parse_module
    return sorted(f"class:{name}" for name in parse_module(path, content).classes if name in designed)
