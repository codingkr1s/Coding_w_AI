"""Is a piece of evidence (a test run, a mutation run, a deployment check) still valid for the current code?

A version number alone is too coarse: the code manifest gets a new version when deployment files are generated, or
when a comment is added. Evidence is bound to the content it was produced on, and compared by content:

  current     produced on exactly this code version
  equivalent  produced on an older version, but every file the evidence depends on is unchanged:
              - deployment files (Dockerfile, compose, run scripts, ...) do not affect tests
              - a Python file whose syntax tree is identical (only comments or formatting changed) is reported as
                such: it is reused, NOT re-run, and the UI says so
  stale       something the evidence depends on changed, or it cannot be shown that nothing did

When the comparison is not possible (no fingerprint and no recorded manifest for the old version), it is stale:
evidence is never kept on a guess.
"""

from __future__ import annotations

import ast
import hashlib
from typing import Any, Literal

from pydantic import BaseModel

DEPLOY_NAMES = {"Dockerfile", "docker-compose.yml", ".dockerignore", ".env.example", "run.sh", "run.ps1"}


class Currency(BaseModel):
    state: Literal["current", "equivalent", "stale", "none"]
    evidence_version: int = 0
    current_version: int = 0
    reason: str = ""
    changed: list[str] = []          # files whose change makes the evidence stale
    ignored: list[str] = []          # files that changed but do not affect it (deployment files, comment-only edits)
    comment_only: list[str] = []     # subset of ignored: Python files with an identical syntax tree

    @property
    def valid(self) -> bool:
        return self.state in ("current", "equivalent")


def is_deploy_file(path: str, kind: str | None = None) -> bool:
    return kind == "deploy" or path in DEPLOY_NAMES


def _semantic(path: str, text: str) -> str:
    if path.endswith(".py"):
        try:
            return "ast:" + hashlib.sha256(ast.dump(ast.parse(text)).encode()).hexdigest()
        except SyntaxError:
            pass
    return "sha:" + hashlib.sha256(text.encode()).hexdigest()


def fingerprint(sources: dict[str, str], kinds: dict[str, str] | None = None) -> dict[str, str]:
    """What test evidence depends on: every file except deployment files. Python files by syntax tree."""
    kinds = kinds or {}
    return {p: _semantic(p, t) for p, t in sources.items() if not is_deploy_file(p, kinds.get(p))}


def raw_hashes(sources: dict[str, str]) -> dict[str, str]:
    return {p: hashlib.sha256(t.encode()).hexdigest() for p, t in sources.items()}


def compare(evidence_version: int, current_version: int, *, old: dict[str, str] | None, new: dict[str, str],
            old_raw: dict[str, str] | None = None, new_raw: dict[str, str] | None = None,
            ignored_paths: set[str] | None = None, what: str = "test run") -> Currency:
    """Compare the fingerprint the evidence was produced on (`old`) with the current one (`new`)."""
    if evidence_version == current_version and old is None:
        return Currency(state="current", evidence_version=evidence_version, current_version=current_version,
                        reason=f"The {what} is for the current code (v{current_version}).")
    if old is None:
        return Currency(state="stale", evidence_version=evidence_version, current_version=current_version,
                        reason=f"The {what} was on code v{evidence_version}; the code is now v{current_version}, and "
                               "what changed in between cannot be determined, so it must be re-run.")
    changed = sorted(p for p in set(old) | set(new) if old.get(p) != new.get(p))
    comment_only = sorted(p for p in set(old) & set(new) if old[p] == new[p] and old_raw is not None
                          and new_raw is not None and old_raw.get(p) != new_raw.get(p))
    ignored = sorted((ignored_paths or set()) | set(comment_only))
    if changed:
        since = (f"was on code v{evidence_version}; since then" if evidence_version != current_version else
                 f"is for code v{current_version}, but since the run")
        return Currency(state="stale", evidence_version=evidence_version, current_version=current_version,
                        changed=changed, ignored=ignored, comment_only=comment_only,
                        reason=f"The {what} {since} {len(changed)} file(s) it depends on "
                               f"changed ({', '.join(changed[:4])}{'…' if len(changed) > 4 else ''}). Re-run it.")
    parts = []
    deploy = [p for p in ignored if p not in comment_only]
    if deploy:
        parts.append(f"only deployment files changed ({', '.join(deploy[:4])})")
    if comment_only:
        parts.append(f"only comments or formatting changed in {', '.join(comment_only[:4])} (identical Python syntax tree)")
    detail = "; ".join(parts) or "no file it depends on changed"
    if evidence_version == current_version and not ignored:
        return Currency(state="current", evidence_version=evidence_version, current_version=current_version,
                        reason=f"The {what} is for the current code (v{current_version}).")
    return Currency(state="equivalent", evidence_version=evidence_version, current_version=current_version,
                    ignored=ignored, comment_only=comment_only,
                    reason=f"The {what} ran on code v{evidence_version} (now v{current_version}): {detail}. "
                           "The result is reused, not re-run.")


def manifest_fingerprint(manifest: Any) -> tuple[dict[str, str], set[str]]:
    """For evidence recorded before fingerprints existed: the recorded sha256 per file, deployment files left out.
    Returns (fingerprint, deployment paths). Comment-only edits cannot be recognised this way (no old content)."""
    fp, deploy = {}, set()
    for f in manifest.files:
        if is_deploy_file(f.path, f.kind):
            deploy.add(f.path)
        else:
            fp[f.path] = "sha:" + f.sha256
    return fp, deploy


def to_dict(c: Currency) -> dict[str, Any]:
    return c.model_dump() | {"valid": c.valid}
