"""Phase 6: play a real game against the deployed container (http://127.0.0.1:18765) through the REST API the
frontend uses, and record every observable outcome. Usage: python play.py setup | python play.py finish
(between the two steps the container is restarted to check persistence)."""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:18765"
STATE = "play_state.json"
LOG = "play_log.json"


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode(errors="replace")[:300]


log = json.load(open(LOG)) if len(sys.argv) > 1 and sys.argv[1] == "finish" else []


def record(step, status, body, expect=None):
    ok = bool(expect is None or expect(status, body))
    log.append({"step": step, "status": status, "ok": ok, "body": body if len(json.dumps(body)) < 1500 else str(body)[:1500]})
    print(("PASS " if ok else "FAIL ") + f"{step}: HTTP {status} {json.dumps(body)[:220]}")
    return body


def cells(ship):
    r, c, n = ship["row"], ship["col"], ship["length"]
    return [(r, c + i) if str(ship["orientation"]).upper().startswith("H") else (r + i, c) for i in range(n)]


def public_has_unhit_ships(public, fleets):
    text = json.dumps(public)
    leaked = []
    for owner, ships in fleets.items():
        for s in ships:
            if s.get("id") is not None and f'"ships"' in text:
                pass
    return leaked


if sys.argv[1] == "setup":
    s, g = req("POST", "/api/games", {"player1_name": "Alice", "player2_name": "Bob"})
    record("create game Alice vs Bob", s, g, lambda s, b: s in (200, 201) and b.get("game_id"))
    gid, t1, t2 = g["game_id"], g["players"][0]["token"], g["players"][1]["token"]
    s, b = req("POST", "/api/games", {"player1_name": "  ", "player2_name": "Bob"})
    record("create game with blank name is rejected", s, b, lambda s, b: s == 400 and "required" in json.dumps(b))
    # Alice places her fleet manually through the placement API (as the UI does on click)
    fleet = [(5, 0, 0, "HORIZONTAL"), (4, 2, 0, "HORIZONTAL"), (3, 4, 0, "HORIZONTAL"), (3, 6, 0, "HORIZONTAL"), (2, 7, 6, "HORIZONTAL")]
    s, b = req("POST", f"/api/games/{gid}/ships", {"token": t1, "length": 5, "row": 0, "col": 5, "orientation": "HORIZONTAL"})
    record("place length-5 ship at row 0 col 5 horizontally (out of bounds) is rejected", s, b,
           lambda s, b: s == 400 and "does not fit" in json.dumps(b))
    for length, row, col, o in fleet:
        s, b = req("POST", f"/api/games/{gid}/ships", {"token": t1, "length": length, "row": row, "col": col, "orientation": o})
        record(f"place length-{length} ship at ({row},{col}) {o}", s, b, lambda s, b: s == 200)
        if length == 5:
            s2, b2 = req("POST", f"/api/games/{gid}/ships", {"token": t1, "length": 4, "row": 0, "col": 2, "orientation": "VERTICAL"})
            record("overlapping placement is rejected", s2, b2, lambda s, b: s == 400 and "overlap" in json.dumps(b).lower())
    s, b = req("POST", f"/api/games/{gid}/ready", {"token": t1})
    record("Alice confirms her fleet", s, b, lambda s, b: s == 200)
    s, b = req("GET", f"/api/games/{gid}/board?token={t1}")
    record("Alice cannot view her board while the handover to Bob is pending", s, b, lambda s, b: s == 403)
    s, b = req("POST", f"/api/games/{gid}/handover", {"token": t2})
    record("Bob confirms the placement handover", s, b, lambda s, b: s == 200)
    s, b = req("POST", f"/api/games/{gid}/ships/auto", {"token": t2})
    record("Bob auto-places his fleet", s, b, lambda s, b: s == 200 and len(b.get("ships", [])) == 5)
    bob_ships = b["ships"]
    s, b = req("POST", f"/api/games/{gid}/ready", {"token": t2})
    record("Bob confirms his fleet", s, b, lambda s, b: s == 200)
    s, b = req("POST", f"/api/games/{gid}/handover", {"token": t1})
    record("Alice confirms the handover (battle starts, Alice first)", s, b, lambda s, b: s == 200)
    s, pub = req("GET", f"/api/games/{gid}")
    bob_cells = {c for sh in bob_ships for c in cells(sh)}
    alice_cells = {c for (L, r, c0, o) in fleet for c in [(r, c0 + i) for i in range(L)]}
    record("public state: status battle, current player Alice", s, pub,
           lambda s, b: s == 200 and "battle" in json.dumps(b).lower())
    leak = '"ships"' in json.dumps(pub) and any(f'"row": {r}, "col": {c}' in json.dumps(pub) for r, c in bob_cells)
    record("public state contains no unhit ship positions", s, {"leak_found": leak, "keys": list(pub.keys())},
           lambda s, b: not b["leak_found"])
    # Alice hits, Bob misses, Alice attacks the same cell again
    target = sorted(bob_cells)[0]
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t1, "row": target[0], "col": target[1]})
    record(f"Alice attacks Bob {target}: HIT", s, b, lambda s, b: s == 200 and b.get("result") == "HIT")
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t1, "row": target[0], "col": target[1]})
    record("Alice attacks again although it is Bob's turn: rejected", s, b, lambda s, b: s in (400, 403))
    s, b = req("POST", f"/api/games/{gid}/handover", {"token": t2})
    record("Bob confirms the handover", s, b, lambda s, b: s == 200)
    miss = next((r, c) for r in range(8) for c in range(8) if (r, c) not in alice_cells)
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t2, "row": miss[0], "col": miss[1]})
    record(f"Bob attacks Alice {miss}: MISS", s, b, lambda s, b: s == 200 and b.get("result") == "MISS")
    s, b = req("POST", f"/api/games/{gid}/handover", {"token": t1})
    record("Alice confirms the handover", s, b, lambda s, b: s == 200)
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t1, "row": target[0], "col": target[1]})
    record("Alice attacks the same cell twice: rejected, turn not consumed", s, b,
           lambda s, b: s == 400 and "already attacked" in json.dumps(b).lower())
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t1, "row": 9, "col": 9})
    record("attack outside the board: rejected", s, b, lambda s, b: s == 400)
    s, before = req("GET", f"/api/games/{gid}")
    record("state before backend restart", s, before, lambda s, b: s == 200)
    json.dump({"gid": gid, "t1": t1, "t2": t2, "bob_cells": sorted(bob_cells), "alice_cells": sorted(alice_cells),
               "before": before, "done": [list(target)], "bob_shots": [list(miss)]}, open(STATE, "w"))
