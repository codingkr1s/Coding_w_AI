"""Canonical benchmark results, computed from the recorded evidence only. Writes results.json and results.csv from the
same records (they cannot disagree). Nothing is estimated: a value that is not recorded is null.

Sources per run (runs/<run>/):
  timeline.jsonl            the generation run (P1-P7): timestamps, Wingman's cost/call counter, repair sessions, test runs
  project-export/           the Wingman project as generated (requirements, design, code, tests, history)
  deployment-validation.json  deployment validation of the generated app (Wingman 52de990)
  acceptance.json           the independent acceptance suite (A1-A16) against that deployment
"""
import csv
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
RUNS = {
    "deepseek": ("DeepSeek V4.1 Flash", "deepseek/deepseek-v4.1-flash-1017", "OpenRouter"),
    "gemini-flash": ("Gemini 3 Flash", "gemini-3-flash-preview", "Google Gemini API (direct)"),
    "gemini-pro": ("Gemini 3.1 Pro Preview", "gemini-3.1-pro-preview", "Google Gemini API (direct)"),
}
GENERATION_COMMIT, VALIDATION_COMMIT, P7_COMMIT = "e9ba763", "52de990", "7d9f1a2"


def jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def count(results, ids):
    sel = [r for r in results if r["id"] in ids]
    return (sum(r["result"] == "PASS" for r in sel), sum(r["result"] == "FAIL" for r in sel),
            sum(r["result"] == "NOT_EXECUTED" for r in sel), len(sel))


def p7_reevaluation(run, tl, d):
    """The maintenance re-evaluation (Wingman P7_COMMIT) from runs/<run>/p7-reevaluation/. P1-P6 come from the original
    generation run up to its 'INITIAL DEVELOPMENT END' snapshot: the re-evaluation restored exactly that state (see
    restore-check.json), so original P1-P6 plus re-evaluated P7 describe one consistent development path."""
    p = d / "p7-reevaluation"
    ptl = jsonl(p / "timeline.jsonl")
    marks = {e["detail"]["mark"]: e for e in ptl if e["command"] == "mark"}
    start, end = marks["P7 START (pre-maintenance state restored and verified)"], marks["P7 END (maintenance workflow finished; acceptance follows)"]
    window = [e for e in ptl if start["ts"] <= e["ts"] <= end["ts"]]
    initial_end = next(e for e in tl if e["command"] == "mark" and e["detail"].get("mark") == "INITIAL DEVELOPMENT END (cost snapshot)")
    acc = json.loads((p / "acceptance.json").read_text(encoding="utf-8"))["results"]
    g_pass, g_fail, g_ne, g_total = count(acc, {f"A{i}" for i in range(1, 13)})
    m_pass, m_fail, m_ne, m_total = count(acc, {f"A{i}" for i in range(13, 17)})
    restore = json.loads((p / "restore-check.json").read_text(encoding="utf-8"))
    run_log = json.loads((p / "acceptance-run.json").read_text(encoding="utf-8"))
    plan = json.loads((p / "project-export" / "maintenance" / "changes" / "CH-2.json").read_text(encoding="utf-8"))
    fixes = [e for e in window if e["command"] == "fix" and "groups" in e["detail"]]
    tests = [e["detail"]["counts"] for e in window if e["command"] == "tests-run" and e["detail"].get("counts")]
    last = tests[-1] if tests else None
    ran = last and (last["passed"] + last["failed"] + last["error"])
    # protocol 7: PASS = A13-A16 and A1-A12 pass; PARTIAL = some of A13-A16, or the counter works but gameplay regressed
    outcome = "PASS" if m_pass == m_total and g_pass == g_total else "PARTIAL" if m_pass else "FAIL"
    pre_cost, p7_cost = initial_end["cost"]["usd"], end["cost"]["usd"] - start["cost"]["usd"]
    return {
        "p7_wingman_commit": P7_COMMIT,
        "p7_pre_maintenance_state_authentic": restore["authentic_pre_maintenance_state"],
        "p7_change_kind": plan["kind"], "p7_change_status": plan["status"],
        "p7_requirements_added": plan["requirements_diff"].get("added", []),
        "p7_ui_check": (plan.get("verification") or {}).get("ui_check"),
        "p7_tests_written_for": plan["tests_to_write"] if plan.get("tests_written") else [],
        "p7_duration_min": round((end["ts"] - start["ts"]) / 60, 1),
        "p7_llm_cost_usd": round(p7_cost, 4),
        "p7_llm_calls": end["cost"]["calls"] - start["cost"]["calls"],
        "p7_llm_calls_restore_and_gates": start["cost"]["calls"] - ptl[0]["cost"]["calls"],
        "p7_ai_repair_sessions": len(fixes),
        "p7_ai_repair_attempts": sum(len(g[2]) for e in fixes for g in e["detail"]["groups"]),
        "p7_generated_tests_passed": last["passed"] if ran else None,
        "p7_generated_tests_total": ran or None,
        "p7_generated_tests_status": "completed" if ran else "timed out (no results)",
        "final_acceptance_passed": g_pass + m_pass, "final_acceptance_total": g_total + m_total,
        "final_acceptance_not_executable": g_ne + m_ne,
        "final_gameplay_passed": g_pass, "final_gameplay_total": g_total,
        "final_maintenance_passed": m_pass, "final_maintenance_total": m_total,
        "final_maintenance_outcome": outcome,
        "final_llm_calls_during_acceptance": run_log[-1]["llm_calls_during_acceptance"],
        "p1_p6_duration_min": round((initial_end["ts"] - tl[0]["ts"]) / 60, 1),
        "p1_p6_llm_cost_usd": round(pre_cost, 4),
        "total_llm_cost_usd": round(pre_cost + p7_cost, 4),
        "evidence_p7_timeline": f"runs/{run}/p7-reevaluation/timeline.jsonl",
        "evidence_p7_acceptance": f"runs/{run}/p7-reevaluation/acceptance.json",
        "evidence_p7_restore": f"runs/{run}/p7-reevaluation/restore-check.json",
        "evidence_p7_project": f"runs/{run}/p7-reevaluation/project-export/",
    }


