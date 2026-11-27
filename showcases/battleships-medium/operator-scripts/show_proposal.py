import json,urllib.request
t=json.load(urllib.request.urlopen("http://localhost:8030/api/projects/showcase-medium-battleships/tests"))
p=t["proposal"]; print(p["classification"],p["confidence"],p["scope"],"|",p["explanation"][:1500]); print("summary:",p["summary"]); print("note:",p.get("note"))
for c in p.get("causes",[]): print("cause:",c["classification"],c["confidence"],"| tests:",c["tests"][:3],"| expected:",c["expected"][:200],"| actual:",c["actual"][:200],"| req:",c["requirement_says"][:200])
v=p.get("validation") or {}; print("validation:",v.get("outcome"),v.get("summary"),"| issues:",[(i["kind"],i["blocking"],i["detail"][:150]) for i in v.get("issues",[])])
for d in p["diffs"].values(): print(d[:4000])
