"""Assisted follow-up driver (human-guided repair of one Gemini Pro test, not a benchmark run): same HTTP calls and
logging as bench_followup.py, on the same isolated instance (port 8064), with its own timeline.

Usage:  python bench_assisted.py gemini-pro <command> [args]   (commands as bench_p7.py, plus  bug <text-file>)
Every command appends to runs/gemini-pro/assisted-followup/timeline.jsonl.
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent.parent
PORTS = {"gemini-pro": 8064}
RUN, CMD = sys.argv[1], sys.argv[2]
ARGS = sys.argv[3:]
BASE = f"http://localhost:{PORTS[RUN]}/api"
PID = f"benchmark-tictactoe-{RUN}"
P = f"/projects/{PID}"
LOG = HERE / "runs" / RUN / "assisted-followup" / "timeline.jsonl"
LOG.parent.mkdir(parents=True, exist_ok=True)


def call(method, path, body=None, timeout=120):
    data = json.dumps(body if body is not None else {}).encode() if method in ("POST", "PUT") else None
    req = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw) if raw else None
            except ValueError:
                return r.status, raw[:300].decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:3000]


def wait(limit=5400):
    t0 = time.time()
    while time.time() - t0 < limit:
        s, p = call("GET", P)
        if isinstance(p, dict) and not p.get("busy"):
            return p
        time.sleep(3)
    return None


def cost():
    s, b = call("GET", P + "/budget")
    return b.get("usage") if isinstance(b, dict) else None


def log(detail):
    entry = {"ts": time.time(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "run": RUN, "command": CMD, "args": ARGS,
             "detail": detail, "cost": cost() if CMD != "create" or detail.get("status") == 201 else None}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(json.dumps(detail, ensure_ascii=False)[:3000])


def phases():
    s, p = call("GET", P)
    meta = p.get("meta", p) if isinstance(p, dict) else {}
    return {k: v.get("status") for k, v in meta.get("phases", {}).items()}, meta.get("last_failure")


def job(method, path, body=None):
    s, out = call(method, path, body)
    p = wait()
    ph, lf = phases()
    log({"status": s, "response": out if not isinstance(out, dict) or len(json.dumps(out)) < 1500 else "(large)",
         "phases": ph, "last_failure": lf})


PROMPT = (HERE / "prompts" / "initial-prompt.txt").read_text(encoding="utf-8").strip()

if CMD == "create":
    s, out = call("POST", "/projects", {"name": PID, "description": PROMPT})
    p = wait()
    ph, lf = phases()
    log({"status": s, "id": out.get("id") if isinstance(out, dict) else out, "phases": ph, "last_failure": lf})
elif CMD == "answers":
    job("POST", P + "/answers", json.loads(pathlib.Path(ARGS[0]).read_text(encoding="utf-8")))
elif CMD == "review-loop":
    rounds = []
    for n in range(2):
        call("POST", P + "/requirements/review")
        wait()
        rev_path = pathlib.Path(f"C:/Users/nevio/wingman-benchmark/{RUN}/workspace/{PID}/docs/ai_review.json")
        review = json.loads(rev_path.read_text(encoding="utf-8")) if rev_path.exists() else {}
        open_ = [i for i in review.get("issues", []) if i.get("status") == "open"]
        sev = {"high": 0, "medium": 1}
        eligible = sorted([i for i in open_ if i.get("severity") in sev], key=lambda i: sev[i["severity"]])
        entry = {"round": n + 1, "status": review.get("status"), "open": [(i["id"], i["kind"], i["severity"], i["title"]) for i in open_]}
        if not eligible:
            rounds.append(entry)
            break
        s, out = call("POST", f"{P}/requirements/review/issues/{eligible[0]['id']}/accept")
        wait()
        entry["accepted"] = [eligible[0]["id"], eligible[0]["title"], s, out]
        rounds.append(entry)
    log({"rounds": rounds})
elif CMD == "approve":
    body = {"phase": ARGS[0]}
    if len(ARGS) > 1:
        body["override_reason"] = ARGS[1]
    job("POST", P + "/approve", body)
elif CMD == "design-chat":
    job("POST", P + "/chat", {"text": ARGS[0]})
elif CMD == "proposal-accept":
    job("POST", f"{P}/design/proposals/{ARGS[0]}/accept")
elif CMD == "design-fix":
    job("POST", P + "/design/fix", {"group_keys": ARGS[0].split(",")})
elif CMD == "code":
    job("POST", P + "/code/generate")
elif CMD == "tests-generate":
    job("POST", P + "/tests/generate")
elif CMD == "tests-run":
    job("POST", P + "/tests/run", {"force": bool(ARGS and ARGS[0] == "force")})
    s, t = call("GET", P + "/tests")
    log({"counts": t.get("counts"), "groups": [g["title"] for g in (t.get("analysis") or {}).get("groups", [])],
         "preflight_ok": (t.get("preflight") or {}).get("ok")})
elif CMD == "fix":
    job("POST", P + "/tests/fix", {})
    s, t = call("GET", P + "/tests")
    rs = t.get("repair_session") or {}
    pr = t.get("proposal") or {}
    log({"session": {k: rs.get(k) for k in ("status", "detail", "diagnoses", "before", "after")},
         "groups": [(g["title"], g["status"], [(a["strategy"], a["outcome"]) for a in g["attempts"]]) for g in rs.get("groups", [])],
         "proposal": {k: pr.get(k) for k in ("id", "status", "classification", "scope", "summary")} | {"files": list((pr.get("files") or {}))},
         "diffs": pr.get("diffs"), "validation": (pr.get("validation") or {}).get("summary")})
elif CMD == "apply":
    job("POST", P + "/proposal/apply", {})
elif CMD == "reject":
    job("POST", P + "/proposal/reject", {})
elif CMD == "deploy-generate":
    job("POST", P + "/deploy/generate", {})
elif CMD == "deploy-validate":
    job("POST", P + "/deploy/validate", {})
    s, d = call("GET", P + "/deploy")
    log({"deploy_status": (d or {}).get("status"), "checks": [(c.get("name"), c.get("status"), c.get("detail", "")[:150])
                                                           for c in ((d or {}).get("report") or {}).get("checks", [])]})
elif CMD == "change":
    text = pathlib.Path(ARGS[0]).read_text(encoding="utf-8").strip()
    s, out = call("POST", P + "/changes", {"kind": "auto", "text": text})
    wait()
    cid = out.get("id") if isinstance(out, dict) else None
    s2, c = call("GET", f"{P}/changes/{cid}")
    log({"status": s, "change": cid, "plan_status": c.get("status"), "kind": c.get("kind"), "understanding": c.get("understanding"),
         "requirements_diff": c.get("requirements_diff"), "design_diff": c.get("design_diff"),
         "unexpected": c.get("unexpected_changes"), "impact_count": len(c.get("impact", [])), "files": c.get("affected_files"),
         "risks": c.get("risks"), "steps": [(x["actor"], x["action"], x["status"]) for x in c.get("steps", [])]})
elif CMD in ("bug", "edit"):
    # Change Studio "Report a bug" (the Tester diagnoses) or "Edit code" (the Developer edits the named file): the
    # developer's own text, kind fixed by the command
    text = pathlib.Path(ARGS[0]).read_text(encoding="utf-8").strip()
    s, out = call("POST", P + "/changes", {"kind": CMD, "text": text})
    wait()
    cid = out.get("id") if isinstance(out, dict) else None
    s2, c = call("GET", f"{P}/changes/{cid}")
    log({"status": s, "change": cid, "plan_status": c.get("status"), "kind": c.get("kind"), "understanding": c.get("understanding"),
         "files": c.get("affected_files"), "code_files": [cc["path"] for cc in c.get("code_changes", [])],
         "diffs": {cc["path"]: cc["diff"] for cc in c.get("code_changes", [])}, "risks": c.get("risks"),
         "steps": [(x["actor"], x["action"], x["status"], x["detail"][:300]) for x in c.get("steps", [])]})
elif CMD in ("change-approve", "change-approve-code"):
    cid = ARGS[0]
    job("POST", f"{P}/changes/{cid}/" + ("approve" if CMD == "change-approve" else "approve-code"), {})
    s, c = call("GET", f"{P}/changes/{cid}")
    log({"change": cid, "plan_status": c.get("status"), "code_files": [cc["path"] for cc in c.get("code_changes", [])],
         "verification": c.get("verification"), "steps": [(x["actor"], x["action"], x["status"], x["detail"][:200]) for x in c.get("steps", [])[-8:]]})
elif CMD == "get":
    s, out = call("GET", P + ARGS[0])
    print(json.dumps(out, indent=1, ensure_ascii=False)[:int(ARGS[1]) if len(ARGS) > 1 else 8000])
    sys.exit(0)
elif CMD == "deploy-repair":
    # P6 rule: apply Wingman's deterministic deployment repair once (only a repair that needs no AI), then validate
    s, d = call("GET", P + "/deploy")
    repair = (((d or {}).get("report") or {}).get("diagnosis") or {}).get("repair") or {}
    if not repair.get("id") or repair.get("ai_needed"):
        log({"repair": None, "reason": "no deterministic repair offered", "diagnosis": ((d or {}).get("report") or {}).get("diagnosis")})
    else:
        job("POST", f"{P}/deploy/repair/{repair['id']}", {})
        log({"repair": repair["id"], "title": repair.get("title"), "spec_kind": repair.get("spec_kind")})
        job("POST", P + "/deploy/validate", {})
        s, d = call("GET", P + "/deploy")
        log({"deploy_status": (d or {}).get("status"), "checks": [(c.get("name"), c.get("status"), c.get("detail", "")[:150])
                                                               for c in ((d or {}).get("report") or {}).get("checks", [])]})
elif CMD == "change-reject":
    s, out = call("POST", f"{P}/changes/{ARGS[0]}/reject", {})
    log({"change": ARGS[0], "status": s, "response": out})
elif CMD == "restore":
    job("POST", f"{P}/changes/{ARGS[0]}/restore", {})
    s, c = call("GET", f"{P}/changes/{ARGS[0]}")
    log({"change": ARGS[0], "plan_status": c.get("status"), "steps": [(x["actor"], x["action"], x["detail"][:300]) for x in c.get("steps", [])[-2:]]})
elif CMD == "mark":
    log({"mark": ARGS[0]})
else:
    raise SystemExit(f"unknown command {CMD}")
