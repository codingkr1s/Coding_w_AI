"""Pretty-print the output of `bench.py <run> fix` (session, groups, proposal, diffs) from stdin."""
import json
import sys

for line in sys.stdin:
    try:
        d = json.loads(line)
    except ValueError:
        print(line[:300].rstrip())
        continue
    if "session" in d:
        print("SESSION", d["session"])
        for g in d["groups"]:
            print("  GROUP", g)
        print("PROPOSAL", d["proposal"])
        print("VALIDATION", d["validation"])
        for p, df in (d.get("diffs") or {}).items():
            print("---", p)
            print(df[:3500])
    else:
        print(json.dumps(d)[:300])
