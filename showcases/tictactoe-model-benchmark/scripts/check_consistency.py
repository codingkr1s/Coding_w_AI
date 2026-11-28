"""Consistency audit of the benchmark: one canonical result set, identical in results.json, results.csv, README.md and
presentation-table.md; no superseded results or paths; every relative link resolves. Exit code 1 on any problem."""
import csv
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
problems = []
doc = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
models = doc["models"]

# 1. results.json == results.csv (every field, every model)
with (HERE / "results.csv").open(encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
if len(rows) != len(models):
    problems.append("results.csv and results.json list a different number of models")
for m, r in zip(models, rows):
    for k, v in m.items():
        if ("" if v is None else str(v)) != r.get(k):
            problems.append(f"{m['run']}.{k}: json={v!r} csv={r.get(k)!r}")

# 2. the tables in README.md and presentation-table.md show exactly these values
def tests_after(m):
    return f"{m['p7_generated_tests_passed']}/{m['p7_generated_tests_total']}" if m["p7_generated_tests_total"] else "timed out"


expected = {
    "tests": [f"{m['final_acceptance_passed']}/{m['final_acceptance_total']}" for m in models],
    "gameplay": [f"{m['final_gameplay_passed']}/{m['final_gameplay_total']}" for m in models],
    "maintenance": [f"{m['final_maintenance_passed']}/{m['final_maintenance_total']}" for m in models],
    "outcome": [m["final_maintenance_outcome"] for m in models],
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
    tables = [l for l in text.splitlines() if l.startswith("| ") and "---" not in l]
    for key, (readme_label, slide_label) in labels.items():
        label = readme_label if name == "README.md" else slide_label
        if label is None:
            continue
        line = next((l for l in tables if l.split("|")[1].strip() == label), None)
        if line is None:
            problems.append(f"{name}: no table row '{label}'")
            continue
        cells = [c.strip().rstrip("*") for c in line.split("|")[2:-1]]
        if cells != expected[key]:
            problems.append(f"{name}: row '{label}' shows {cells}, results.json says {expected[key]}")
    comparison_tables = sum(1 for l in tables if l.split("|")[1].strip() in ("Metric",))
    if comparison_tables != 1:
        problems.append(f"{name}: {comparison_tables} comparison tables (expected exactly 1)")

# 3. no superseded results, structure or paths in the documentation and scripts
docs = [p for p in HERE.rglob("*") if p.is_file() and p.suffix in (".md", ".py", ".cjs")
        and "project-export" not in p.parts and p.name != "check_consistency.py"]
for p in docs:
    text = p.read_text(encoding="utf-8")
    for pattern in (r"\b0 ?/ ?16\b", r"post-fix-validation", r"results-summary\.md", r"results-postfix",
                    r"acceptance-(initial|final|supplementary)", r"\| *Not visible *\|"):
        if re.search(pattern, text):
            problems.append(f"{p.relative_to(HERE)}: contains superseded reference /{pattern}/")
if (HERE / "post-fix-validation").exists():
    problems.append("post-fix-validation/ still exists")

# 3b. every final result comes from an authentic pre-maintenance state, with no model call during acceptance
for m in models:
    if not m["p7_pre_maintenance_state_authentic"]:
        problems.append(f"{m['run']}: P7 did not start from the authentic pre-maintenance state")
    if m["final_llm_calls_during_acceptance"] != 0 or m["p7_llm_calls_restore_and_gates"] != 0:
        problems.append(f"{m['run']}: model calls outside the P7 window")

# 4. every relative link in the Markdown files resolves
for p in HERE.glob("*.md"):
    for target in re.findall(r"\]\(([^)#]+)\)", p.read_text(encoding="utf-8")):
        if not target.startswith("http") and not (p.parent / target).exists():
            problems.append(f"{p.name}: broken link {target}")

# 5. the evidence every model record points to exists
for m in models:
    for k, v in m.items():
        if k.startswith("evidence_") and not (HERE / v).exists():
            problems.append(f"{m['run']}: missing evidence {v}")

print("\n".join(problems) if problems else "consistency check: OK (json = csv = README = slide; no superseded "
      "results or paths; links and evidence resolve)")
sys.exit(1 if problems else 0)
