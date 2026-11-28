"""Post-fix results from the post-fix evidence only (post-fix-validation/evidence/*). The original results.json is read,
never written: both are put side by side in results-postfix.json / .csv."""
import csv
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
EV = HERE / "post-fix-validation" / "evidence"
orig = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
out = {"original_benchmark_wingman_commit": "e9ba763", "post_fix_wingman_commit": None, "runs": {}}
for run in ("deepseek", "gemini-flash", "gemini-pro"):
    log = json.loads((EV / f"{run}-postfix-log.json").read_text(encoding="utf-8"))
    acc = json.loads((EV / f"{run}-acceptance-postfix.json").read_text(encoding="utf-8"))["results"]
    by = {s["step"]: s for s in log}
    out["post_fix_wingman_commit"] = by["start"]["wingman_commit"]
    first = by["deploy validate (as originally configured)"]
    final = by.get("deploy validate after the repair (automatic)", first)

    def part(ids):
        sel = [a for a in acc if a["id"] in ids]
        return {"passed": sum(a["result"] == "PASS" for a in sel), "failed": sum(a["result"] == "FAIL" for a in sel),
                "not_executed": sum(a["result"] == "NOT_EXECUTED" for a in sel), "total": len(sel)}
    o = orig[run]
    out["runs"][run] = {
        "label": o["label"], "model": o["model"], "project_id": o["project_id"],
        "original": {k: o[k] for k in ("independent_tests_final", "independent_tests_supplementary_wsgi",
                                       "deployment_verified_final", "minutes_full_p1_p7",
                                       "minutes_to_initial_acceptance_protocol_end", "cost_usd_total",
                                       "cost_usd_initial", "cost_usd_maintenance", "repair_attempts",
                                       "maintenance_outcome", "generated_tests_baseline", "generated_tests_final",
                                       "framework")},
        "post_fix": {
            "deploy_as_originally_configured": {"kind": first["kind"], "verified": first["verified"], "outcome": first["outcome"],
                                                "diagnosis": first["diagnosis"]},
            "deterministic_repair": ({"title": by["deterministic repair proposed by Wingman"]["title"],
                                      "ai_needed": by["deterministic repair proposed by Wingman"]["ai_needed"],
                                      "spec_kind": by["deterministic repair proposed by Wingman"]["spec_kind"]}
                                     if "deterministic repair proposed by Wingman" in by else None),
            "deploy_final": {"kind": final["kind"], "verified": final["verified"], "outcome": final["outcome"]},
            "run_and_preview": {"state": by["Run & Preview launch"]["state"], "kind": by["Run & Preview launch"]["kind"]},
            "acceptance_gameplay_A1_A12": part({f"A{i}" for i in range(1, 13)}),
            "acceptance_maintenance_A13_A16": part({f"A{i}" for i in range(13, 17)}),
            "acceptance_all": part({f"A{i}" for i in range(1, 17)}),
            "adapter": by["acceptance suite (frozen, A1-A16)"].get("adapter"),
            "llm_calls_during_validation": by["end"]["llm_calls_during_validation"],
            "app_and_tests_unchanged": by["end"]["app_and_tests_unchanged"],
            "files_compared": by["end"]["files_compared"],
            "validation_minutes": by["end"]["duration_min"],
            "maintenance_feature_verified": part({f"A{i}" for i in range(13, 17)})["passed"] == 4,
        },
    }
(HERE / "post-fix-validation" / "results-postfix.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
rows = [
    ("model", lambda r: r["model"]),
    ("ORIGINAL independent tests (e9ba763)", lambda r: f'{r["original"]["independent_tests_final"]["passed"]}/16 '
     f'({r["original"]["independent_tests_final"]["not_executed"]} not executed)'),
    ("ORIGINAL deployment verified", lambda r: r["original"]["deployment_verified_final"]),
    ("POST-FIX deployment (as configured)", lambda r: f'{r["post_fix"]["deploy_as_originally_configured"]["kind"]}: '
     f'{r["post_fix"]["deploy_as_originally_configured"]["outcome"]}'),
    ("POST-FIX deterministic repair", lambda r: r["post_fix"]["deterministic_repair"]["title"] if r["post_fix"]["deterministic_repair"] else "none needed"),
    ("POST-FIX deployment final", lambda r: f'{r["post_fix"]["deploy_final"]["kind"]}: verified={r["post_fix"]["deploy_final"]["verified"]}'),
    ("POST-FIX gameplay A1-A12", lambda r: "{passed}/12 (failed {failed}, not executed {not_executed})".format(**r["post_fix"]["acceptance_gameplay_A1_A12"])),
    ("POST-FIX maintenance A13-A16", lambda r: "{passed}/4 (failed {failed}, not executed {not_executed})".format(**r["post_fix"]["acceptance_maintenance_A13_A16"])),
    ("POST-FIX independent tests total", lambda r: "{passed}/16".format(**r["post_fix"]["acceptance_all"])),
    ("ORIGINAL P1-P7 duration (min)", lambda r: r["original"]["minutes_full_p1_p7"]),
    ("ORIGINAL LLM cost (USD)", lambda r: r["original"]["cost_usd_total"]),
    ("ORIGINAL AI repair attempts", lambda r: r["original"]["repair_attempts"]),
    ("ORIGINAL maintenance outcome", lambda r: r["original"]["maintenance_outcome"]),
    ("POST-FIX LLM calls", lambda r: r["post_fix"]["llm_calls_during_validation"]),
    ("POST-FIX app and tests unchanged", lambda r: f'{r["post_fix"]["app_and_tests_unchanged"]} ({r["post_fix"]["files_compared"]} files)'),
    ("POST-FIX validation duration (min)", lambda r: r["post_fix"]["validation_minutes"]),
]
with (HERE / "post-fix-validation" / "results-postfix.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["metric"] + list(out["runs"]))
    for name, fn in rows:
        w.writerow([name] + [fn(r) for r in out["runs"].values()])
for name, fn in rows:
    print(f"{name:42}", " | ".join(str(fn(r)) for r in out["runs"].values()))
