"""Tests of the showcase tool: import-all, clone, isolation, repeated import and snapshot integrity.
Deterministic, no AI call, no server. The canonical snapshots in showcases/ are only read; every write goes to a
temporary folder.

Run:  backend/.venv/Scripts/python.exe -m pytest showcases/tools/test_showcase.py -q
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import showcase as sc  # noqa: E402

SHOWCASES = sc.REPO / "showcases"
AVAILABLE = [d for d in sc.showcase_dirs() if (d / "snapshot.json").is_file()]


def tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def synthetic_showcase(root: Path, project_id: str = "demo-project", extra: dict[str, str] | None = None) -> Path:
    """A minimal Wingman project exported as a snapshot (for integrity tests that must not touch real snapshots)."""
    ws = root / "src-ws"
    project = ws / project_id
    (project / ".wingman" / "history" / "requirements").mkdir(parents=True)
    (project / "wingman.json").write_text(json.dumps({"id": project_id, "name": "Demo", "job": None}), encoding="utf-8")
    (project / ".wingman" / "history" / "requirements" / "0001.json").write_text("{}", encoding="utf-8")
    for rel, text in (extra or {}).items():
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text(text, encoding="utf-8")
    showcase = root / "99-demo"
    sc.export(ws, project_id, showcase, replace=False)
    return showcase


# --- Test A / D: import every showcase, then again --------------------------------------------------------------------

def test_import_all_imports_every_snapshot_reports_pending_and_is_safe_to_repeat(tmp_path):
    ws = tmp_path / "nevio" / "workspace"
    first = sc.import_all(ws)
    by_name = {r["showcase"]: r for r in first["showcases"]}
    for d in AVAILABLE:
        assert by_name[d.name]["status"] == "imported" and by_name[d.name]["listed_by_wingman"]
    for d in sc.showcase_dirs():
        if d not in AVAILABLE:
            assert by_name[d.name]["status"] == "pending"           # never reported as imported
    second = sc.import_all(ws)
    assert all(r["status"] in ("pending", "already imported, identical to the snapshot") for r in second["showcases"])
    ids = second["wingman_lists"]
    assert len(ids) == len(set(ids)) == len(AVAILABLE)             # no duplicates after a repeated import


def test_a_repeated_import_keeps_local_work(tmp_path):
    ws = tmp_path / "workspace"
    sc.import_all(ws)
    project_id = json.loads((AVAILABLE[0] / "snapshot.json").read_text(encoding="utf-8"))["project_id"]
    note = ws / project_id / "docs" / "local-note.md"
    note.write_text("my local work", encoding="utf-8")
    result = sc.import_all(ws)
    row = next(r for r in result["showcases"] if r.get("project_id") == project_id)
    assert "changed locally" in row["status"]
    assert note.read_text(encoding="utf-8") == "my local work"                   # never overwritten


def test_two_developers_get_identical_independent_copies(tmp_path):
    nevio, kristian = tmp_path / "nevio", tmp_path / "kristian"
    sc.import_all(nevio)
    sc.import_all(kristian)
    for d in AVAILABLE:
        pid = json.loads((d / "snapshot.json").read_text(encoding="utf-8"))["project_id"]
        assert tree_hash(nevio / pid) == tree_hash(kristian / pid) == tree_hash(d / "project")


# --- Test B / C: clones are independent projects -----------------------------------------------------------------------

@pytest.mark.parametrize("showcase", AVAILABLE, ids=[d.name for d in AVAILABLE])
def test_a_clone_is_a_separate_project_and_changing_it_changes_nothing_else(tmp_path, showcase):
    ws = tmp_path / "workspace"
    sc.import_all(ws)
    source_id = json.loads((showcase / "snapshot.json").read_text(encoding="utf-8"))["project_id"]
    canonical, original = tree_hash(showcase / "project"), tree_hash(ws / source_id)

    copy = sc.clone(showcase, ws, "Live Demo Copy")
    new_id = copy["new_project_id"]
    assert new_id == "live-demo-copy" and new_id != source_id
    clone_dir = ws / new_id
    meta = json.loads((clone_dir / "wingman.json").read_text(encoding="utf-8"))
    assert meta["id"] == new_id and meta["name"] == "Live Demo Copy"
    seen = copy["wingman_sees"]
    assert seen["listed_by_wingman"] and seen["requirements"] > 0 and seen["uml_classes"] > 0 and seen["test_files"] > 0
    assert seen["maintenance_changes"] and sum(seen["history_versions"].values()) > 0
    for change in (clone_dir / "maintenance" / "changes").glob("CH-*.json"):
        assert json.loads(change.read_text(encoding="utf-8"))["project_id"] == new_id

    # change the clone (its project metadata), then check that nothing else moved
    meta["budget"] = {"max_usd_per_project": 0.5}
    (clone_dir / "wingman.json").write_text(json.dumps(meta), encoding="utf-8")
    assert tree_hash(showcase / "project") == canonical                       # canonical snapshot unchanged
    assert tree_hash(ws / source_id) == original                              # imported original unchanged
    sc.verify(showcase)

    second = sc.clone(showcase, ws, "Live Demo Copy")                          # a second fresh copy, never a clash
    assert second["new_project_id"] == "live-demo-copy-2"
    from wingman.store import ProjectStore
    ids = [m.id for m in ProjectStore(ws).list()]
    assert len(ids) == len(set(ids)) and {source_id, "live-demo-copy", "live-demo-copy-2"} <= set(ids)


def test_a_clone_name_cannot_escape_the_workspace_or_take_the_source_id(tmp_path):
    ws = tmp_path / "workspace"
    showcase = AVAILABLE[0]
    source_id = json.loads((showcase / "snapshot.json").read_text(encoding="utf-8"))["project_id"]
    evil = sc.clone(showcase, ws, "../../outside")
    assert Path(evil["to"]).resolve().parent == ws.resolve()
    same = sc.clone(showcase, ws, source_id)
    assert same["new_project_id"] != source_id
    with pytest.raises(sc.ShowcaseError):
        sc.clone(showcase, ws, "  ")


# --- Test E: snapshot integrity ----------------------------------------------------------------------------------------

def test_a_changed_file_is_rejected(tmp_path):
    showcase = synthetic_showcase(tmp_path)
    (showcase / "project" / "wingman.json").write_text('{"id": "demo-project", "name": "Changed"}', encoding="utf-8")
    with pytest.raises(sc.ShowcaseError, match="changed: wingman.json"):
        sc.verify(showcase)
    with pytest.raises(sc.ShowcaseError):
        sc.do_import(showcase, tmp_path / "ws", replace=False)
    assert not (tmp_path / "ws" / "demo-project").exists()


def test_a_missing_required_file_is_detected(tmp_path):
    showcase = synthetic_showcase(tmp_path)
    shutil.rmtree(showcase / "project" / ".wingman" / "history")
    with pytest.raises(sc.ShowcaseError, match="missing"):
        sc.verify(showcase)


def test_a_manifest_path_outside_the_project_is_rejected(tmp_path):
    showcase = synthetic_showcase(tmp_path)
    record = json.loads((showcase / "snapshot.json").read_text(encoding="utf-8"))
    record["files"]["../../evil.txt"] = "0" * 64
    (showcase / "snapshot.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(sc.ShowcaseError, match="outside the project folder"):
        sc.verify(showcase)


def test_an_invalid_project_id_is_rejected(tmp_path):
    showcase = synthetic_showcase(tmp_path)
    (showcase / "project" / "wingman.json").write_text('{"id": "../evil"}', encoding="utf-8")
    with pytest.raises(sc.ShowcaseError, match="no valid project id"):
        sc.read_meta(showcase / "project")


def test_a_project_with_a_key_is_never_exported(tmp_path):
    with pytest.raises(sc.ShowcaseError, match="secrets"):
        synthetic_showcase(tmp_path, extra={"app/.env.example": "OPENROUTER_API_KEY=sk-or-v1-" + "a" * 64})


def test_caches_and_runtime_logs_are_left_out(tmp_path):
    showcase = synthetic_showcase(tmp_path, extra={".wingman/llm-cache/x.json": "{}", ".wingman/runtime.jsonl": "{}",
                                                   "app/pkg/__pycache__/m.pyc": "x", "app/.env": "A=1"})
    files = json.loads((showcase / "snapshot.json").read_text(encoding="utf-8"))["files"]
    assert not [f for f in files if "llm-cache" in f or f.endswith(("runtime.jsonl", ".pyc", "/.env"))]


def test_the_canonical_snapshots_verify():
    for showcase in AVAILABLE:
        assert sc.verify(showcase)["files"] > 0


def prepared_template(root: Path) -> Path:
    """An empty, prepared showcase folder as it existed before showcase 3 was filled in: a README with TODO and a
    PENDING box, and placeholder files in project/ and evidence/. Built in a temporary folder, because the real
    03-large-project now holds the finished BlockWorld snapshot."""
    template = root / "03-large-project"
    (template / "project").mkdir(parents=True)
    (template / "evidence").mkdir()
    (template / "README.md").write_text("# Showcase 3 (Large)\n\n> **Status: pending.** TODO: fill in every section and "
                                        "delete this PENDING box.\n", encoding="utf-8")
    (template / "project" / sc.PLACEHOLDER).write_text("Placeholder.\n", encoding="utf-8")
    (template / "evidence" / sc.PLACEHOLDER).write_text("Placeholder.\n", encoding="utf-8")
    return template


def test_export_into_the_prepared_template_tells_the_contributor_what_is_left(tmp_path, monkeypatch):
    template = prepared_template(tmp_path)
    ws = tmp_path / "kristian-ws"
    shutil.copytree(AVAILABLE[0] / "project", ws / json.loads((AVAILABLE[0] / "snapshot.json").read_text(encoding="utf-8"))["project_id"])
    pid = next(ws.iterdir()).name
    sc.export(ws, pid, template, replace=False)          # the placeholder folder is replaced by the project
    assert not (template / "project" / sc.PLACEHOLDER).exists()
    # the overview of a repository in which showcase 3 is still listed as pending
    fake_repo = tmp_path / "repo"
    (fake_repo / "showcases").mkdir(parents=True)
    (fake_repo / "showcases" / "README.md").write_text(
        "| [03 Large](03-large-project/README.md) | - | **pending** | Large | - | - |\n", encoding="utf-8")
    monkeypatch.setattr(sc, "REPO", fake_repo)
    steps = sc.next_steps(template)
    assert any("README.md" in s and "TODO" in s for s in steps)                       # README still has TODO and PENDING
    assert any("Update the row of 03-large-project in showcases/README.md" in s for s in steps)   # overview row is pending
    assert any("Add evidence" in s for s in steps)                                    # only the placeholder is in evidence/
    assert any("showcases/README.md" in s for s in steps) and any("never force-push" in s for s in steps)
    assert sc.verify(template)["verified"] == pid