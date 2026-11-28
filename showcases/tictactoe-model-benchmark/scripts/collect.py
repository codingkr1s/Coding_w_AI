"""Compute the benchmark metrics from the recorded evidence only (timeline.jsonl, acceptance JSON, project exports).
Writes results.json and results.csv. Nothing is estimated; a value that is not recorded is None (N/A)."""
import csv
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
RUNS = {"deepseek": "openrouter:deepseek/deepseek-v4.1-flash-1017",
        "gemini-flash": "gemini:gemini-3-flash-preview",
        "gemini-pro": "gemini:gemini-3.1-pro-preview"}
LABEL = {"deepseek": "DeepSeek V4.1 Flash", "gemini-flash": "Gemini 3 Flash", "gemini-pro": "Gemini 3.1 Pro (replaces 3 Pro)"}


def load_jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def acc(path):
    if not path.exists():
        return None
    r = json.loads(path.read_text(encoding="utf-8"))["results"]
    def part(ids):
        sel = [x for x in r if x["id"] in ids]
        return {"passed": sum(x["result"] == "PASS" for x in sel), "failed": sum(x["result"] == "FAIL" for x in sel),
                "not_executed": sum(x["result"] == "NOT_EXECUTED" for x in sel), "total": len(sel)}
    return {"initial_A1_A12": part({f"A{i}" for i in range(1, 13)}), "maintenance_A13_A16": part({f"A{i}" for i in range(13, 17)}),
            "all": part({f"A{i}" for i in range(1, 17)})}


