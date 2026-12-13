"""One test-and-repair cycle: force-run the suite (the preflight blocks on the test helper module `_api`), print the counts,
then start a new "Fix failing tests with AI" session and follow it until it pauses or ends."""
import json
import subprocess
import sys

from wm import call, wait

PID = "showcase-medium-battleships"
B = f"/projects/{PID}"
if "--no-run" not in sys.argv:
    call("POST", B + "/tests/run", {"force": True})
    wait(PID)
_, t = call("GET", B + "/tests")
a = t["analysis"]["summary"]
print("RUN", t["counts"], "groups", a.get("groups"), "code v", t["report"]["code_version"], flush=True)
if t["counts"]["failed"] + t["counts"]["error"] == 0:
    print("ALL GREEN")
    sys.exit(0)
if "--no-fix" in sys.argv:
    sys.exit(0)
call("POST", B + "/tests/fix", {})
subprocess.run([sys.executable, "-I", "watch_session.py"])