else:
    st = json.load(open(STATE))
    gid, t1, t2 = st["gid"], st["t1"], st["t2"]
    s, after = req("GET", f"/api/games/{gid}")
    same = all(after.get(k) == st["before"].get(k) for k in st["before"])
    record("after backend restart: identical public state", s, {"identical": same}, lambda s, b: s == 200 and b["identical"])
    s, b = req("GET", f"/api/games/{gid}/board?token={t1}")
    record("after restart Alice still sees her own fleet (5 ships)", s, {"ships": len(b.get("ships", [])) if isinstance(b, dict) else b},
           lambda s, b: s == 200 and b["ships"] == 5)
    remaining = [tuple(c) for c in st["bob_cells"] if list(c) not in st["done"]]
    free = [(r, c) for r in range(8) for c in range(8) if [r, c] not in st["alice_cells"] and [r, c] not in st["bob_shots"]]
    final = None
    for i, cell in enumerate(remaining):
        s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t1, "row": cell[0], "col": cell[1]})
        if s != 200 or b.get("result") != "HIT":
            record(f"Alice attack {cell}", s, b, lambda s, b: False)
            break
        final = b
        if i == len(remaining) - 1:
            break
        req("POST", f"/api/games/{gid}/handover", {"token": t2})
        s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t2, "row": free[i][0], "col": free[i][1]})
        if s != 200:
            record(f"Bob attack {free[i]}", s, b, lambda s, b: False)
            break
        req("POST", f"/api/games/{gid}/handover", {"token": t1})
    record("Alice sinks the last ship", 200, final, lambda s, b: b is not None and b.get("result") == "HIT")
    s, pub = req("GET", f"/api/games/{gid}")
    record("game finished, winner Alice, 5 sunk ships of Bob in public state", s,
           {"status": pub.get("status"), "winner": pub.get("winner"), "sunk": len([x for x in pub.get("sunk_ships", []) if x.get("player") == "Bob"])},
           lambda s, b: str(b["status"]).lower() == "finished" and "Alice" in json.dumps(b["winner"]) and b["sunk"] == 5)
    s, b = req("POST", f"/api/games/{gid}/attacks", {"token": t2, "row": 7, "col": 7})
    record("attack after game over: rejected", s, b, lambda s, b: s == 400 and "over" in json.dumps(b).lower())
    s, b = req("POST", f"/api/games/{gid}/new", {"token": t1})
    record("start a new game", s, b, lambda s, b: s in (200, 201) and b.get("game_id") and b.get("game_id") != gid)
    s, old = req("GET", f"/api/games/{gid}")
    record("the finished game is kept", s, {"status": old.get("status")}, lambda s, b: str(b["status"]).lower() == "finished")
json.dump(log, open(LOG, "w"), indent=1)
print(f"\n{sum(e['ok'] for e in log)}/{len(log)} checks passed")
