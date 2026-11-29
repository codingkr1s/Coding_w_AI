"""Share complete Wingman projects through Git: export a project as a versioned snapshot, import it into a local
workspace, and verify both. No AI call, no server needed, no change to Wingman itself.

A Wingman project is one folder in the workspace (`<workspace>/<project-id>/`, identified by its `wingman.json`).
Wingman lists every such folder, so a project is shared by copying that folder, minus caches and transient runtime
data. The snapshot keeps everything Wingman needs to reopen and continue the project: metadata and phase state,
requirements, UML model and diagrams, code, tests, deployment files, maintenance changes, the version history of
every artefact (`.wingman/history/`), chat, events and traceability.

    import-all <workspace>                                           every available showcase (safe to repeat)
    clone    <showcase-dir> <workspace> --name "Demo Copy"          an independent, editable copy with its own id
    export   <workspace> <project-id> <showcase-dir> [--replace]   workspace project -> <showcase-dir>/project/
    import   <showcase-dir> <workspace> [--replace]                 <showcase-dir>/project/ -> <workspace>/<id>/
    verify   <showcase-dir>                                          snapshot complete, unchanged, no secrets
    inspect  <workspace> <project-id>                                what Wingman sees in a workspace project

Run with Wingman's Python, from the repository root:
    backend/.venv/Scripts/python.exe showcases/tools/showcase.py ...   (Windows)
    backend/.venv/bin/python showcases/tools/showcase.py ...           (macOS/Linux)

Safety:
- export never deletes or changes the workspace project; it refuses a project that is busy (a running job), a
  snapshot that belongs to another project id, and a project that contains something that looks like a secret.
  Replacing an existing snapshot of the same project needs --replace.
- import never touches other projects. If the workspace already has a project with the same id, it stops; with
  --replace, the existing folder is first moved to <workspace>-import-backups/<id>-<timestamp>, outside the
  workspace so Wingman does not list it twice (nothing is deleted).
- snapshot.json records every file with its SHA-256; import and verify refuse a snapshot that does not match it.
GitHub holds versioned snapshots, not a live database: two people editing the same project must agree who exports
next (see showcases/README.md).
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

# Not part of a snapshot: caches (rebuilt on demand) and transient runtime data.
EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv", "llm-cache"}
EXCLUDE_FILES = {"runtime.jsonl", ".env", "*.pyc", "*.pyo", "*.db-journal", ".DS_Store", "*.log"}
REQUIRED = ["wingman.json", ".wingman/history"]
PLACEHOLDER = "README-PENDING.txt"       # marks a prepared, still empty showcase folder
SECRET_RE = re.compile(r"sk-or-v1-[0-9a-f]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,}"
                       r"|(?:OPENROUTER|ANTHROPIC|GEMINI|OPENAI)_API_KEY\s*=\s*\S{8,}")
HOME_PATH_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\"'\s]+|/home/[a-z0-9_-]+/|/Users/[A-Za-z0-9_-]+/")


class ShowcaseError(Exception):
    pass


# ------------------------------------------------------------------ files

def _excluded(rel: Path) -> bool:
    if any(part in EXCLUDE_DIRS for part in rel.parts[:-1]) or rel.name in EXCLUDE_DIRS:
        return True
    return any(fnmatch.fnmatch(rel.name, pattern) for pattern in EXCLUDE_FILES)


def project_files(root: Path) -> list[Path]:
    """Every file of a project folder that belongs in a snapshot, as paths relative to the folder."""
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and not _excluded(p.relative_to(root)))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan(root: Path, files: list[Path]) -> tuple[list[str], list[str]]:
    """(files with something that looks like a secret, files with a home-directory path)."""
    secrets, paths = [], []
    for rel in files:
        if rel.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".woff", ".woff2", ".zip"):
            continue
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        if SECRET_RE.search(text):
            secrets.append(rel.as_posix())
        if HOME_PATH_RE.search(text):
            paths.append(rel.as_posix())
    return secrets, paths


def read_meta(project: Path) -> dict:
    path = project / "wingman.json"
    if not path.is_file():
        raise ShowcaseError(f"{project} is not a Wingman project: wingman.json is missing.")
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ShowcaseError(f"{path} is not valid JSON: {e}") from None
    if not re.fullmatch(r"[a-z0-9-]+", str(meta.get("id", ""))):
        raise ShowcaseError(f"{path} has no valid project id.")
    return meta


def wingman_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


# ------------------------------------------------------------------ what Wingman sees

def summary(project: Path) -> dict:
    """What Wingman itself reads from a project folder, through its own store and models (deterministic)."""
    from wingman.models.code import CodeManifest
    from wingman.models.design import DesignModel
    from wingman.models.requirements import RequirementsDoc
    from wingman.store import ProjectStore

    store = ProjectStore(project.parent)
    meta = read_meta(project)
    listed = [m.id for m in store.list()]
    if meta["id"] not in listed:
        raise ShowcaseError(f"Wingman does not list {meta['id']} in {project.parent} (found: {listed}).")
    p = store.get(meta["id"])
    reqs, design, code = p.read("requirements", RequirementsDoc), p.read("design", DesignModel), p.read("code", CodeManifest)
    changes = sorted((project / "maintenance" / "changes").glob("CH-*.json"))
    history = {d.name: len(list(d.glob("*.json"))) for d in sorted((project / ".wingman" / "history").iterdir()) if d.is_dir()}
    missing = [f.path for f in (code.files if code else []) if not (project / "app" / f.path).is_file()]
    return {
        "id": meta["id"], "name": meta.get("name"), "listed_by_wingman": True,
        "phases": {k: v.get("status") for k, v in meta.get("phases", {}).items()},
        "requirements": len(reqs.requirements) if reqs else 0,
        "uml_classes": len(design.classes) if design else 0,
        "diagrams": len(list((project / "design").rglob("*.svg"))) + len(list((project / "design").rglob("*.puml"))),
        "code_files": sum(f.kind != "test" for f in code.files) if code else 0,
        "test_files": sum(f.kind == "test" for f in code.files) if code else 0,
        "files_in_manifest_missing_on_disk": missing,
        "maintenance_changes": {c.stem: json.loads(c.read_text(encoding="utf-8")).get("status") for c in changes},
        "history_versions": history,
        "chat_messages": len(p.chat()),
    }


# ------------------------------------------------------------------ commands

def export(workspace: Path, project_id: str, showcase: Path, replace: bool) -> dict:
    source = workspace / project_id
    meta = read_meta(source)
    if meta["id"] != project_id:
        raise ShowcaseError(f"{source}/wingman.json says id {meta['id']!r}, not {project_id!r}.")
    if meta.get("job"):
        raise ShowcaseError(f"{project_id} is busy ({meta['job']}). Wait until Wingman has finished, then export.")
    for required in REQUIRED:
        if not (source / required).exists():
            raise ShowcaseError(f"{source} has no {required}; it is not a complete Wingman project.")
    files = project_files(source)
    secrets, paths = scan(source, files)
    if secrets:
        raise ShowcaseError("Possible secrets, nothing exported: " + ", ".join(secrets))
    target = showcase / "project"
    manifest_path = showcase / "snapshot.json"
    placeholder_only = target.is_dir() and all(f.name == PLACEHOLDER for f in target.rglob("*") if f.is_file())
    if placeholder_only:          # a prepared, still empty showcase folder (template): nothing to protect
        shutil.rmtree(target)
    elif target.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        if existing.get("project_id") not in (None, project_id):
            raise ShowcaseError(f"{showcase} holds a snapshot of {existing.get('project_id')!r}, not {project_id!r}. "
                                "Use another showcase folder.")
        if not replace:
            raise ShowcaseError(f"{target} already exists. Re-run with --replace to update the snapshot "
                                "(Git keeps the previous version).")
        shutil.rmtree(target)
    for rel in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / rel, dest)
    record = {
        "project_id": project_id, "name": meta.get("name"), "exported_at": dt.datetime.now().isoformat(timespec="seconds"),
        "wingman_commit": wingman_commit(), "file_count": len(files),
        "excluded": sorted(EXCLUDE_DIRS | EXCLUDE_FILES),
        "home_paths_found": paths,
        "files": {rel.as_posix(): sha256(target / rel) for rel in files},
    }
    manifest_path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return {"exported": project_id, "to": str(target), "files": len(files), "home_paths_found": paths}


def verify(showcase: Path) -> dict:
    target, manifest_path = showcase / "project", showcase / "snapshot.json"
    if not manifest_path.is_file() or not target.is_dir():
        raise ShowcaseError(f"{showcase} has no snapshot (project/ and snapshot.json are needed).")
    try:
        record = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = set(record["files"])
    except (ValueError, KeyError, TypeError) as e:
        raise ShowcaseError(f"{manifest_path} is not a valid snapshot manifest: {e}") from None
    unsafe = [p for p in expected if p.startswith(("/", "\\")) or ":" in p or ".." in Path(p).parts]
    if unsafe:
        raise ShowcaseError("snapshot.json lists paths outside the project folder: " + ", ".join(sorted(unsafe)[:5]))
    on_disk = {rel.as_posix() for rel in project_files(target)}
    problems = [f"missing: {p}" for p in sorted(expected - on_disk)] + [f"not in snapshot.json: {p}" for p in sorted(on_disk - expected)]
    problems += [f"changed: {p}" for p in sorted(expected & on_disk) if sha256(target / p) != record["files"][p]]
    meta = read_meta(target)
    if meta["id"] != record["project_id"]:
        problems.append(f"wingman.json id {meta['id']!r} differs from snapshot.json {record['project_id']!r}")
    problems += [f"required: {r}" for r in REQUIRED if not (target / r).exists()]
    secrets, _ = scan(target, [Path(p) for p in sorted(on_disk)])
    problems += [f"possible secret: {s}" for s in secrets]
    if problems:
        raise ShowcaseError("Snapshot check failed:\n  " + "\n  ".join(problems[:40]))
    return {"verified": record["project_id"], "files": len(expected), "exported_at": record["exported_at"],
            "wingman_commit": record["wingman_commit"]}


def do_import(showcase: Path, workspace: Path, replace: bool) -> dict:
    checked = verify(showcase)
    project_id = checked["verified"]
    workspace.mkdir(parents=True, exist_ok=True)
    dest = workspace / project_id
    backup = None
    if dest.exists():
        # The backup goes OUTSIDE the workspace: inside it, Wingman would list the old copy as a second project
        # with the same id.
        backups = workspace.parent / f"{workspace.name}-import-backups"
        if not replace:
            raise ShowcaseError(f"{dest} already exists. Nothing was changed. Re-run with --replace to move the existing "
                                f"project to {backups}/{project_id}-<timestamp> and import the snapshot.")
        backups.mkdir(exist_ok=True)
        backup = backups / f"{project_id}-{dt.datetime.now():%Y%m%d-%H%M%S}"
        shutil.move(str(dest), str(backup))
    shutil.copytree(showcase / "project", dest)
    return {"imported": project_id, "to": str(dest), "previous_version_moved_to": str(backup) if backup else None,
            "wingman_sees": summary(dest)}


def showcase_dirs() -> list[Path]:
    """The canonical showcase folders (showcases/NN-name/), in order."""
    return sorted(p for p in (REPO / "showcases").iterdir() if p.is_dir() and re.fullmatch(r"\d\d-[a-z0-9-]+", p.name))


def import_all(workspace: Path) -> dict:
    """Import every available canonical showcase. Safe to repeat: a project that already exists locally is never
    replaced; it is reported as identical to the snapshot or as changed locally."""
    results = []
    for showcase in showcase_dirs():
        if not (showcase / "snapshot.json").is_file():
            results.append({"showcase": showcase.name, "status": "pending", "detail": "no snapshot yet"})
            continue
        try:
            checked = verify(showcase)
        except ShowcaseError as err:
            results.append({"showcase": showcase.name, "status": "invalid snapshot, not imported", "detail": str(err)[:300]})
            continue
        project_id = checked["verified"]
        dest = workspace / project_id
        if dest.exists():
            record = json.loads((showcase / "snapshot.json").read_text(encoding="utf-8"))
            local = {rel.as_posix(): sha256(dest / rel) for rel in project_files(dest)}
            same = local == record["files"]
            results.append({"showcase": showcase.name, "project_id": project_id,
                            "status": "already imported" + (", identical to the snapshot" if same else
                                                            ", changed locally (kept; nothing was replaced)")})
            continue
        imported = do_import(showcase, workspace, replace=False)
        results.append({"showcase": showcase.name, "project_id": project_id, "status": "imported",
                        "requirements": imported["wingman_sees"]["requirements"],
                        "uml_classes": imported["wingman_sees"]["uml_classes"]})
    from wingman.store import ProjectStore
    listed = [m.id for m in ProjectStore(workspace).list()] if workspace.exists() else []
    for r in results:
        if "project_id" in r:
            r["listed_by_wingman"] = r["project_id"] in listed
    return {"workspace": str(workspace), "showcases": results, "wingman_lists": listed}


def clone(showcase: Path, workspace: Path, name: str) -> dict:
    """A new, independent project from a canonical snapshot: its own id, folder and name. The full history is kept;
    only the identity changes (wingman.json and the project id recorded in maintenance changes). Runtime images and
    data volumes are named after the project id, so the clone never shares a running app or data with the original."""
    from wingman.store.project_store import _slugify
    checked = verify(showcase)
    source_id = checked["verified"]
    base = _slugify(name)
    if not base or not name.strip():
        raise ShowcaseError("Give the copy a name with letters or digits, e.g. --name \"Tic-Tac-Toe Live Demo\".")
    workspace.mkdir(parents=True, exist_ok=True)
    new_id, n = base, 2
    while (workspace / new_id).exists() or new_id == source_id:
        new_id, n = f"{base}-{n}", n + 1
    dest = workspace / new_id
    shutil.copytree(showcase / "project", dest)
    meta_path = dest / "wingman.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update(id=new_id, name=name.strip(), job=None)
    meta_path.write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for change in (dest / "maintenance" / "changes").glob("CH-*.json"):
        plan = json.loads(change.read_text(encoding="utf-8"))
        if plan.get("project_id") == source_id:
            plan["project_id"] = new_id
            change.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (dest / ".wingman" / "clone-of.json").write_text(json.dumps({
        "cloned_from": source_id, "showcase": showcase.name, "snapshot_exported_at": checked["exported_at"],
        "cloned_at": dt.datetime.now().isoformat(timespec="seconds")}, indent=1) + "\n", encoding="utf-8")
    return {"cloned": source_id, "new_project_id": new_id, "name": name.strip(), "to": str(dest), "wingman_sees": summary(dest)}


def next_steps(showcase: Path) -> list[str]:
    """What a contributor still has to do after an export (shown by export)."""
    steps = []
    readme = showcase / "README.md"
    if not readme.exists() or "TODO" in readme.read_text(encoding="utf-8") or "PENDING" in readme.read_text(encoding="utf-8"):
        steps.append(f"Fill in showcases/{showcase.name}/README.md: replace every TODO and delete the PENDING box.")
    overview = (REPO / "showcases" / "README.md").read_text(encoding="utf-8")
    row = next((l for l in overview.splitlines() if f"({showcase.name}/README.md)" in l), "")
    if "pending" in row.lower():
        steps.append(f"Update the row of {showcase.name} in showcases/README.md.")
    evidence = showcase / "evidence"
    if not any(f.name != PLACEHOLDER for f in evidence.rglob("*") if f.is_file()) if evidence.exists() else True:
        steps.append(f"Add evidence to {showcase.name}/evidence/ (test results, deployment checks, screenshots).")
    steps.append(f"git add showcases/{showcase.name} showcases/README.md, then commit and push (git pull --rebase first "
                 "if the push is rejected; never force-push).")
    return steps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("export"); e.add_argument("workspace", type=Path); e.add_argument("project_id"); e.add_argument("showcase", type=Path); e.add_argument("--replace", action="store_true")
    i = sub.add_parser("import"); i.add_argument("showcase", type=Path); i.add_argument("workspace", type=Path); i.add_argument("--replace", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("showcase", type=Path)
    s = sub.add_parser("inspect"); s.add_argument("workspace", type=Path); s.add_argument("project_id")
    a = sub.add_parser("import-all"); a.add_argument("workspace", type=Path)
    c = sub.add_parser("clone"); c.add_argument("showcase", type=Path); c.add_argument("workspace", type=Path); c.add_argument("--name", required=True)
    args = parser.parse_args()
    try:
        if args.command == "export":
            result = export(args.workspace, args.project_id, args.showcase, args.replace)
            result["next_steps"] = next_steps(args.showcase)
        elif args.command == "import-all":
            result = import_all(args.workspace)
        elif args.command == "clone":
            result = clone(args.showcase, args.workspace, args.name)
        elif args.command == "import":
            result = do_import(args.showcase, args.workspace, args.replace)
        elif args.command == "verify":
            result = verify(args.showcase)
            with tempfile.TemporaryDirectory(prefix="showcase-verify-") as tmp:   # Wingman finds projects by id
                copy = Path(tmp) / result["verified"]
                shutil.copytree(args.showcase / "project", copy)
                result["wingman_sees"] = summary(copy)
        else:
            result = summary(args.workspace / args.project_id)
    except ShowcaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