out = {}
for run, model in RUNS.items():
    d = HERE / "runs" / run
    tl = load_jsonl(d / "timeline.jsonl")
    t0 = tl[0]["ts"]
    def mark_ts(prefix, last=False):
        hits = [e for e in tl if e["command"] == "mark" and e["detail"].get("mark", "").startswith(prefix)]
        return (hits[-1] if last else hits[0]) if hits else None
    acc_marks = [e for e in tl if e["command"] == "mark" and e["detail"].get("mark", "").startswith("ACCEPTANCE initial done")]
    init_end = mark_ts("INITIAL DEVELOPMENT END")
    run_end = mark_ts("RUN END", last=True)
    first_acc = acc_marks[0] if acc_marks else None
    last_acc = acc_marks[-1] if acc_marks else None
    tests = [e for e in tl if e["command"] == "tests-run" and "counts" in e["detail"]]
    counts = [e["detail"]["counts"] for e in tests if e["detail"]["counts"]]   # a run blocked by the preflight has none
    fixes = [e for e in tl if e["command"] == "fix" and "groups" in e["detail"]]
    attempts = sum(len(g[2]) for e in fixes for g in e["detail"]["groups"])
    attempt_outcomes = {}
    for e in fixes:
        for g in e["detail"]["groups"]:
            for a in g[2]:
                attempt_outcomes[a[1]] = attempt_outcomes.get(a[1], 0) + 1
    applies = [e for e in tl if e["command"] == "apply"]
    deploys = [e for e in tl if e["command"] == "deploy-validate" and "deploy_status" in e["detail"]]
    exp = d / "project-export"
    meta = json.loads((exp / "wingman.json").read_text(encoding="utf-8"))
    hist = load_jsonl(exp / ".wingman" / "history.jsonl")
    reqs = json.loads((exp / "docs" / "requirements.json").read_text(encoding="utf-8"))
    design = json.loads((exp / "design" / "model.json").read_text(encoding="utf-8"))
    clar = json.loads((exp / "docs" / "clarifications.json").read_text(encoding="utf-8"))
    manifest = json.loads((exp / "code" / "manifest.json").read_text(encoding="utf-8"))
    design_v1 = json.loads((exp / ".wingman" / "history" / "design" / "0001.json").read_text(encoding="utf-8"))
    src_files = [f["path"] for f in manifest["files"] if f["kind"] == "source"]
    test_files = [f["path"] for f in manifest["files"] if f["kind"] == "test"]
    a_init, a_final = acc(d / "acceptance-initial.json"), acc(d / "acceptance-final.json")
    a_sup = acc(d / "acceptance-supplementary-wsgi.json")
    m = a_final["maintenance_A13_A16"] if a_final else None
    if m is None:
        maint = "NOT REACHED"
    elif m["passed"] == 4 and a_final["initial_A1_A12"]["passed"] == 12:
        maint = "PASS"
    elif m["passed"] > 0:
        maint = "PARTIAL"
    else:
        maint = "FAIL"
    cost_init = init_end["cost"] if init_end else None
    cost_end = run_end["cost"] if run_end else None
    out[run] = {
        "label": LABEL[run], "model": model, "project_id": f"benchmark-tictactoe-{run}",
        "independent_tests_final": a_final["all"] if a_final else None,
        "independent_tests_initial": a_init["initial_A1_A12"] if a_init else None,
        "independent_tests_supplementary_wsgi": a_sup["all"] if a_sup else None,
        "deployment_verified_initial": deploys[0]["detail"]["deploy_status"]["verified"] if deploys else None,
        "deployment_verified_final": deploys[-1]["detail"]["deploy_status"]["verified"] if deploys else None,
        "minutes_to_first_acceptance_result": round((first_acc["ts"] - t0) / 60, 1) if first_acc else None,
        "minutes_to_initial_acceptance_protocol_end": round((last_acc["ts"] - t0) / 60, 1) if last_acc else None,
        "minutes_full_p1_p7": round((run_end["ts"] - t0) / 60, 1) if run_end else None,
        "cost_usd_initial": round(cost_init["usd"], 4) if cost_init else None,
        "cost_usd_total": round(cost_end["usd"], 4) if cost_end else None,
        "cost_usd_maintenance": round(cost_end["usd"] - cost_init["usd"], 4) if cost_init and cost_end else None,
        "llm_calls_total": cost_end["calls"] if cost_end else None,
        "input_tokens_total": cost_end["input_tokens"] if cost_end else None,
        "output_tokens_total": cost_end["output_tokens"] if cost_end else None,
        "repair_attempts": attempts, "repair_attempt_outcomes": attempt_outcomes, "repair_sessions": len(fixes),
        "validated_repairs_applied": len(applies),
        "maintenance_outcome": maint,
        "clarification_rounds": len(clar["rounds"]),
        "clarification_questions": sum(len(r["questions"]) for r in clar["rounds"]),
        "requirements_count": len(reqs["requirements"]),
        "requirements_versions": meta["versions"].get("requirements"),
        "uml_classes_initial": len(design_v1["classes"]), "uml_classes_final": len(design["classes"]),
        "design_versions": meta["versions"].get("design"),
        "source_files": len(src_files), "test_files": len(test_files),
        "generated_tests_baseline": counts[0] if counts else None,
        "generated_tests_final": counts[-1] if counts else None,
        "framework": "Flask (WSGI)" if any("flask" in l.lower() for l in (exp / "app" / "requirements.txt").read_text(encoding="utf-8").splitlines()) else "FastAPI (ASGI)",
        "operator_marks": [e["detail"]["mark"] for e in tl if e["command"] == "mark"],
    }

(HERE / "results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
fields = ["label", "model", "project_id", "independent_tests_final", "independent_tests_initial",
          "independent_tests_supplementary_wsgi", "deployment_verified_initial", "deployment_verified_final",
          "minutes_to_first_acceptance_result", "minutes_to_initial_acceptance_protocol_end", "minutes_full_p1_p7",
          "cost_usd_initial", "cost_usd_maintenance", "cost_usd_total", "llm_calls_total", "input_tokens_total",
          "output_tokens_total", "repair_sessions", "repair_attempts", "validated_repairs_applied", "maintenance_outcome",
          "clarification_rounds", "clarification_questions", "requirements_count", "uml_classes_initial",
          "uml_classes_final", "source_files", "test_files", "generated_tests_baseline", "generated_tests_final", "framework"]
with (HERE / "results.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["metric"] + list(out))
    for k in fields:
        w.writerow([k] + [json.dumps(out[r][k], ensure_ascii=False) if isinstance(out[r][k], (dict, list)) else out[r][k] for r in out])
for r, v in out.items():
    print(f"\n== {r}")
    for k in fields[3:]:
        print(f"  {k}: {v[k]}")
