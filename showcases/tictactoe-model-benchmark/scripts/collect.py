"""Benchmark results, computed from the recorded evidence only. Writes results.json and results.csv from the same
records (they cannot disagree). A value that is not recorded is null, never estimated.

Sources per model (runs/<model>/):
  generation-timeline.jsonl   P1-P6: every operator step with Wingman's cost and call counter, up to the mark
                              "INITIAL DEVELOPMENT END (cost snapshot)"
  maintenance-timeline.jsonl  P7, between the marks "P7 START ..." and "P7 END ..."
  restore-check.json          P7 started from the exact state P1-P6 ended in
  acceptance.json             the independent acceptance suite A1-A16 after P7
  project/                    the final Wingman project (maintenance change CH-2)
"""
import csv
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
MODELS = {
    "deepseek": ("DeepSeek V4.1 Flash", "deepseek/deepseek-v4.1-flash-1017", "OpenRouter"),
    "gemini-flash": ("Gemini 3 Flash", "gemini-3-flash-preview", "Google Gemini API (direct)"),
    "gemini-pro": ("Gemini 3.1 Pro Preview", "gemini-3.1-pro-preview", "Google Gemini API (direct)"),
}
P1_P6_COMMIT, P7_COMMIT = "e9ba763", "7d9f1a2"


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def mark(timeline, prefix):
    return next(e for e in timeline if e["command"] == "mark" and e["detail"]["mark"].startswith(prefix))


def passed(results, first, last):
    ids = {f"A{i}" for i in range(first, last + 1)}
    return sum(r["result"] == "PASS" for r in results if r["id"] in ids), len(ids)


records = []
for run, (name, model_id, route) in MODELS.items():
    d = HERE / "runs" / run
    gen, p7 = jsonl(d / "generation-timeline.jsonl"), jsonl(d / "maintenance-timeline.jsonl")
    p1_p6_end = mark(gen, "INITIAL DEVELOPMENT END")
    p7_start, p7_end = mark(p7, "P7 START"), mark(p7, "P7 END")
    window = [e for e in p7 if p7_start["ts"] <= e["ts"] <= p7_end["ts"]]
    acceptance = json.loads((d / "acceptance.json").read_text(encoding="utf-8"))["results"]
    gameplay, gameplay_total = passed(acceptance, 1, 12)
    counter, counter_total = passed(acceptance, 13, 16)
    not_executed = sum(r["result"] == "NOT_EXECUTED" for r in acceptance)
    plan = json.loads((d / "project" / "maintenance" / "changes" / "CH-2.json").read_text(encoding="utf-8"))
    fixes = [e for e in window if e["command"] == "fix" and "groups" in e["detail"]]
    tests = [e["detail"]["counts"] for e in window if e["command"] == "tests-run" and e["detail"].get("counts")]
    last = tests[-1]
    ran = last["passed"] + last["failed"] + last["error"]
    p1_p6_cost, p7_cost = p1_p6_end["cost"]["usd"], p7_end["cost"]["usd"] - p7_start["cost"]["usd"]
    records.append({
        "model_name": name, "model_id": model_id, "provider_route": route, "run": run,
        "acceptance_passed": gameplay + counter, "acceptance_total": gameplay_total + counter_total,
        "acceptance_not_executed": not_executed,
        "gameplay_passed": gameplay, "gameplay_total": gameplay_total,
        "maintenance_passed": counter, "maintenance_total": counter_total,
        "maintenance_outcome": "PASS" if counter == counter_total and gameplay == gameplay_total else
                               "PARTIAL" if counter else "FAIL",
        "p1_p6_duration_min": round((p1_p6_end["ts"] - gen[0]["ts"]) / 60, 1),
        "p1_p6_llm_cost_usd": round(p1_p6_cost, 4),
        "p7_duration_min": round((p7_end["ts"] - p7_start["ts"]) / 60, 1),
        "p7_llm_cost_usd": round(p7_cost, 4),
        "p7_llm_calls": p7_end["cost"]["calls"] - p7_start["cost"]["calls"],
        "total_llm_cost_usd": round(p1_p6_cost + p7_cost, 4),
        "p7_ai_repair_attempts": sum(len(g[2]) for e in fixes for g in e["detail"]["groups"]),
        "p7_change_kind": plan["kind"], "p7_requirements_added": plan["requirements_diff"].get("added", []),
        "p7_ui_check": (plan.get("verification") or {}).get("ui_check"),
        "generated_tests_passed": last["passed"] if ran else None,
        "generated_tests_total": ran or None,
        "generated_tests_status": "completed" if ran else "timed out (no results)",
        "p7_started_from_p1_p6_state": json.loads((d / "restore-check.json").read_text(encoding="utf-8"))["authentic_pre_maintenance_state"],
    })

doc = {
    "benchmark": "Tic-Tac-Toe: how much does the model matter in Wingman?",
    "runs_per_model": 1,
    "p1_p6_wingman_commit": P1_P6_COMMIT,
    "p7_wingman_commit": P7_COMMIT,
    "method_note": ("P1-P6 ran on Wingman e9ba763. After a correction in Wingman's maintenance workflow, P7 (maintenance) "
                    "was repeated for all three models in the same way, on Wingman 7d9f1a2, starting from the exact state "
                    "P1-P6 ended in. No application was regenerated."),
    "models": records,
}
(HERE / "results.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
with (HERE / "results.csv").open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=list(records[0]))
    writer.writeheader()
    for r in records:
        writer.writerow({k: ("" if v is None else v) for k, v in r.items()})
for r in records:
    print(f'{r["model_name"]:24} {r["acceptance_passed"]}/{r["acceptance_total"]} {r["maintenance_outcome"]}  '
          f'P1-P6 {r["p1_p6_duration_min"]} min  P7 {r["p7_duration_min"]} min  total ${r["total_llm_cost_usd"]}  '
          f'repairs {r["p7_ai_repair_attempts"]}  tests {r["generated_tests_passed"]}/{r["generated_tests_total"]}')
