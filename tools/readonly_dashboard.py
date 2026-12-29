#!/usr/bin/env python3
"""Minimal read-only status dashboard for AIR (Decision 6A).

Pure Python stdlib. Opens SQLite databases strictly with `?mode=ro`.
Binds to 127.0.0.1 only. Refuses all non-GET requests (HTTP 405).
"""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def _ro_query(db_path: Path, sql: str) -> list[dict[str, Any]]:
    if not db_path.is_file():
        return []
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON")
        return [dict(r) for r in conn.execute(sql).fetchall()]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def collect_snapshot(media_review_db: Path | None, air_db: Path | None) -> dict[str, Any]:
    data: dict[str, Any] = {"read_only": True, "media_review": {}, "air_pipeline": {}}
    if media_review_db and media_review_db.is_file():
        counts = _ro_query(
            media_review_db,
            "SELECT COUNT(*) AS total, SUM(CASE WHEN shoot_id IS NULL THEN 1 ELSE 0 END) AS missing_shoot FROM media_items",
        )
        pending = _ro_query(media_review_db, "SELECT COUNT(*) AS pending FROM submissions WHERE status='pending'")
        data["media_review"] = {
            "path": str(media_review_db),
            "items": counts[0]["total"] if counts else 0,
            "missing_shoot_holds": (counts[0]["missing_shoot"] or 0) if counts else 0,
            "pending_submissions": pending[0]["pending"] if pending else 0,
        }
    if air_db and air_db.is_file():
        states = _ro_query(
            air_db,
            "SELECT workflow_state, COUNT(*) AS c FROM assets GROUP BY workflow_state ORDER BY workflow_state",
        )
        ids = _ro_query(
            air_db,
            "SELECT id_kind, COUNT(*) AS c FROM identifier_registry GROUP BY id_kind ORDER BY id_kind",
        )
        data["air_pipeline"] = {
            "path": str(air_db),
            "states": {r["workflow_state"]: r["c"] for r in states},
            "identifiers": {r["id_kind"]: r["c"] for r in ids},
        }
    return data


def render_html(snap: dict[str, Any]) -> bytes:
    mr = snap["media_review"]
    ap = snap["air_pipeline"]
    body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>AIR Read-Only Dashboard</title>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;background:#0f172a;color:#e2e8f0}}
.card{{background:#1e293b;border-radius:10px;padding:1rem 1.25rem;margin:1rem 0}}
.badge{{display:inline-block;background:#0f766e;color:#fff;border-radius:999px;padding:.15rem .65rem;font-size:.8rem}}
pre{{background:#020617;padding:.75rem;border-radius:6px;overflow:auto}}</style></head>
<body><h1>AIR Read-Only Dashboard <span class="badge">GET-ONLY · NO WRITES</span></h1>
<div class="card"><h2>Media Review Catalog</h2>
<pre>{html.escape(json.dumps(mr or {"status": "not configured"}, indent=2))}</pre></div>
<div class="card"><h2>AIR Pipeline Journal</h2>
<pre>{html.escape(json.dumps(ap or {"status": "not configured"}, indent=2))}</pre></div>
<p style="font-size:.85rem;color:#94a3b8">Decision 6A: write-enabled server.ts is retired from default startup. Re-enable only if manual correction UI is needed.</p>
</body></html>"""
    return body.encode("utf-8")


def make_handler(media_review_db: Path | None, air_db: Path | None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def _deny(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or "0")
                if 0 < length <= 65536:
                    self.rfile.read(length)
            except ValueError:
                pass
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

        do_POST = do_PUT = do_DELETE = do_PATCH = _deny

        def _host_allowed(self) -> bool:
            raw = (self.headers.get("Host") or "").strip().lower()
            if not raw:
                return False
            if raw.startswith("["):
                host = raw.split("]", 1)[0] + "]"
            else:
                host = raw.split(":", 1)[0]
            return host in {"127.0.0.1", "localhost", "[::1]"}

        def do_GET(self) -> None:
            if not self._host_allowed():
                self.send_response(403)
                self.end_headers()
                return
            snap = collect_snapshot(media_review_db, air_db)
            if self.path == "/api/snapshot":
                payload = json.dumps(snap, indent=2).encode("utf-8")
                ctype = "application/json"
            elif self.path in ("/", "/index.html"):
                payload = render_html(snap)
                ctype = "text/html; charset=utf-8"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def serve(host: str, port: int, media_review_db: Path | None, air_db: Path | None) -> None:
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("Read-only dashboard binds to loopback (127.0.0.1) only.")
    srv = ThreadingHTTPServer((host, port), make_handler(media_review_db, air_db))
    print(f"AIR read-only dashboard: http://{host}:{port} (GET-only)", flush=True)
    srv.serve_forever()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8780)
    p.add_argument("--media-review-db", type=Path, default=None)
    p.add_argument("--air-db", type=Path, default=None)
    a = p.parse_args()
    serve("127.0.0.1", a.port, a.media_review_db, a.air_db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
