"""Is the restored project exactly the state immediately before the original maintenance change CH-1? (no AI)

Compares, in the isolated P7 workspace, every application file with the SHA-256 recorded in the code manifest version
CH-1 was based on (CH-1.base_versions.code, read from the ORIGINAL export, not from the restored project), and the
current requirements and design with the versions CH-1 was based on. Writes runs/<run>/p7-reevaluation/restore-check.json.

Usage: python verify_restore.py <run>
"""
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
RUN = sys.argv[1]
PID = f"benchmark-tictactoe-{RUN}"
EXPORT = HERE / "runs" / RUN / "project-export"
LIVE = pathlib.Path(f"C:/Users/nevio/wingman-benchmark-p7/{RUN}/workspace/{PID}")


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def artefact(root, name, version):
    return load(root / ".wingman" / "history" / name / f"{version:04d}.json")


ch1 = load(EXPORT / "maintenance" / "changes" / "CH-1.json")
base = ch1["base_versions"]
manifest = artefact(EXPORT, "code", base["code"])
files = []
for f in manifest["files"]:
    path = LIVE / "app" / f["path"]
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    # the guarded writer records the hash of the text; compare both raw bytes and normalised text
    text_sha = hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest() if path.exists() else None
    files.append({"path": f["path"], "expected": f["sha256"], "matches": f["sha256"] in (sha, text_sha)})


def same(name):
    original = artefact(EXPORT, name, base[name])
    live_versions = sorted((LIVE / ".wingman" / "history" / name).glob("*.json"))
    latest = load(live_versions[-1])
    for k in ("generated_at", "created_at", "updated_at"):
        original.pop(k, None)
        latest.pop(k, None)
    return original == latest


result = {
    "run": RUN, "ch1_base_versions": base,
    "files_checked": len(files), "files_matching": sum(f["matches"] for f in files),
    "mismatches": [f["path"] for f in files if not f["matches"]],
    "requirements_equal_to_pre_ch1": same("requirements"), "design_equal_to_pre_ch1": same("design"),
}
result["authentic_pre_maintenance_state"] = (not result["mismatches"] and result["requirements_equal_to_pre_ch1"]
                                             and result["design_equal_to_pre_ch1"])
out = HERE / "runs" / RUN / "p7-reevaluation" / "restore-check.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
print(json.dumps(result))
