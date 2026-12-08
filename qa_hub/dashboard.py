"""Small dashboard over the SQLite history: latest sync result, page links, run history.

Served on 127.0.0.1 only and read-only. Every stored value is HTML-escaped.
"""
from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .confluence import browser_url
from .store import Store

e = html.escape


def _link(url, web_base=None):
    """Clickable link for a stored page URL. Stored API-gateway URLs are rewritten to the site URL;
    if that is impossible the page is shown as text, never as a link a browser cannot open."""
    if url and url.startswith("sandbox://"):
        return f'<a href="/page/{e(url[len("sandbox://"):])}">{e(url)}</a>'
    shown = browser_url(url, web_base)
    if shown and shown.startswith("https://"):
        return f'<a href="{e(shown)}" rel="noopener noreferrer">{e(shown)}</a>'
    return e(url or "") + " (set --web-url to link)" if url else ""


def render_dashboard(store: Store, web_base=None) -> str:
    latest = store.latest_run()
    if latest is None:
        body = "<p>No sync runs recorded yet. Run <code>python -m qa_hub publish --approve</code>.</p>"
    else:
        rows = "".join(
            f"<tr><td>{e(r['card_id'])}</td><td>{e(r['action'])}</td><td>{e(', '.join(json.loads(r['ticket_keys'])))}</td>"
            f"<td>{_link(r['url'], web_base)}</td></tr>" for r in store.run_pages(latest["id"]))
        body = (f'<section><h2>Latest sync</h2><p class="status {e(latest["status"])}">'
                f"Run #{latest['id']} &middot; {e(latest['status'])} &middot; {e(latest['started_at'])} &middot; "
                f"target {e(latest['target'])}</p><p>{latest['tickets_read']} tickets read, {latest['cards']} card(s): "
                f"{latest['created']} created, {latest['updated']} updated, {latest['unchanged']} unchanged.</p>"
                f"<p>{e(latest['message'])}</p><table><tr><th>Fix Card</th><th>Action</th><th>Tickets</th>"
                f"<th>Page</th></tr>{rows}</table></section>")
    history = "".join(
        f"<tr><td>#{r['id']}</td><td>{e(r['started_at'])}</td><td>{e(r['mode'])}</td><td>{e(r['target'])}</td>"
        f"<td>{e(r['status'])}</td><td>{r['created']}/{r['updated']}/{r['unchanged']}</td></tr>"
        for r in store.runs())
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>QA Knowledge Hub</title>"
            "<style>body{font:15px system-ui;margin:2rem auto;max-width:56rem;padding:0 1rem}"
            "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:.4rem;text-align:left}"
            ".status.ok{color:#0a6b2d}.status.error{color:#b00020}</style></head><body>"
            "<h1>QA Knowledge Hub</h1>" + body +
            "<section><h2>Run history</h2><table><tr><th>Run</th><th>Started (UTC)</th><th>Mode</th><th>Target</th>"
            f"<th>Status</th><th>Created/Updated/Unchanged</th></tr>{history}</table></section></body></html>")


def make_server(db_path, sandbox_dir, port=8765, web_base=None) -> HTTPServer:
    db_path, pages = str(db_path), Path(sandbox_dir) / "pages"

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, ctype, text):
            data = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            store = Store(db_path)  # fresh connection per request: history survives restarts
            try:
                if self.path == "/":
                    self._send(200, "text/html", render_dashboard(store, web_base))
                elif self.path == "/api/latest":
                    row = store.latest_run()
                    self._send(200, "application/json", json.dumps(dict(row) if row else {}))
                elif self.path.startswith("/page/") and self.path[6:].isalnum():
                    path = pages / f"{self.path[6:]}.json"
                    if path.is_file():
                        data = json.loads(path.read_text(encoding="utf-8"))
                        self._send(200, "text/html", f"<h1>{e(data['title'])} (v{data['version']})</h1>{data['body']}")
                    else:
                        self._send(404, "text/plain", "not found")
                else:
                    self._send(404, "text/plain", "not found")
            finally:
                store.close()

        def log_message(self, *args):  # keep the console quiet
            pass

    return HTTPServer(("127.0.0.1", port), Handler)
