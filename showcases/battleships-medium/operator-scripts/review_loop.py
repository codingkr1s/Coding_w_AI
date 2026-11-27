"""Bounded requirements review loop through Wingman's API: review -> accept one open issue -> review again."""
import json
import sys

from wm import call, wait

PID = "showcase-medium-battleships"
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 4
for n in range(ROUNDS):
    call("POST", f"/projects/{PID}/requirements/review")
    wait(PID)
    d = json.load(open(f"workspace/{PID}/docs/ai_review.json", encoding="utf-8"))
    open_issues = [i for i in d["issues"] if i["status"] == "open"]
    print(f"round {n + 1}: v{d['requirements_version']} {d['status']}: " +
          "; ".join(f"{i['id']} {i['kind']}/{i['severity']} {i['title']}" for i in open_issues))
    if not open_issues:
        break
    order = {"high": 0, "medium": 1, "low": 2}
    issue = sorted(open_issues, key=lambda i: order.get(i["severity"], 3))[0]
    status, out = call("POST", f"/projects/{PID}/requirements/review/issues/{issue['id']}/accept")
    print("  accepted", issue["id"], status, out)
    wait(PID)
