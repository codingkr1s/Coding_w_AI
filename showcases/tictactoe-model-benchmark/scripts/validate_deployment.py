"""Deployment validation and independent acceptance of a run's generated application (no regeneration, no LLM call).

For one run: Wingman's deterministic deployment validation -> (only if Wingman diagnoses a server mismatch) its
deterministic deployment repair -> Wingman's Run & Preview starts the application -> the frozen acceptance suite
plays it in a browser. Application sources and tests are hashed before and after to prove they were not changed.

Usage: python validate_deployment.py <run>   (Wingman instance on port 8051 whose workspace holds a copy of
       runs/<run>/project-export; outputs go to runs/<run>/)
"""
import hashlib
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

RUN = sys.argv[1]
PID = f"benchmark-tictactoe-{RUN}"
BASE = f"http://localhost:8051/api/projects/{PID}"
HERE = pathlib.Path(__file__).resolve().parent.parent
OUT = HERE / "runs" / RUN
APP = pathlib.Path(f"C:/Users/nevio/wingman-benchmark-postfix/workspace/{PID}/app")
DEPLOY_FILES = {"Dockerfile", "docker-compose.yml", ".env.example", ".dockerignore", "run.sh", "run.ps1"}
log = []


def call(method, path, body=None, timeout=120):
    data = json.dumps(body or {}).encode() if method == "POST" else None
    req = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:2000]


def wait(limit=1800):
    t0 = time.time()
    while time.time() - t0 < limit:
        _, p = call("GET", "")
        if isinstance(p, dict) and not p.get("busy"):
            return
        time.sleep(2)


def step(name, **detail):
    entry = {"ts": time.time(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "step": name, **detail}
    log.append(entry)
    print(json.dumps(entry, ensure_ascii=True), flush=True)


def hashes():
    return {str(p.relative_to(APP)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(APP.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p.name not in DEPLOY_FILES}


def deploy_state():
    _, d = call("GET", "/deploy")
    r = (d or {}).get("report") or {}
    return {"status": (d or {}).get("status"), "kind": (r.get("spec") or {}).get("kind"), "verified": r.get("verified"),
            "outcome": r.get("outcome"), "checks": [(c["name"], c["status"], c.get("detail", "")[:220]) for c in r.get("checks", [])],
            "diagnosis": {k: (r.get("diagnosis") or {}).get(k) for k in ("cause", "confidence", "title")} if r.get("diagnosis") else None,
            "repair_id": ((r.get("diagnosis") or {}).get("repair") or {}).get("id")}


t0 = time.time()
before = hashes()
_, b = call("GET", "/budget")
calls_before = b["usage"]["calls"]
step("start", wingman_commit=subprocess.run(["git", "-C", str(HERE.parent.parent), "rev-parse", "--short", "HEAD"],
                                            capture_output=True, text=True).stdout.strip(), llm_calls_before=calls_before)

call("POST", "/deploy/validate")
wait()
state = deploy_state()
step("deploy validate (as originally configured)", **state)
if not state["verified"] and state["diagnosis"] and state["diagnosis"]["cause"] == "server_mismatch" and state["repair_id"]:
    _, d = call("GET", "/deploy")
    repair = d["report"]["diagnosis"]["repair"]
    step("deterministic repair proposed by Wingman", repair_id=repair["id"], title=repair["title"], diffs=repair["diffs"],
         spec_kind=repair.get("spec_kind"), ai_needed=repair.get("ai_needed"))
    call("POST", f"/deploy/repair/{repair['id']}")
    wait()
    state = deploy_state()
    step("deploy validate after the repair (automatic)", **state)

s, launched = call("POST", "/runtime/launch")
url, sid = None, None
for _ in range(240):
    _, rt = call("GET", "/runtime")
    sess = (rt or {}).get("session") or {}
    if sess.get("state") in ("running", "failed", "exited", "stopped"):
        break
    time.sleep(2)
url, sid = sess.get("url"), sess.get("session_id")
step("Run & Preview launch", http=s, state=sess.get("state"), kind=sess.get("kind"), url=url,
     error=(sess.get("error") or "")[:300])

acc_file = OUT / "acceptance.json"
if url and sess.get("state") == "running":
    adapter = HERE / "runs" / RUN / "adapter.json"
    args = ["node", str(HERE / "scripts" / "acceptance.cjs"), url, str(acc_file)] + ([str(adapter)] if adapter.exists() else []) + ["--phase=all"]
    res = subprocess.run(args, capture_output=True, text=True, timeout=600)
    step("acceptance suite (frozen, A1-A16)", adapter=str(adapter.relative_to(HERE)) if adapter.exists() else None,
         summary=res.stdout.strip().splitlines()[-1] if res.stdout.strip() else res.stderr[-400:])
    (OUT / "acceptance-output.txt").write_text(res.stdout + res.stderr, encoding="utf-8")
    _, logs = call("GET", f"/runtime/{sid}/logs")
    (OUT / "runtime-logs.json").write_text(json.dumps(logs, indent=1)[:200000], encoding="utf-8")
    call("POST", f"/runtime/{sid}/stop")
else:
    step("acceptance suite not run", reason="the application was not running")

after = hashes()
_, b = call("GET", "/budget")
step("end", llm_calls_after=b["usage"]["calls"], llm_calls_during_validation=b["usage"]["calls"] - calls_before,
     app_and_tests_unchanged=before == after, files_compared=len(before),
     changed=[p for p in set(before) | set(after) if before.get(p) != after.get(p)],
     duration_min=round((time.time() - t0) / 60, 2))
(OUT / "deployment-validation.json").write_text(json.dumps(log, indent=1, ensure_ascii=False), encoding="utf-8")
