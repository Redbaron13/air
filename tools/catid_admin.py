#!/usr/bin/env python3
"""Simple loopback web UI for managing editable NASID owners & CATIDs.

Pure Python stdlib. Binds to 127.0.0.1 only. Enforces loopback Host header (HTTP 403)
and CSRF token on all POST edits. Never deletes issued CATIDs (deactivates instead).
"""

from __future__ import annotations

import argparse
import html
import json
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from airfile.nasid import NasRegistry
except (ImportError, ModuleNotFoundError):
    _AIRFILE = str(Path(__file__).resolve().parents[1] / "airfile")
    if _AIRFILE not in sys.path:
        sys.path.insert(0, _AIRFILE)
    from nasid import NasRegistry  # type: ignore[no-redef]


def _host_allowed(host_header: str | None) -> bool:
    raw = (host_header or "").strip().lower()
    if not raw:
        return False
    host = raw.split("]", 1)[0] + "]" if raw.startswith("[") else raw.split(":", 1)[0]
    return host in {"127.0.0.1", "localhost", "[::1]"}


def make_handler(db_path: Path, csrf_token: str | None = None):
    token = csrf_token or secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if not _host_allowed(self.headers.get("Host")):
                self._send(403, b"Forbidden")
                return
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            reg = NasRegistry(db_path)
            try:
                if parsed.path == "/api/lookup":
                    q = (qs.get("q") or [""])[0]
                    self._send(200, json.dumps(reg.lookup(q), indent=2).encode("utf-8"), "application/json")
                    return
                if parsed.path == "/api/catids":
                    self._send(200, json.dumps({"owners": reg.list_owners(True), "catids": reg.list_catids(True)}, indent=2).encode("utf-8"), "application/json")
                    return
                if parsed.path not in ("/", "/index.html"):
                    self._send(404, b"Not Found")
                    return
                owners = reg.list_owners(True)
                catids = reg.list_catids(True)
                q = (qs.get("q") or [""])[0]
                hits = reg.lookup(q) if q else []
                owner_rows = "".join(
                    f"<tr><td><code>{html.escape(o['owner_code'])}</code></td><td>{html.escape(o['label'])}</td><td>{html.escape(o['default_nas_share'])}</td><td>{'active' if o['active'] else 'inactive'}</td></tr>"
                    for o in owners
                )
                cat_rows = "".join(
                    f"<tr><td><code>{html.escape(c['catid'])}</code></td><td>{html.escape(c['label'])}</td><td>{html.escape(c['default_nas_folder'])}</td><td>{'yes' if c['default_cloud_b_allowed'] else 'no'}</td><td>{'active' if c['active'] else 'inactive'}</td></tr>"
                    for c in catids
                )
                body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AIR CATID &amp; NASID Admin</title>
<style>body{{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;background:#0f172a;color:#e2e8f0}}
table{{width:100%;border-collapse:collapse;margin:1rem 0}}td,th{{border-bottom:1px solid #334155;padding:.4rem;text-align:left}}
input,button{{padding:.35rem .5rem;margin:.2rem;border-radius:4px;border:1px solid #475569;background:#1e293b;color:#f8fafc}}</style></head>
<body><h1>AIR NASID &amp; CATID Admin</h1>
<h2>Lookup Any ID / CATID / Filename</h2>
<form method="GET" action="/"><input name="q" value="{html.escape(q)}" placeholder="KB-TAX-TY25, N-D-..., filename"><button type="submit">Search</button></form>
<pre>{html.escape(json.dumps(hits, indent=2)) if q else ""}</pre>
<h2>Add / Update Owner</h2>
<form method="POST" action="/owner"><input type="hidden" name="csrf" value="{token}">
<input name="owner_code" placeholder="RBR" required><input name="label" placeholder="Label" required>
<input name="default_nas_share" placeholder="Share"><button type="submit">Save Owner</button></form>
<table><tr><th>Code</th><th>Label</th><th>Share</th><th>Status</th></tr>{owner_rows}</table>
<h2>Add / Update CATID</h2>
<form method="POST" action="/catid"><input type="hidden" name="csrf" value="{token}">
<input name="owner_code" placeholder="SHU" required><input name="scope_code" placeholder="INDL7550 or TAX-TY25" required>
<input name="label" placeholder="Label" required><input name="default_nas_folder" placeholder="E_Education/SetonHall/INDL7550">
<button type="submit">Save CATID</button></form>
<table><tr><th>CATID</th><th>Label</th><th>Default Folder</th><th>Cloud OK</th><th>Status</th></tr>{cat_rows}</table>
</body></html>"""
                self._send(200, body.encode("utf-8"))
            finally:
                reg.close()

        def do_POST(self) -> None:
            if not _host_allowed(self.headers.get("Host")):
                self._send(403, b"Forbidden")
                return
            length = int(self.headers.get("Content-Length") or "0")
            if length > 65536:
                self._send(413, b"Payload Too Large")
                return
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            form = {k: v[0] for k, v in parse_qs(raw).items()}
            if form.get("csrf") != token:
                self._send(403, b"Invalid CSRF token")
                return
            reg = NasRegistry(db_path)
            try:
                if self.path == "/owner":
                    reg.upsert_owner(form.get("owner_code", ""), form.get("label", ""), form.get("default_nas_share", ""))
                elif self.path == "/catid":
                    reg.upsert_catid(
                        form.get("owner_code", ""), form.get("scope_code", ""),
                        form.get("label", ""), default_nas_folder=form.get("default_nas_folder", ""),
                    )
                else:
                    self._send(404, b"Not Found")
                    return
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
            except ValueError as exc:
                self._send(400, str(exc).encode("utf-8"), "text/plain; charset=utf-8")
            finally:
                reg.close()

    return Handler


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--port", type=int, default=8782)
    a = p.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.db))
    print(f"AIR CATID/NASID admin: http://127.0.0.1:{a.port} (loopback only)", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
