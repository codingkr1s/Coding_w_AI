"""Submit one Change Studio request, wait for its analysis, print the plan and its diff (nothing is applied).
Usage: python change.py <kind> <file> <text>   |   python change.py --approve-code CH-n   |   python change.py --show CH-n"""
import json
import sys

from wm import call, wait

PID = "showcase-medium-battleships"
B = f"/projects/{PID}"


def show(cid):
    _, c = call("GET", f"{B}/changes/{cid}")
    print(cid, c["kind"], c["status"], "| blocker:", c.get("blocker"), "| understanding:", (c.get("understanding") or "")[:600])
    for cc in c.get("code_changes", []):
        print("---", cc["path"], cc.get("category"), cc.get("flags"))
        print(cc["diff"][:5000])
    v = c.get("verification")
    if v:
        print("verification:", {k: v.get(k) for k in ("tests_ran", "passed", "failed", "failing_tests", "note", "evidence")})
    for s in c.get("steps", [])[-6:]:
        print("  step", s["actor"], s["action"], s["status"], s["detail"][:200])


if sys.argv[1] == "--approve-code":
    print(call("POST", f"{B}/changes/{sys.argv[2]}/approve-code"))
    wait(PID)
    show(sys.argv[2])
elif sys.argv[1] == "--show":
    show(sys.argv[2])
else:
    status, c = call("POST", f"{B}/changes", {"kind": sys.argv[1], "file": sys.argv[2], "text": sys.argv[3]})
    print(status)
    wait(PID)
    show(c["id"])
