"""Print a run's design: classes with methods, sequences touching a move, review findings and blocking state."""
import json
import sys
import urllib.request

run = sys.argv[1]
port = {"deepseek": 8041, "gemini-flash": 8042, "gemini-pro": 8043}[run]
d = json.load(urllib.request.urlopen(f"http://localhost:{port}/api/projects/benchmark-tictactoe-{run}/design"))
m = d["model"]
print("design version", d["version"], "| classes", len(m["classes"]), "| sequences", len(m["sequences"]),
      "| relationships", len(m.get("relationships", [])))
for c in m["classes"]:
    print(f"\n{c.get('kind', 'class')} {c['name']}  reqs={c.get('requirement_ids')}")
    print("   attrs:", ", ".join(f"{a['name']}" for a in c.get("attributes", [])))
    for meth in c.get("methods", []):
        print(f"   {meth['name']}({', '.join(p['name'] for p in meth.get('parameters', []))}) -> {meth.get('returns', '')}: "
              f"{(meth.get('description') or '')[:230]}")
for s in m["sequences"]:
    print(f"\n{s['id']} {s['title']}")
    for st in s["steps"]:
        print(f"   {st['kind']:6} {st['source']} -> {st['target']}: {st['text'][:120]}")
q = d.get("quality") or {}
print("\nblocking:", q.get("blocking"), "| groups:")
for g in q.get("groups", []):
    print(f"   {g['key']} | {g.get('severity')} | {g.get('title', '')[:150]}")
