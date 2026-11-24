"""Deterministic fixture projects for Run & Preview (no AI): a SQLite CLI, a small web app, and broken variants."""

from __future__ import annotations

import textwrap

from wingman.models.code import DeployReport, DeploymentSpec
from wingman.tools.deploy import render_files

CLI_MAIN = textwrap.dedent('''\
    import argparse, sqlite3, sys

    def main(argv=None):
        parser = argparse.ArgumentParser(prog="notes", description="Keep short notes.")
        parser.add_argument("--db", default="notes.db")
        sub = parser.add_subparsers(dest="entity", required=True)
        note = sub.add_parser("note").add_subparsers(dest="action", required=True)
        note.add_parser("list")
        add = note.add_parser("add")
        add.add_argument("--text", required=True)
        args = parser.parse_args(argv)
        con = sqlite3.connect(args.db)
        con.execute("CREATE TABLE IF NOT EXISTS note (text TEXT NOT NULL)")
        if args.action == "add":
            if not args.text.strip():
                print("error: the text must not be empty", file=sys.stderr)
                return 2
            con.execute("INSERT INTO note VALUES (?)", (args.text,))
            con.commit()
            print(f"Added note: {args.text}")
        else:
            rows = con.execute("SELECT text FROM note").fetchall()
            print("No notes" if not rows else "\\n".join(r[0] for r in rows))
        return 0

    sys.exit(main())
    ''')

WEB_APP = textwrap.dedent('''\
    """A tiny ASGI app without dependencies: a page, a static script, a JSON form endpoint and a health route."""
    import json

    PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>Greeter</title>
    <link rel="stylesheet" href="/static/style.css"></head><body><h1>Greeter</h1>
    <form id="f"><label>Name <input id="name" name="name"></label><button type="submit">Greet</button></form>
    <p id="out" role="status"></p><script src="/static/app.js"></script></body></html>"""
    SCRIPT = b"""document.getElementById('f').addEventListener('submit', async (e) => {
      e.preventDefault();
      const r = await fetch('/api/greet', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({name: document.getElementById('name').value})});
      document.getElementById('out').textContent = (await r.json()).message;
    });
    document.body.dataset.ready = 'yes';"""
    STYLE = b"body{font-family:sans-serif;margin:2rem} h1{color:#4338ca}"
    GREETED = []

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        path, method = scope["path"], scope["method"]
        if path == "/api/greet" and method == "POST":
            body = b""
            while True:
                m = await receive()
                body += m.get("body", b"")
                if not m.get("more_body"):
                    break
            name = (json.loads(body or b"{}").get("name") or "").strip() or "stranger"
            GREETED.append(name)
            return await _send(send, 200, "application/json", json.dumps({"message": f"Hello, {name}! (#{len(GREETED)})"}).encode())
        routes = {"/": ("text/html", PAGE), "/static/app.js": ("text/javascript", SCRIPT),
                  "/static/style.css": ("text/css", STYLE), "/health": ("application/json", b'{"ok": true}')}
        if path in routes:
            return await _send(send, 200, *routes[path])
        return await _send(send, 404, "text/plain", b"not found")

    async def _send(send, status, ctype, body):
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", ctype.encode())]})
        await send({"type": "http.response.body", "body": body})
    ''')

CLI_SPEC = DeploymentSpec(entrypoint="notes", kind="cli", port=0, health_path="", env_vars=[], env_defaults=[],
                          data_dir="/data", smoke_command="note list")
WEB_SPEC = DeploymentSpec(entrypoint="greeter.app:app", kind="asgi", port=8000, health_path="/health", env_vars=[],
                          env_defaults=[], data_dir="", smoke_command="")


def make_project(store, name: str, kind: str = "cli", broken: bool = False):
    """A project with application files and a deployment report, as P6 leaves it."""
    project = store.create(name, "Run & Preview fixture")
    if kind == "cli":
        spec = CLI_SPEC
        files = {"notes/__init__.py": "", "requirements.txt": "",
                 "notes/__main__.py": ("import missing_dependency_xyz\n" if broken else "") + CLI_MAIN}
        files.update(render_files(spec, "notes", name))
    else:
        spec = WEB_SPEC
        files = {"greeter/__init__.py": "", "requirements.txt": "",
                 "greeter/app.py": ("raise RuntimeError('configuration missing: GREETER_SECRET')\n" if broken else "") + WEB_APP}
        files.update(render_files(spec, "greeter", name))
    root = project.dir / "app"
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    project.write("deploy", DeployReport(spec=spec, files=sorted(p for p in files if "/" not in p and p not in
                                                                ("requirements.txt",)), verified=True, validated=True,
                                         outcome="Image built, the application started and answered."),
                  agent="devops", summary="fixture")
    return project
