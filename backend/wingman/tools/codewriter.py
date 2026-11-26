"""Guarded writer for generated files.

Every write goes through here. It confines writes to `<project>/app/`, refuses traversal, absolute paths,
symlinks and Wingman's own folders, never overwrites a file the developer edited unless explicitly told to,
and records the hash of what it wrote so later edits are detectable.
"""

from __future__ import annotations

import difflib
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from ..store import Project
from ..store.project_store import APP_DIR

MAX_FILE_BYTES = 400_000
MAX_FILES = 200
FORBIDDEN_PARTS = {".wingman", ".git", ".env", "__pycache__"}


class UnsafePathError(ValueError):
    """A path would escape the generated application folder."""


@dataclass
class WriteResult:
    written: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)     # edited by hand since generation; not written
    rejected: dict[str, str] = field(default_factory=dict)  # path -> reason


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class CodeWriter:
    def __init__(self, project: Project):
        self.project = project
        self.root = (project.dir / APP_DIR).resolve()

    # --- path safety ---------------------------------------------------------------------------

    def resolve(self, relative: str) -> Path:
        if not relative or relative.startswith(("/", "\\")) or ":" in relative or "\x00" in relative:
            raise UnsafePathError(f"absolute or malformed path: {relative!r}")
        parts = Path(relative.replace("\\", "/")).parts
        if ".." in parts or any(p in FORBIDDEN_PARTS or p.startswith((".git", ".env")) for p in parts):
            raise UnsafePathError(f"path not allowed: {relative!r}")
        target = (self.root / Path(*parts)).resolve()
        if not target.is_relative_to(self.root):
            raise UnsafePathError(f"path escapes the application folder: {relative!r}")
        probe = target
        while probe != self.root:  # a symlink anywhere on the way could redirect the write
            if probe.is_symlink():
                raise UnsafePathError(f"symlink in path: {relative!r}")
            probe = probe.parent
        return target

    def project_relative(self, relative: str) -> str:
        return f"{APP_DIR}/{relative.replace(chr(92), '/')}"

    # --- reading ---------------------------------------------------------------------------------

    def read(self, relative: str) -> str | None:
        try:
            target = self.resolve(relative)
        except UnsafePathError:
            return None
        return target.read_text(encoding="utf-8") if target.is_file() else None

    def list_files(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")
                      if p.is_file() and not any(part in FORBIDDEN_PARTS or part.startswith((".pytest", ".env"))
                                                 for part in p.relative_to(self.root).parts))

    # --- writing ---------------------------------------------------------------------------------

    def preview(self, relative: str, content: str) -> str:
        """Unified diff between the file on disk and the proposed content."""
        old = self.read(relative) or ""
        return "".join(difflib.unified_diff(old.splitlines(True), content.splitlines(True),
                                            f"a/{relative}", f"b/{relative}", n=2))

    def write_many(self, files: dict[str, str], recorded: dict[str, str], *, overwrite: bool = False) -> WriteResult:
        """Write files. `recorded` maps path -> sha256 Wingman wrote last time (from the code manifest)."""
        result = WriteResult()
        if len(files) > MAX_FILES:
            raise UnsafePathError(f"too many files in one write ({len(files)} > {MAX_FILES})")
        for relative, content in files.items():
            if len(content.encode()) > MAX_FILE_BYTES:
                result.rejected[relative] = "file too large"
                continue
            try:
                target = self.resolve(relative)
            except UnsafePathError as e:
                result.rejected[relative] = str(e)
                continue
            if target.exists():
                if not target.is_file():
                    result.rejected[relative] = "not a regular file"
                    continue
                current = sha(target.read_text(encoding="utf-8"))
                if current == sha(content):
                    result.unchanged.append(relative)
                    self._remember(relative, content)
                    continue
                if relative not in recorded or recorded[relative] != current:
                    if not overwrite:
                        result.conflicts.append(relative)  # edited by hand, or not created by Wingman
                        continue
            self.project.write_file(self.project_relative(relative), content)  # atomic + manifest hash
            result.written.append(relative)
        return result

    def _remember(self, relative: str, content: str) -> None:
        manifest = self.project.manifest()
        key = self.project_relative(relative)
        if manifest.get(key) != sha(content):
            self.project.write_file(key, content)

    def disk_hashes(self) -> dict[str, str]:
        return {p: sha(self.read(p) or "") for p in self.list_files()}