records = []
for run, (name, model_id, route) in RUNS.items():
    d = HERE / "runs" / run
    tl = jsonl(d / "timeline.jsonl")
    end = next(e for e in reversed(tl) if e["command"] == "mark" and e["detail"].get("mark") == "RUN END")
    tests = [e["detail"]["counts"] for e in tl if e["command"] == "tests-run" and e["detail"].get("counts")]
    fixes = [e for e in tl if e["command"] == "fix" and "groups" in e["detail"]]
    attempts = sum(len(g[2]) for e in fixes for g in e["detail"]["groups"])
    exp = d / "project-export"
    design = json.loads((exp / "design" / "model.json").read_text(encoding="utf-8"))
    reqs = json.loads((exp / "docs" / "requirements.json").read_text(encoding="utf-8"))
    acc = json.loads((d / "acceptance.json").read_text(encoding="utf-8"))["results"]
    val = {s["step"]: s for s in json.loads((d / "deployment-validation.json").read_text(encoding="utf-8"))}
    final_deploy = val.get("deploy validate after the repair (automatic)", val["deploy validate (as originally configured)"])
    g_pass, g_fail, g_ne, g_total = count(acc, {f"A{i}" for i in range(1, 13)})
    m_pass, m_fail, m_ne, m_total = count(acc, {f"A{i}" for i in range(13, 17)})
    final_tests = tests[-1] if tests else None
    records.append({
        "model_name": name, "model_id": model_id, "provider_route": route, "run": run,
        "project_id": f"benchmark-tictactoe-{run}",
        "acceptance_passed": g_pass + m_pass, "acceptance_total": g_total + m_total,
        "acceptance_failed": g_fail + m_fail, "acceptance_not_executable": g_ne + m_ne,
        "gameplay_passed": g_pass, "gameplay_total": g_total,
        "maintenance_passed": m_pass, "maintenance_total": m_total, "maintenance_not_executable": m_ne,
        "maintenance_functionality": "works" if m_pass == m_total else "not visible" if m_ne == m_total else "partial",
        "p1_p7_duration_min": round((end["ts"] - tl[0]["ts"]) / 60, 1),
        "llm_cost_usd": round(end["cost"]["usd"], 4),
        "llm_calls": end["cost"]["calls"],
        "input_tokens": end["cost"]["input_tokens"], "output_tokens": end["cost"]["output_tokens"],
        "ai_repair_attempts": attempts,
        "ai_repair_note": ("the generated test suite never completed (a test calls an endless loop), so no repair could "
                           "start" if run == "gemini-pro" else None),
        "generated_tests_passed": final_tests["passed"] if final_tests and final_tests["passed"] + final_tests["failed"] + final_tests["error"] else None,
        "generated_tests_total": (final_tests["passed"] + final_tests["failed"] + final_tests["error"]) if final_tests and final_tests["passed"] + final_tests["failed"] + final_tests["error"] else None,
        "generated_tests_status": ("completed" if final_tests and sum(final_tests.values()) else "timed out (no results)"),
        "deployment_verified": final_deploy["verified"],
        "deployment_runtime": final_deploy["kind"],
        "framework": "Flask (WSGI)" if final_deploy["kind"] == "wsgi" else "FastAPI (ASGI)",
        "uml_classes": len(design["classes"]), "requirements": len(reqs["requirements"]),
        "llm_calls_during_validation": val["end"]["llm_calls_during_validation"],
        "app_and_tests_unchanged": val["end"]["app_and_tests_unchanged"],
        "evidence_acceptance": f"runs/{run}/acceptance.json",
        "evidence_deployment": f"runs/{run}/deployment-validation.json",
        "evidence_generation": f"runs/{run}/timeline.jsonl",
        "evidence_project": f"runs/{run}/project-export/",
    })
    records[-1].update(p7_reevaluation(run, tl, d))

