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
        """Persist an artefact as a new version and record who changed it and why."""
        text = value.model_dump_json(indent=2)
        self.write_file(ARTEFACTS[name], text)

        meta = self.meta()
        version = meta.versions.get(name, 0) + 1
        meta.versions[name] = version
        self.save_meta(meta)

        _atomic_write(self.internal / "history" / name / f"{version:04d}.json", text)
        self._append_jsonl("history.jsonl", {
            "ts": time.time(), "artefact": name, "version": version, "agent": agent, "summary": summary,
        })
        return version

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


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
