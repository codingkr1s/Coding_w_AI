"""Consistency check: results.json, results.csv, README.md and presentation-table.md show the same numbers; each
document has exactly one comparison table; every relative link resolves; every model's evidence exists and P7
started from the state P1-P6 ended in. Exit code 1 on any problem."""
import csv
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
problems = []
models = json.loads((HERE / "results.json").read_text(encoding="utf-8"))["models"]

# 1. results.json == results.csv (every field, every model)
with (HERE / "results.csv").open(encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
if len(rows) != len(models):
    problems.append("results.csv and results.json list a different number of models")
for m, r in zip(models, rows):
    for k, v in m.items():
        if ("" if v is None else str(v)) != r.get(k):
            problems.append(f"{m['run']}.{k}: json={v!r} csv={r.get(k)!r}")


def tests_after(m):
    return f"{m['generated_tests_passed']}/{m['generated_tests_total']}" if m["generated_tests_total"] else "timed out"


# 2. the tables in README.md and presentation-table.md show exactly these values
expected = {
    "tests": [f"{m['acceptance_passed']}/{m['acceptance_total']}" for m in models],
    "gameplay": [f"{m['gameplay_passed']}/{m['gameplay_total']}" for m in models],
    "maintenance": [f"{m['maintenance_passed']}/{m['maintenance_total']}" for m in models],
    "outcome": [m["maintenance_outcome"] for m in models],
    "p1p6": [f"{m['p1_p6_duration_min']} min" for m in models],
    "p7time": [f"{m['p7_duration_min']} min" for m in models],
    "p7cost": [f"${m['p7_llm_cost_usd']:.2f}" for m in models],
    "cost": [f"${m['total_llm_cost_usd']:.2f}" for m in models],
    "repairs": [str(m["p7_ai_repair_attempts"]) for m in models],
    "gentests": [tests_after(m) for m in models],
}
# (README label, slide label); None = the row is not on that table
labels = {"tests": ("Independent acceptance tests", "Independent tests"), "gameplay": ("Gameplay checks", None),
          "maintenance": ("Maintenance checks", None), "outcome": ("Maintenance outcome", "Maintenance (move counter)"),
          "p1p6": ("P1–P6 duration", "P1–P6 time"), "p7time": ("P7 maintenance duration", "P7 time"),
          "p7cost": ("P7 LLM cost", None), "cost": ("Total LLM cost", "Total LLM cost"),
          "repairs": ("P7 AI repair attempts", "P7 AI repairs"), "gentests": ("Generated tests after P7", None)}
for name in ("README.md", "presentation-table.md"):
    text = (HERE / name).read_text(encoding="utf-8")
    table = [l for l in text.splitlines() if l.startswith("| ") and "---" not in l]
    for key, (readme_label, slide_label) in labels.items():
        label = readme_label if name == "README.md" else slide_label
        if label is None:
            continue
        line = next((l for l in table if l.split("|")[1].strip() == label), None)
        if line is None:
            problems.append(f"{name}: no table row '{label}'")
            continue
        cells = [c.strip().rstrip("*") for c in line.split("|")[2:-1]]
        if cells != expected[key]:
            problems.append(f"{name}: row '{label}' shows {cells}, results.json says {expected[key]}")
    comparisons = sum(1 for l in table if l.split("|")[1].strip() == "Metric")
    if comparisons != 1:
        problems.append(f"{name}: {comparisons} comparison tables (expected exactly 1)")

# 3. every relative link in the Markdown files resolves
for p in HERE.glob("*.md"):
    for target in re.findall(r"\]\(([^)#]+)\)", p.read_text(encoding="utf-8")):
        if not target.startswith("http") and not (p.parent / target).exists():
            problems.append(f"{p.name}: broken link {target}")

# 4. the evidence of every model exists, and P7 started from the state P1-P6 ended in
for m in models:
    d = HERE / "runs" / m["run"]
    for f in ("generation-timeline.jsonl", "maintenance-timeline.jsonl", "acceptance.json", "restore-check.json",
              "project/maintenance/changes/CH-2.json"):
        if not (d / f).exists():
            problems.append(f"{m['run']}: missing {f}")
    if not m["p7_started_from_p1_p6_state"]:
        problems.append(f"{m['run']}: P7 did not start from the state P1-P6 ended in")

print("\n".join(problems) if problems else "consistency check: OK (json = csv = README = slide; links and evidence resolve)")
sys.exit(1 if problems else 0)
