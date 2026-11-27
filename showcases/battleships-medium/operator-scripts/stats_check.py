"""After a finished game: the winner has exactly one win, however often results are requested (REQ-30)."""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:18765"
expect = int(sys.argv[1])
gid = json.load(open("play_state.json"))["gid"]
for _ in range(5):
    urllib.request.urlopen(f"{BASE}/api/games/{gid}").read()       # result requested repeatedly (refreshes)
stats = json.load(urllib.request.urlopen(f"{BASE}/api/statistics"))
wins = {p["name"]: p["wins"] for p in stats["players"]}
ok = wins.get("Alice") == expect and "Bob" not in wins
print(("PASS" if ok else "FAIL"), f"statistics after 5 more state requests: {stats} (expected Alice={expect}, no Bob)")
log = json.load(open("stats_log.json")) if len(sys.argv) > 2 else []
log.append({"label": sys.argv[2] if len(sys.argv) > 2 else "game 1", "stats": stats, "expected_alice": expect, "ok": ok})
json.dump(log, open("stats_log.json", "w"), indent=1)
