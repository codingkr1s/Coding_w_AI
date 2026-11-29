"""Print the repair session's progress until the job stops (polls Wingman's tests endpoint every 10 s)."""
import json
import time
import urllib.request

B = "http://localhost:8030/api/projects/showcase-medium-battleships"
seen = 0
while True:
    p = json.load(urllib.request.urlopen(B))
    t = json.load(urllib.request.urlopen(B + "/tests"))
    s = t.get("repair_session") or {}
    for e in s.get("log", [])[seen:]:
        print(f"{time.strftime('%H:%M:%S', time.localtime(e['ts']))} {e['step']:18} {e['detail'][:200]}", flush=True)
    seen = len(s.get("log", []))
    if not p.get("busy"):
        break
    time.sleep(10)
print("SESSION", s.get("status"), "| before", s.get("before"), "after", s.get("after"), "| diagnoses", s.get("diagnoses"))
for g in s.get("groups", []):
    print(f"  {g['status']:18} {g['title'][:80]} :: " + "; ".join(f"{a['strategy']}->{a['outcome']}" for a in g["attempts"]))
pr = t.get("proposal") or {}
print("PROPOSAL", pr.get("id"), pr.get("status"), pr.get("scope"), list(pr.get("files", {})),
      (pr.get("validation") or {}).get("outcome"), "|", t.get("apply_blocker"))