doc = {
    "benchmark": "Tic-Tac-Toe: how much does the model matter in Wingman?",
    "runs_per_model": 1,
    "generation_wingman_commit": GENERATION_COMMIT,
    "acceptance_validation_wingman_commit": VALIDATION_COMMIT,
    "p7_reevaluation_wingman_commit": P7_COMMIT,
    "method_note": ("The independent acceptance results were obtained by revalidating the original, unchanged generated "
                    "applications after correcting a shared WSGI deployment compatibility issue in Wingman. No "
                    "applications were regenerated and no additional model calls were made. Duration, cost and repair "
                    "attempts come from the original generation runs."),
    "models": records,
}
(HERE / "results.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
with (HERE / "results.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(records[0]))
    w.writeheader()
    for r in records:
        w.writerow({k: ("" if v is None else v) for k, v in r.items()})
for r in records:
    print(f'{r["model_name"]:24} FINAL {r["final_acceptance_passed"]}/{r["final_acceptance_total"]} ({r["final_maintenance_outcome"]})'
          f'  P1-P6 {r["p1_p6_duration_min"]} min ${r["p1_p6_llm_cost_usd"]}  P7 {r["p7_duration_min"]} min ${r["p7_llm_cost_usd"]}'
          f' calls {r["p7_llm_calls"]} repairs {r["p7_ai_repair_attempts"]}  total ${r["total_llm_cost_usd"]}  {r["p7_change_kind"]}'
          f' {r["p7_change_status"]} ui={r["p7_ui_check"]} reqs={r["p7_requirements_added"]} tests={r["p7_generated_tests_passed"]}/{r["p7_generated_tests_total"]}'
          f' authentic={r["p7_pre_maintenance_state_authentic"]}')
    print("  original:",f'{r["model_name"]:24} {r["acceptance_passed"]}/{r["acceptance_total"]}  gameplay {r["gameplay_passed"]}/{r["gameplay_total"]}'
          f'  maintenance {r["maintenance_passed"]}/{r["maintenance_total"]} (n/e {r["maintenance_not_executable"]})'
          f'  {r["p1_p7_duration_min"]} min  ${r["llm_cost_usd"]}  calls {r["llm_calls"]}  repairs {r["ai_repair_attempts"]}'
          f'  {r["maintenance_functionality"]}  deploy={r["deployment_verified"]} ({r["deployment_runtime"]})'
          f'  gen-tests {r["generated_tests_passed"]}/{r["generated_tests_total"]} [{r["generated_tests_status"]}]')
