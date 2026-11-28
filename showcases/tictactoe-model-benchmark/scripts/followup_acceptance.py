"""Independent acceptance (frozen suite A1-A16) after the Gemini Pro test-suite follow-up. No LLM call.
(Copy of p7_acceptance.py with its own port and output folder, so the P7 evidence is never overwritten.)

Same mechanics as validate_deployment.py: Wingman's Run & Preview starts the application, the frozen acceptance suite
plays it in a headless browser (same per-run adapter as before). Outputs go to runs/<run>/p7-reevaluation/.

Usage: python followup_acceptance.py gemini-pro   (follow-up instance on port 8064)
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
PORT = {"gemini-pro": 8064}[RUN]
BASE = f"http://localhost:{PORT}/api/projects/{PID}"
HERE = pathlib.Path(__file__).resolve().parent.parent
OUT = HERE / "runs" / RUN / "followup-test-repair"
APP = pathlib.Path(f"C:/Users/nevio/wingman-gemini-pro-followup/workspace/{PID}/app")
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


def step(name, **detail):
    entry = {"ts": time.time(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "step": name, **detail}
    log.append(entry)
    print(json.dumps(entry, ensure_ascii=True), flush=True)


def hashes():
    return {str(p.relative_to(APP)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(APP.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}


t0 = time.time()
before = hashes()
_, b = call("GET", "/budget")
calls_before = b["usage"]["calls"]
s, _ = call("POST", "/runtime/launch")
sess = {}
for _ in range(240):
    _, rt = call("GET", "/runtime")
    sess = (rt or {}).get("session") or {}
    if sess.get("state") in ("running", "failed", "exited", "stopped"):
        break
    time.sleep(2)
url, sid = sess.get("url"), sess.get("session_id")
step("Run & Preview launch", http=s, state=sess.get("state"), kind=sess.get("kind"), url=url, error=(sess.get("error") or "")[:300])
if url and sess.get("state") == "running":
    adapter = HERE / "runs" / RUN / "adapter.json"
    args = ["node", str(HERE / "scripts" / "acceptance.cjs"), url, str(OUT / "acceptance.json")] + \
        ([str(adapter)] if adapter.exists() else []) + ["--phase=all"]
    res = subprocess.run(args, capture_output=True, text=True, timeout=600)
    step("acceptance suite (frozen, A1-A16)", adapter=str(adapter.relative_to(HERE)) if adapter.exists() else None,
         summary=res.stdout.strip().splitlines()[-1] if res.stdout.strip() else res.stderr[-400:])
    (OUT / "acceptance-output.txt").write_text(res.stdout + res.stderr, encoding="utf-8")
    _, logs = call("GET", f"/runtime/{sid}/logs")
    (OUT / "runtime-logs.json").write_text(json.dumps(logs, indent=1)[:200000], encoding="utf-8")
    call("POST", f"/runtime/{sid}/stop")
else:
    step("acceptance suite not run", reason="the application was not running")
_, b = call("GET", "/budget")
after = hashes()
step("end", llm_calls_during_acceptance=b["usage"]["calls"] - calls_before, app_unchanged_by_acceptance=before == after,
     app_file_hashes=after, duration_min=round((time.time() - t0) / 60, 2))
(OUT / "acceptance-run.json").write_text(json.dumps(log, indent=1, ensure_ascii=False), encoding="utf-8")
