"""Generated projects live in plain folders, readable without Wingman:

    <workspace>/<project-id>/
        wingman.json              metadata, phase gates, cost meter
        docs/requirements.json    + requirements.md (human-readable)
        docs/clarifications.json  clarifying Q&A (provenance of requirements)
        design/model.json         design model, the source of truth for all diagrams
        design/review.json        review findings
        design/diagrams/*.puml    generated PlantUML views (+ .svg renderings)
        .wingman/history/...      every artefact version, with who changed it and why
        .wingman/chat.jsonl       conversation with the agents
        .wingman/events.jsonl     agent activity and LLM call log
        .wingman/manifest.json    hashes of tool-written files (detects hand edits)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from ..models.project import PHASES, PhaseState, ProjectMeta

ARTEFACTS: dict[str, str] = {
    "clarifications": "docs/clarifications.json",
    "requirements": "docs/requirements.json",
    "design": "design/model.json",
    "review": "design/review.json",
    "code": "code/manifest.json",
    "testrun": "tests/report.json",
    "deploy": "deploy/report.json",
    "drift": "maintenance/drift.json",
    "diagnosis": "tests/diagnosis.json",
    "proposal": "maintenance/proposal.json",
    "suggestions": "docs/suggestions.json",
    "design_proposals": "design/proposals.json",
    "airreview": "docs/ai_review.json",
    "mutation": "tests/mutation.json",
    "preflight": "tests/preflight.json",
    "repair_session": "tests/repair_session.json",
}

APP_DIR = "app"  # generated application sources live in <project>/app/

M = TypeVar("M", bound=BaseModel)


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def list(self) -> list[ProjectMeta]:
        metas = []
        for path in sorted(self.root.glob("*/wingman.json")):
            try:
                metas.append(ProjectMeta.model_validate_json(_read(path)))
            except ValueError:
                continue
        return sorted(metas, key=lambda m: m.created_at, reverse=True)

    def create(self, name: str, description: str) -> Project:
        project_id = self._unique_id(_slugify(name) or "project")
        phases = {phase: PhaseState() for phase in PHASES}
        phases["requirements"] = PhaseState(status="active", updated_at=time.time())
        meta = ProjectMeta(id=project_id, name=name.strip(), description=description.strip(),
                           created_at=time.time(), phases=phases)
        project = Project(self.root / project_id)
        project.dir.mkdir(parents=True)
        project.save_meta(meta)
        return project

    def get(self, project_id: str) -> Project:
        if not re.fullmatch(r"[a-z0-9-]+", project_id):
            raise KeyError(project_id)
        project = Project(self.root / project_id)
        if not project.meta_path.exists():
            raise KeyError(project_id)
        return project

    def _unique_id(self, base: str) -> str:
        candidate, n = base, 2
        while (self.root / candidate).exists():
            candidate, n = f"{base}-{n}", n + 1
        return candidate


class Project:
    def __init__(self, directory: Path):
        self.dir = directory
        self.meta_path = directory / "wingman.json"
        self.internal = directory / ".wingman"

    @property
    def id(self) -> str:
        return self.dir.name

    # --- metadata -------------------------------------------------------

    def meta(self) -> ProjectMeta:
        return ProjectMeta.model_validate_json(_read(self.meta_path))

    def save_meta(self, meta: ProjectMeta) -> None:
        _atomic_write(self.meta_path, meta.model_dump_json(indent=2))

    # --- artefacts --------------------------------------------------------

    def exists(self, name: str) -> bool:
        return (self.dir / ARTEFACTS[name]).exists()

    def read(self, name: str, model: type[M]) -> M | None:
        path = self.dir / ARTEFACTS[name]
        if not path.exists():
            return None
        return model.model_validate_json(_read(path))

    def write(self, name: str, value: BaseModel, *, agent: str, summary: str) -> int:
        """Persist an artefact as a new version and record who changed it and why.

        Crash-consistent order: the history snapshot of the NEW version first, then the live artefact, then the version
        number. A process that dies in between leaves a state `repair_versions` resolves deterministically: a snapshot
        newer than the recorded version whose content is live is completed; one whose content never became live is
        discarded. Content is never lost and never sits under a version number it does not belong to."""
        text = value.model_dump_json(indent=2)
        version = self.meta().versions.get(name, 0) + 1
        _atomic_write(self.internal / "history" / name / f"{version:04d}.json", text)
        self.write_file(ARTEFACTS[name], text)

        meta = self.meta()
        meta.versions[name] = version
        self.save_meta(meta)
        self._append_jsonl("history.jsonl", {
            "ts": time.time(), "artefact": name, "version": version, "agent": agent, "summary": summary,
        })
        return version

    def amend(self, name: str, value: BaseModel) -> None:
        """Correct the CURRENT version of an artefact in place (e.g. the code manifest after the start check): the live
        file and its history snapshot stay identical, so `version(name, current)` always returns what is live."""
        text = value.model_dump_json(indent=2)
        version = self.meta().versions.get(name, 0)
        if version:
            _atomic_write(self.internal / "history" / name / f"{version:04d}.json", text)
        self.write_file(ARTEFACTS[name], text)

    def repair_versions(self) -> list[str]:
        """Resolve a write that a crash interrupted (see `write`). Returns what was repaired, for the record."""
        meta = self.meta()
        repaired: list[str] = []
        for name, relative in ARTEFACTS.items():
            version = meta.versions.get(name, 0)
            live_path = self.dir / relative
            if not version and not (self.internal / "history" / name / "0001.json").exists():
                continue
            live = _read(live_path) if live_path.exists() else None
            orphan = self.internal / "history" / name / f"{version + 1:04d}.json"
            if orphan.exists():
                if live is not None and live == _read(orphan):
                    meta.versions[name] = version + 1          # the new content is live: complete the write
                    repaired.append(f"{name}: completed interrupted write of v{version + 1}")
                else:
                    orphan.unlink()                             # it never became live: the recorded version stands
                    repaired.append(f"{name}: discarded unfinished v{version + 1}")
                continue
            current = self.internal / "history" / name / f"{version:04d}.json"
            if version and live is not None and current.exists() and live != _read(current)                     and _same_files(live, _read(current)):
                # Same files, different metadata (start-check result, notes): an in-place amendment of this version,
                # as older builds wrote it. Align the snapshot; a new version would orphan the approval of this one.
                _atomic_write(current, live)
                repaired.append(f"{name}: aligned the v{version} snapshot with its in-place amendment")
                continue
            if version and live is not None and current.exists() and live != _read(current):
                # Live content without a matching version (written by an older build, or an interrupted in-place
                # change): keep it as a new version, so it is never lost and the history explains it.
                _atomic_write(self.internal / "history" / name / f"{version + 1:04d}.json", live)
                meta.versions[name] = version + 1
                repaired.append(f"{name}: recorded unversioned live content as v{version + 1}")
        if repaired:
            self.save_meta(meta)
            for entry in repaired:
                self._append_jsonl("history.jsonl", {"ts": time.time(), "artefact": entry.split(":")[0],
                                                     "version": meta.versions.get(entry.split(":")[0], 0),
                                                     "agent": "system", "summary": "Recovery: " + entry})
        return repaired

    def put(self, name: str, value: BaseModel) -> None:
        """Persist working state that is not a versioned artefact (pending suggestions, review results)."""
        _atomic_write(self.dir / ARTEFACTS[name], value.model_dump_json(indent=2))

    def version(self, name: str, version: int, model: type[M]) -> M | None:
        path = self.internal / "history" / name / f"{version:04d}.json"
        return model.model_validate_json(_read(path)) if path.exists() else None

    def history(self) -> list[dict[str, Any]]:
        return self._read_jsonl("history.jsonl")

    # --- plain files --------------------------------------------------------

    def write_file(self, relative: str, text: str) -> None:
        """Write a tool-generated file and remember its hash for drift detection."""
        _atomic_write(self.dir / relative, text)
        manifest = self.manifest()
        manifest[relative] = hashlib.sha256(text.encode()).hexdigest()
        _atomic_write(self.internal / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True))

    def read_file(self, relative: str) -> str | None:
        path = (self.dir / relative).resolve()
        if not path.is_relative_to(self.dir.resolve()) or not path.is_file():
            return None
        return _read(path)

    def remove_file(self, relative: str) -> None:
        (self.dir / relative).unlink(missing_ok=True)
        manifest = self.manifest()
        if manifest.pop(relative, None) is not None:
            _atomic_write(self.internal / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True))

    def manifest(self) -> dict[str, str]:
        path = self.internal / "manifest.json"
        return json.loads(_read(path)) if path.exists() else {}

    # --- conversation and activity logs -------------------------------------

    def append_chat(self, message: dict[str, Any]) -> None:
        self._append_jsonl("chat.jsonl", message)

    def chat(self) -> list[dict[str, Any]]:
        return self._read_jsonl("chat.jsonl")

    def append_event(self, event: dict[str, Any]) -> None:
        self._append_jsonl("events.jsonl", event)

    def events(self, limit: int = 300) -> list[dict[str, Any]]:
        return self._read_jsonl("events.jsonl")[-limit:]

    def _append_jsonl(self, filename: str, record: dict[str, Any]) -> None:
        path = self.internal / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")

    def _read_jsonl(self, filename: str) -> list[dict[str, Any]]:
        path = self.internal / filename
        if not path.exists():
            return []
        return [json.loads(line) for line in _read(path).splitlines() if line.strip()]


def _read(path: Path) -> str:
    """UTF-8 (what Wingman writes); files from older versions written with the Windows code page still load."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="cp1252")


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def _same_files(a: str, b: str) -> bool:
    """Two code manifests that list the same files with the same content hashes (other fields may differ)."""
    import json
    try:
        fa, fb = json.loads(a).get("files"), json.loads(b).get("files")
    except (ValueError, AttributeError):
        return False
    if not isinstance(fa, list) or not isinstance(fb, list):
        return False
    return {(f.get("path"), f.get("sha256")) for f in fa} == {(f.get("path"), f.get("sha256")) for f in fb}


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
