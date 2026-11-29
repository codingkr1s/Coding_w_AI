"""Operator helper for the Battleships MEDIUM showcase: calls Wingman's own HTTP API (port 8030) only.

Usage: python wm.py GET /path | POST /path '<json>' | PUT /path '<json>' | wait <project> | state <project>
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8030/api"


def call(method, path, body=None):
    data = json.dumps(body if body is not None else {}).encode() if method in ("POST", "PUT") else None
    req = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw and r.headers.get_content_type() == "application/json" else raw[:200])
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:2000]


def wait(pid, limit=3600):
    start = time.time()
    while time.time() - start < limit:
        _, p = call("GET", f"/projects/{pid}")
        if isinstance(p, dict) and not p.get("busy"):
            return p
        time.sleep(3)
    return None


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "wait":
        p = wait(sys.argv[2])
        meta = p.get("meta", p) if p else {}
        print(json.dumps({k: v.get("status") for k, v in meta.get("phases", {}).items()}))
        print("last_failure:", json.dumps(meta.get("last_failure"))[:600])
    else:
        status, out = call(cmd, sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else None)
        print(status)
        print(json.dumps(out, indent=1, ensure_ascii=False)[:int(sys.argv[4]) if len(sys.argv) > 4 else 6000]
              if not isinstance(out, (str, bytes)) else out)
