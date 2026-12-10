"""Plays a fixed sequence of requests against a Tic-Tac-Toe app (Flask test client) and prints a digest of every page."""
import hashlib, importlib, sys, json
sys.path.insert(0, sys.argv[1])
mod = importlib.import_module("tic_tac_toe.main")
app = getattr(mod, "app", None) or mod.create_app()
app.config.update(TESTING=True)
c = app.test_client()
steps = [("GET","/",None),("POST","/move",{"row":"1","col":"1"}),("POST","/move",{"row":"1","col":"1"}),("POST","/move",{"row":"9","col":"1"}),
         ("POST","/move",{"row":"abc","col":"1"}),("POST","/move",{"row":"2","col":"2"}),("POST","/move",{"row":"1","col":"2"}),("POST","/move",{"row":"3","col":"3"}),
         ("POST","/move",{"row":"1","col":"3"}),("POST","/move",{"row":"2","col":"1"}),("POST","/restart",{}),("POST","/move",{"row":"2","col":"2"}),
         ("POST","/move",{"row":"1","col":"1"}),("POST","/move",{"row":"1","col":"2"}),("POST","/move",{"row":"3","col":"1"}),("POST","/move",{"row":"2","col":"1"}),
         ("POST","/move",{"row":"2","col":"3"}),("POST","/move",{"row":"1","col":"3"}),("POST","/move",{"row":"3","col":"2"}),("POST","/move",{"row":"3","col":"3"})]
out = []
for m, p, d in steps:
    r = c.get(p) if m == "GET" else c.post(p, data=d)
    out.append((m, p, d, r.status_code, hashlib.sha256(r.get_data()).hexdigest()[:16]))
print(json.dumps(out))
