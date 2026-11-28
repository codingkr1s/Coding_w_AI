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
GENERATION_COMMIT, VALIDATION_COMMIT = "e9ba763", "52de990"


def jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def count(results, ids):
    sel = [r for r in results if r["id"] in ids]
    return (sum(r["result"] == "PASS" for r in sel), sum(r["result"] == "FAIL" for r in sel),
            sum(r["result"] == "NOT_EXECUTED" for r in sel), len(sel))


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

doc = {
    "benchmark": "Tic-Tac-Toe: how much does the model matter in Wingman?",
    "runs_per_model": 1,
    "generation_wingman_commit": GENERATION_COMMIT,
    "acceptance_validation_wingman_commit": VALIDATION_COMMIT,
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
    print(f'{r["model_name"]:24} {r["acceptance_passed"]}/{r["acceptance_total"]}  gameplay {r["gameplay_passed"]}/{r["gameplay_total"]}'
          f'  maintenance {r["maintenance_passed"]}/{r["maintenance_total"]} (n/e {r["maintenance_not_executable"]})'
          f'  {r["p1_p7_duration_min"]} min  ${r["llm_cost_usd"]}  calls {r["llm_calls"]}  repairs {r["ai_repair_attempts"]}'
          f'  {r["maintenance_functionality"]}  deploy={r["deployment_verified"]} ({r["deployment_runtime"]})'
          f'  gen-tests {r["generated_tests_passed"]}/{r["generated_tests_total"]} [{r["generated_tests_status"]}]')
